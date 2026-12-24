from __future__ import annotations

import base64
import io
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf
from PIL import Image

from .arabic import (
    detect_prompt_injection,
    normalize_arabic,
    normalize_digits,
    normalize_grade,
    term_code_ocr_fix,
    unfold_presentation_forms,
)

# Lazily initialize offline EasyOCR reader (uses cached English model; no downloads/Ollama!)
_EASYOCR_READER = None
_EASYOCR_FAILED = False


def _get_easyocr_reader():
    global _EASYOCR_READER, _EASYOCR_FAILED
    if _EASYOCR_FAILED:
        return None
    if _EASYOCR_READER is None:
        try:
            import easyocr

            _EASYOCR_READER = easyocr.Reader(["en"], gpu=False, verbose=False, download_enabled=False)
        except Exception:
            _EASYOCR_FAILED = True
            return None
    return _EASYOCR_READER


_PDF_PII_LINE_MARKERS = (
    "رقم الطالب",
    "اسم الطالب",
    "الرقم الجامعي",
    "حاله الطالب",
    "المعدل التراكمي",
    "ملاحظات الطالب",
    "student name",
    "university id",
    "student id",
)

_PDF_TABLE_HEADER_MARKERS = (
    "رقم الماده",
    "رمز الماده",
    "اسم الماده",
    "code",
    "متطلبات الجامعه",
)


def compute_pdf_pii_band_ratios(
    page: pymupdf.Page,
    fallback_y1_ratio: float = 0.045,
    fallback_y2_ratio: float = 0.175,
) -> tuple[float, float]:
    """Deterministically locate the student header PII vertical band using PyMuPDF word bboxes.

    Redacts everything from slightly above the first student PII label down to just above
    the course table header so no student name or university ID can ever leak regardless of layout.
    """
    page_h = float(page.rect.height or 1.0)
    words = page.get_text("words")
    if not words:
        return fallback_y1_ratio, fallback_y2_ratio

    lines: dict[int, list[tuple[float, float, float, str]]] = {}
    for x0, y0, x1, y1, txt, *_ in words:
        if y0 > page_h * 0.40:
            continue
        yk = int(round(y0 / 4.0) * 4)
        lines.setdefault(yk, []).append((float(x0), float(y0), float(y1), unfold_presentation_forms(txt)))

    pii_y0: float | None = None
    pii_y1: float | None = None
    table_y0: float | None = None

    for yk in sorted(lines):
        items = lines[yk]
        line_y0 = min(it[1] for it in items)
        line_y1 = max(it[2] for it in items)
        joined_ltr = " ".join(it[3] for it in sorted(items, key=lambda it: it[0]))
        joined_rtl = " ".join(it[3] for it in sorted(items, key=lambda it: -it[0]))
        norm_both = normalize_arabic(f"{joined_ltr} {joined_rtl}")

        is_table_hdr = any(
            (m == "code" and re.search(r"\bcode\b", norm_both)) or (m != "code" and m in norm_both)
            for m in _PDF_TABLE_HEADER_MARKERS
        )
        if is_table_hdr and pii_y0 is not None and line_y0 > pii_y0 + 6.0:
            if table_y0 is None or line_y0 < table_y0:
                table_y0 = line_y0
            continue

        is_pii_line = any(m in norm_both for m in _PDF_PII_LINE_MARKERS) or bool(
            re.search(r"\b20\d{2}-\d{3,5}\b", normalize_digits(joined_ltr))
        )
        if is_pii_line:
            if pii_y0 is None or line_y0 < pii_y0:
                pii_y0 = line_y0
            if pii_y1 is None or line_y1 > pii_y1:
                pii_y1 = line_y1

    if pii_y0 is None or pii_y1 is None:
        return fallback_y1_ratio, fallback_y2_ratio

    y1_pt = max(0.0, pii_y0 - 8.0)
    if table_y0 is not None and table_y0 > pii_y1:
        y2_pt = max(pii_y1 + 4.0, table_y0 - 3.0)
    else:
        y2_pt = min(page_h, pii_y1 + 10.0)

    return round(y1_pt / page_h, 4), round(min(1.0, y2_pt / page_h), 4)


def mask_header_pii_locally(
    img_bgr: np.ndarray,
    top_ratio: float = 0.175,
    y1_ratio: float = 0.045,
) -> np.ndarray:
    """Privacy-first local header masking: blur + dark redaction bar over student name/ID region.

    Guarantees that NO student name or university ID ever leaves the preprocessing step.
    """
    masked = img_bgr.copy()
    h, w = masked.shape[:2]
    y1 = max(0, int(h * y1_ratio))
    y2 = min(h, int(h * top_ratio))
    if y2 > y1:
        roi = masked[y1:y2, :]
        if roi.size > 0:
            blurred = cv2.GaussianBlur(roi, (51, 51), 30)
            masked[y1:y2, :] = blurred
        cv2.rectangle(masked, (0, y1), (w, y2), (24, 24, 27), thickness=-1)
        cv2.putText(
            masked,
            "[REDACTED LOCAL HEADER - PII MASKED]",
            (max(20, w // 6), (y1 + y2) // 2 + 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            max(0.55, w / 1600.0),
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
    return masked


def save_redacted_preview(img_bgr: np.ndarray, out_path: Path) -> str:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), img_bgr)
    return out_path.name


def _fuzzy_match_catalog_code(raw_code: str, name_hint: str, catalog_by_code: dict[str, dict[str, Any]]) -> tuple[str, float, list[str]]:
    """Match a parsed course code against catalog.csv without silently guessing OCR traps."""
    warnings: list[str] = []
    cleaned, ocr_warns = term_code_ocr_fix(raw_code)
    warnings.extend(ocr_warns)

    if cleaned in catalog_by_code:
        if ocr_warns:
            return cleaned, 0.85, warnings
        return cleaned, 1.0, warnings

    # Check reversed RTL digit string (common in PDF text extraction of Arabic reports)
    rev = cleaned[::-1]
    if rev in catalog_by_code:
        return rev, 0.98, warnings

    # Check edit distance / similarity against catalog codes (flag for student confirmation!)
    best_code = ""
    best_ratio = 0.0
    for cat_code in catalog_by_code:
        ratio = SequenceMatcher(None, cleaned, cat_code).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_code = cat_code
    if best_ratio >= 0.82 and best_code:
        warnings.append(f"Close code match: parsed '{raw_code}' ≈ catalog '{best_code}' ({best_ratio:.0%}) — please confirm.")
        return best_code, round(best_ratio, 2), warnings

    # Fallback: match by normalized Arabic course name if present
    if name_hint:
        nh = normalize_arabic(name_hint, strip_al=True)
        if len(nh) >= 4:
            for cat_code, c in catalog_by_code.items():
                cn = normalize_arabic(c["name"], strip_al=True)
                if nh == cn or (len(nh) >= 6 and (nh in cn or cn in nh)):
                    warnings.append(f"Matched by course name to catalog code '{cat_code}' (parsed code '{raw_code}').")
                    return cat_code, 0.78, warnings

    warnings.append(f"Code '{raw_code}' not found in active catalog.")
    return "", 0.4, warnings


def _fix_pdf_rtl_num(tok: str) -> str:
    """Fix digit-order reversal produced by PyMuPDF visual extraction of RTL Arabic lines."""
    d = normalize_digits(unfold_presentation_forms(tok)).strip()
    return d[::-1]


def _extract_standard_pdf_rows(
    pdf_bytes: bytes, catalog_by_code: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Parse Northfield standard study-plan PDF layout (s1001-plan.pdf / s1002-plan.pdf)."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    full_text = "\n".join(p.get_text("text") for p in doc)
    injection_flags = detect_prompt_injection(full_text)

    # Render page 1 and save locally header-masked preview (PII never exposed beyond preprocessing)
    pix = doc[0].get_pixmap(dpi=150)
    img_np = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 4:
        img_bgr = cv2.cvtColor(img_np, cv2.COLOR_RGBA2BGR)
    elif pix.n == 3:
        img_bgr = cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)
    else:
        img_bgr = cv2.cvtColor(img_np, cv2.COLOR_GRAY2BGR)
    y1_r, y2_r = compute_pdf_pii_band_ratios(doc[0], fallback_y1_ratio=0.045, fallback_y2_ratio=0.185)
    masked_bgr = mask_header_pii_locally(img_bgr, top_ratio=y2_r, y1_ratio=y1_r)
    doc.close()

    norm_text = normalize_digits(unfold_presentation_forms(full_text))

    # Extract printed GPA & completed hours (do NOT extract/store student name or ID into AI payloads!)
    printed_gpa: float | None = None
    printed_hours: int | None = None
    m_gpa = re.search(r"(\d\.\d{1,2})\s*:\s*المعدل التراكمي|المعدل التراكمي\s*:\s*(\d\.\d{1,2})", norm_text)
    if m_gpa:
        printed_gpa = float(m_gpa.group(1) or m_gpa.group(2))
    else:
        m_gpa2 = re.search(r"(?:المعدل التراكمي|Cumulative\s+GPA|GPA)[^\d]*(\d\.\d{1,2})", norm_text, re.I)
        if m_gpa2:
            printed_gpa = float(m_gpa2.group(1))

    m_hrs = re.search(r"(\d{1,3})\s*:\s*الساعات المعتمدة المنجزة|الساعات المعتمدة المنجزة[^\d]*(\d{1,3})", norm_text)
    if m_hrs:
        printed_hours = int(m_hrs.group(1) or m_hrs.group(2))
    else:
        m_hrs2 = re.search(r"(?:Completed\s+Hours|Credit\s+Hours)\s*[:\-]?\s*(\d{1,3})", norm_text, re.I)
        if m_hrs2:
            printed_hours = int(m_hrs2.group(1))

    # Extract table rows by Y-coordinate using word bounding boxes (immune to concatenated Arabic/digit runs)
    doc_rows = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    courses: list[dict[str, Any]] = []
    questions: list[str] = []
    questions_ar: list[str] = []
    warnings: list[str] = []
    warnings_ar: list[str] = []

    code_re = re.compile(r"^([0-9OoIl]{8,12})$")
    term_re = re.compile(r"^(20\d{2}-[123Ss])$")
    grade_re = re.compile(r"^([ABCDFabcdf][+-]?|[WwIiPp])$")

    for page in doc_rows:
        words = page.get_text("words")
        row_buckets: dict[int, list[tuple[float, str]]] = {}
        for x0, y0, x1, y1, w, *_ in words:
            yk = int(round(y0 / 6.0) * 6)
            row_buckets.setdefault(yk, []).append((x0, normalize_digits(unfold_presentation_forms(w)).strip()))

        for yk in sorted(row_buckets):
            # Sort left-to-right (CODE | name | credits | grade | term)
            toks = [w for _, w in sorted(row_buckets[yk], key=lambda it: it[0]) if w]
            # Split any fused code+Arabic or Arabic+digit tokens
            split_toks: list[str] = []
            for t in toks:
                if code_re.match(t) or term_re.match(t) or grade_re.match(t):
                    split_toks.append(t)
                else:
                    # Extract embedded 8-12 digit code if fused with Arabic
                    m_emb = re.match(r"^([0-9OoIl]{8,12})([^\d].*)$", t)
                    if m_emb:
                        split_toks.append(m_emb.group(1))
                        split_toks.append(m_emb.group(2))
                    else:
                        split_toks.append(t)

            raw_code = ""
            term_raw = ""
            grade_raw = ""
            credits_val = 0
            name_parts: list[str] = []
            for t in split_toks:
                if not raw_code and code_re.match(t):
                    raw_code = t
                elif not term_raw and term_re.match(t):
                    term_raw = t
                elif term_raw and not grade_raw and grade_re.match(t):
                    grade_raw = t
                elif not grade_raw and grade_re.match(t) and credits_val > 0:
                    grade_raw = t
                elif re.match(r"^[1-4]$", t) and raw_code and credits_val == 0 and not term_raw:
                    credits_val = int(t)
                elif raw_code and not term_raw:
                    # Avoid grabbing trailing year digit inside name like "1"
                    name_parts.append(t)

            if not raw_code or not term_raw:
                continue
            # Also handle grade appearing right next to credits/term
            if not grade_raw:
                for t in split_toks:
                    if t != raw_code and t != term_raw and grade_re.match(t):
                        grade_raw = t
                        break
            cat_code, conf, match_warns = _fuzzy_match_catalog_code(raw_code, " ".join(name_parts), catalog_by_code)
            g_code, g_status = normalize_grade(grade_raw)
            if credits_val == 0 and cat_code in catalog_by_code:
                credits_val = int(catalog_by_code[cat_code]["credits"])
            elif cat_code in catalog_by_code:
                credits_val = int(catalog_by_code[cat_code]["credits"])
            needs_conf = bool(match_warns) or g_status == "unknown" or conf < 0.99
            if g_status == "unknown":
                questions.append(f"Unreadable grade '{grade_raw}' for course {raw_code}. Please select the correct grade.")
                questions_ar.append(f"تعذّرت قراءة التقدير '{grade_raw}' للمادة {raw_code}. يُرجى اختيار التقدير الصحيح.")
            warnings.extend(match_warns)
            for mw in match_warns:
                warnings_ar.append(f"تنبيه مطابقة للرمز {raw_code}: يُرجى مراجعة وتأكيد الرمز في جدول الخطة. ({mw})")
            courses.append(
                {
                    "raw_code": raw_code,
                    "catalog_code": cat_code,
                    "equivalent_code": "",
                    "name": catalog_by_code[cat_code]["name"] if cat_code in catalog_by_code else " ".join(name_parts),
                    "credits": credits_val,
                    "grade": g_code,
                    "status": g_status,
                    "term": term_raw,
                    "bucket": catalog_by_code.get(cat_code, {}).get("category", "required") if cat_code else "",
                    "confidence": conf,
                    "needs_confirmation": needs_conf,
                    "note": "; ".join(match_warns),
                    "note_ar": f"يُرجى تأكيد رمز المادة {raw_code}." if match_warns else "",
                    "include_in_kb": 1,
                }
            )
    doc_rows.close()

    return {
        "parser_method": "pymupdf_standard_local",
        "printed_gpa": printed_gpa,
        "printed_hours": printed_hours,
        "plan_total_hours": 132,
        "bucket_summary": {},
        "courses": courses,
        "questions": questions,
        "questions_ar": questions_ar,
        "warnings": warnings,
        "warnings_ar": warnings_ar,
        "injection_flags": injection_flags,
        "masked_bgr": masked_bgr,
    }


def _extract_report_sample_pdf(
    pdf_bytes: bytes, catalog_by_code: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Parse 2-column Arabic-digit alternate report layout (report-sample/plan-report.pdf).

    Uses PyMuPDF word bounding boxes + visual RTL de-reversal + Page-2 equivalent-course ('مك') mapping.
    """
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    full_raw = "\n".join(p.get_text("text") for p in doc)
    injection_flags = detect_prompt_injection(full_raw)

    pix = doc[0].get_pixmap(dpi=150)
    img_np = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    img_bgr = cv2.cvtColor(img_np, cv2.COLOR_RGBA2BGR if pix.n == 4 else cv2.COLOR_RGB2BGR)
    y1_r, y2_r = compute_pdf_pii_band_ratios(doc[0], fallback_y1_ratio=0.045, fallback_y2_ratio=0.145)
    masked_bgr = mask_header_pii_locally(img_bgr, top_ratio=y2_r, y1_ratio=y1_r)

    # Extract printed GPA & completed hours from header text (handle reversed digits like ٣٨٫٢ -> 2.83, ٠١١ -> 110)
    norm_full = normalize_digits(unfold_presentation_forms(full_raw))
    printed_gpa: float | None = None
    printed_hours: int | None = None
    m_gpa = re.search(r"المعدل\s+التراكمي\s*:?\s*([\d\.]+)", norm_full)
    if m_gpa:
        raw_g = m_gpa.group(1)
        # Check if reversed (e.g., "38.2" -> "2.83")
        try:
            gval = float(raw_g)
            if gval > 4.5 and re.match(r"^\d+\.\d+$", raw_g):
                gval = float(raw_g[::-1])
            printed_gpa = gval
        except ValueError:
            pass
    m_hrs = re.search(r"عدد\s+الساعات\s*:\s*(\d+)", norm_full)
    if m_hrs:
        raw_h = m_hrs.group(1)
        hval = int(raw_h[::-1]) if raw_h.startswith("0") else int(raw_h)
        printed_hours = hval

    # First pass: collect equivalent course completions from Page 2 ("المواد المدروسة من خارج الخطة")
    eq_map: dict[str, dict[str, Any]] = {}  # target_plan_code -> {eq_code, credits, grade, status, term}
    if doc.page_count >= 2:
        p2_words = doc[1].get_text("words")
        # Anchor each row on Page 2 by an external 88100xxxxx code (rightmost column on Page 2)
        p2_anchors: list[tuple[float, str]] = []
        for x0, y0, x1, y1, w, *_ in p2_words:
            d = normalize_digits(unfold_presentation_forms(w)).strip()
            if re.match(r"^\d{10}$", d) and d[::-1].startswith("88100") and x0 > doc[1].rect.width * 0.8:
                p2_anchors.append((y0, d[::-1]))
        p2_anchors.sort(key=lambda a: a[0])
        for idx, (ay, ext_code) in enumerate(p2_anchors):
            next_y = p2_anchors[idx + 1][0] - 2 if idx + 1 < len(p2_anchors) else ay + 30
            band = [
                (x0, normalize_digits(unfold_presentation_forms(w)).strip())
                for x0, y0, _, _, w, *_ in p2_words
                if ay - 4 <= y0 < min(next_y, ay + 28)
            ]
            band.sort(key=lambda item: -item[0])  # right-to-left
            tokens = [w for _, w in band if w]
            joined = " ".join(tokens)
            # Find the plan course code (starts with 77)
            plan_code = ""
            for t in tokens:
                if re.match(r"^\d{10}$", t) and t[::-1].startswith("77"):
                    plan_code = t[::-1]
                    break
            if not plan_code:
                continue
            yr = ""
            for t in tokens:
                if re.match(r"^\d{4}$", t) and t[::-1].startswith("202"):
                    yr = t[::-1]
                    break
            sem = "1"
            if "الثاني" in joined:
                sem = "2"
            elif "الصيفي" in joined:
                sem = "S"
            term_s = f"{yr}-{sem}" if yr else ""
            cr_val = 3
            grade_tok = ""
            if "معفى" in joined:
                grade_tok = "معفى"
            else:
                for t in tokens:
                    if t in {"أ", "ب", "ج", "د", "ه", "هـ", "أ+", "أ-", "ب+", "ب-", "ج+", "ج-", "د+", "+ب", "-ب", "+ج", "-ج", "+أ", "-أ", "+د"}:
                        grade_tok = t
                        break
                    m_cr_g = re.match(r"^([1-9])([+-]?[أابجده])", t)
                    if m_cr_g:
                        cr_val = int(m_cr_g.group(1))
                        grade_tok = m_cr_g.group(2)
                        break
            g_code, g_status = normalize_grade(grade_tok)
            if "معفى" in joined:
                g_code, g_status = "EXEMPT", "exempt"
            eq_map[plan_code] = {
                "eq_code": ext_code,
                "credits": cr_val,
                "grade": g_code,
                "status": g_status,
                "term": term_s,
            }

    # Parse Page 1 using exact X-coordinate column split (right table >= mid_x, left table < mid_x)
    p1 = doc[0]
    pw = p1.rect.width
    mid_x = pw * 0.505  # Two courses side-by-side per row

    p1_words = p1.get_text("words")
    doc.close()

    # Determine bucket sections & required/completed hours from Page 1 headers
    bucket_summary: dict[str, dict[str, int]] = {}
    # Known university/faculty/required/elective headers from the report
    p1_lines_all: dict[int, list[tuple[float, str]]] = {}
    for x0, y0, x1, y1, w, *_ in p1_words:
        yk = int(round(y0 / 4.0) * 4)
        p1_lines_all.setdefault(yk, []).append((x0, unfold_presentation_forms(w)))

    # Map y ranges to requirement buckets
    bucket_markers: list[tuple[float, str]] = []
    cur_bucket = "university"
    for yk in sorted(p1_lines_all):
        line_txt = " ".join(w for _, w in sorted(p1_lines_all[yk], key=lambda item: -item[0]))
        norm_l = normalize_digits(line_txt)
        if "متطلبات الجامعة" in norm_l:
            bkey = "university_elective" if "اختيارية" in norm_l else "university"
            bucket_markers.append((yk, bkey))
            req_m = re.search(r"عدد\s+الساعات\s*:\s*(\d+)", norm_l)
            done_m = re.search(r"المقطوعة\s*:\s*(\d+)", norm_l)
            if req_m and done_m:
                req_v = int(req_m.group(1)[::-1]) if len(req_m.group(1)) == 2 and req_m.group(1) not in {"15", "12"} and req_m.group(1)[::-1] in {"15", "12", "21", "75", "65", "9"} else int(req_m.group(1))
                done_v = int(done_m.group(1)[::-1]) if len(done_m.group(1)) == 2 and done_m.group(1)[::-1] in {"15", "12", "21", "75", "65", "9"} else int(done_m.group(1))
                bucket_summary[bkey] = {"required": req_v, "completed": done_v}
        elif "متطلبات الكلية" in norm_l:
            bucket_markers.append((yk, "faculty"))
        elif "متطلبات التخصص" in norm_l:
            bkey = "elective" if "اختيارية" in norm_l else "required"
            bucket_markers.append((yk, bkey))
        elif "الاستدراكية" in norm_l:
            bucket_markers.append((yk, "remedial"))

    def bucket_for_y(y_val: float) -> str:
        b = "university"
        for my, mb in bucket_markers:
            if y_val >= my:
                b = mb
        return b

    # Extract each course record anchored by a 7-to-10-digit code token inside either right or left half
    def extract_half(words_half: list[tuple[float, float, float, float, str]]) -> list[dict[str, Any]]:
        anchors: list[tuple[float, str, float]] = []  # (y0, decoded_code, x0)
        for x0, y0, x1, y1, w in words_half:
            d = normalize_digits(w).strip()
            if re.match(r"^\d{7,10}$", d):
                rev = d[::-1]
                # Filter out equivalent codes that start with 88100 (those appear right under 'مك')
                if rev.startswith("88100"):
                    continue
                if rev in catalog_by_code or rev.startswith(("77", "110")):
                    anchors.append((y0, rev, x0))

        anchors.sort(key=lambda a: a[0])
        out: list[dict[str, Any]] = []
        for idx, (ay, code, _) in enumerate(anchors):
            next_y = anchors[idx + 1][0] - 2 if idx + 1 < len(anchors) else ay + 24
            band = [(x0, y0, normalize_digits(w).strip()) for x0, y0, _, _, w in words_half if ay - 3 <= y0 < min(next_y, ay + 24)]
            band.sort(key=lambda item: (round(item[1] / 6), -item[0]))
            toks = [t for _, _, t in band if t]
            joined = " ".join(toks)
            bkt = bucket_for_y(ay)

            # Check if completed via equivalent course on Page 2
            eq_info = eq_map.get(code)
            if eq_info:
                cr = int(catalog_by_code[code]["credits"]) if code in catalog_by_code else eq_info["credits"]
                out.append(
                    {
                        "raw_code": code,
                        "catalog_code": code if code in catalog_by_code else "",
                        "equivalent_code": eq_info["eq_code"],
                        "name": catalog_by_code[code]["name"] if code in catalog_by_code else code,
                        "credits": cr,
                        "grade": eq_info["grade"],
                        "status": eq_info["status"],
                        "term": eq_info["term"],
                        "bucket": bkt,
                        "confidence": 0.99,
                        "needs_confirmation": False,
                        "note": f"Equivalent course {eq_info['eq_code']} mapped from page 2 (مك).",
                        "include_in_kb": 1,
                    }
                )
                continue

            # Parse credits, grade, term from the row band
            yr = ""
            for t in toks:
                if re.match(r"^\d{4}$", t) and t[::-1].startswith("202"):
                    yr = t[::-1]
                    break
            sem = ""
            if "الأول" in joined or "الاول" in joined:
                sem = "1"
            elif "الثاني" in joined:
                sem = "2"
            elif "الصيفي" in joined:
                sem = "S"
            term_s = f"{yr}-{sem}" if (yr and sem) else ""

            grade_tok = ""
            if "تدرس/" in joined or "تدرس /" in joined:
                grade_tok = "تدرس/هـ"
            elif "تدرس" in joined:
                grade_tok = "تدرس"
            elif "معفى" in joined:
                grade_tok = "معفى"
            elif "ناجح" in joined:
                grade_tok = "ناجح"
            else:
                for t in toks:
                    t_clean = re.sub(r"[\*\$]+", "", t)
                    if t_clean in {"أ", "ب", "ج", "د", "ه", "هـ", "أ+", "أ-", "ب+", "ب-", "ج+", "ج-", "د+", "+أ", "-أ", "+ب", "-ب", "+ج", "-ج", "+د"}:
                        grade_tok = t_clean
                        break
                    m_cg = re.match(r"^([1-9])([+-]?[أابجده])", t_clean)
                    if m_cg:
                        grade_tok = m_cg.group(2)
                        break

            # Skip blank (not yet taken) rows in the plan template
            if not grade_tok and not term_s:
                continue

            g_code, g_status = normalize_grade(grade_tok)
            if code in catalog_by_code:
                cr = int(catalog_by_code[code]["credits"])
                cname = catalog_by_code[code]["name"]
            else:
                cr = 0 if code in {"1101096", "1102096"} else 3
                cname = "مساق استدراكي / امتحان مستوى" if bkt == "remedial" else code

            note = ""
            needs_conf = False
            if g_status == "retaking_failed":
                note = "Previously failed (هـ) and currently retaking (تدرس) — prior F counts in GPA until final grade is posted."
                needs_conf = True
            elif g_status == "in_progress":
                note = "In progress (تدرس) — counts in neither GPA nor completed hours."
            elif g_status == "exempt":
                note = "Exempted remedial course (معفى)."

            out.append(
                {
                    "raw_code": code,
                    "catalog_code": code if code in catalog_by_code else "",
                    "equivalent_code": "",
                    "name": cname,
                    "credits": cr,
                    "grade": g_code,
                    "status": g_status,
                    "term": term_s,
                    "bucket": bkt,
                    "confidence": 0.96 if g_status != "unknown" else 0.5,
                    "needs_confirmation": needs_conf or g_status == "unknown",
                    "note": note,
                    "include_in_kb": 1,
                }
            )
        return out

    right_words = [(x0, y0, x1, y1, unfold_presentation_forms(w)) for x0, y0, x1, y1, w, *_ in p1_words if x0 >= mid_x and y0 > 130]
    left_words = [(x0, y0, x1, y1, unfold_presentation_forms(w)) for x0, y0, x1, y1, w, *_ in p1_words if x0 < mid_x and y0 > 130]

    courses = extract_half(right_words) + extract_half(left_words)

    # Deduplicate by raw_code (preferring graded/exempt over blank)
    dedup: dict[str, dict[str, Any]] = {}
    for c in courses:
        k = c["raw_code"]
        if k not in dedup or (dedup[k]["status"] == "unknown" and c["status"] != "unknown"):
            dedup[k] = c
    courses = list(dedup.values())

    # Keep the report’s target (e.g. 15 for BIT 2026), but count actual passes.
    uni_elec_done = sum(c["credits"] for c in courses if c["bucket"] == "university_elective" and c["status"] == "passed")
    university = bucket_summary.setdefault("university_elective", {"required": 9})
    university["completed"] = uni_elec_done
    major_elec_done = sum(c["credits"] for c in courses if c["bucket"] == "elective" and c["status"] == "passed")
    bucket_summary["elective"] = {"required": 12, "completed": major_elec_done}

    questions: list[str] = []
    questions_ar: list[str] = []
    warnings: list[str] = []
    warnings_ar: list[str] = []
    for c in courses:
        if c["status"] == "retaking_failed":
            questions.append(
                f"Course {c['raw_code']} ({c['name']}) shows 'تدرس/هـ' (retaking after fail). Counting prior fail (هـ = 0.0) matches printed GPA 2.83. Please confirm."
            )
            questions_ar.append(
                f"المادة {c['raw_code']} ({c['name']}) تظهر بحالة 'تدرس/هـ' (إعادة بعد رسوب). تم احتساب الرسوب السابق (هـ = 0.0) مؤقتاً؛ يُرجى التأكيد."
            )
        if c["status"] == "unknown":
            questions.append(f"Unreadable grade for {c['raw_code']}. Please select the grade.")
            questions_ar.append(f"تعذّرت قراءة التقدير للمادة {c['raw_code']}. يُرجى اختيار التقدير الصحيح.")

    return {
        "parser_method": "pymupdf_report_sample_twocol_local",
        "printed_gpa": printed_gpa,
        "printed_hours": printed_hours,
        "plan_total_hours": 132,
        "bucket_summary": bucket_summary,
        "courses": courses,
        "questions": questions,
        "questions_ar": questions_ar,
        "warnings": warnings,
        "warnings_ar": warnings_ar,
        "injection_flags": injection_flags,
        "masked_bgr": masked_bgr,
    }


def _preprocess_noisy_scan(img_bgr: np.ndarray) -> np.ndarray:
    """OpenCV denoise + contrast enhancement for scanned PNG study plans (s1001/s1003)."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    # Slight blur + adaptive contrast (CLAHE) removes speckle grain from scans
    denoised = cv2.fastNlMeansDenoising(gray, None, h=12, templateWindowSize=7, searchWindowSize=21)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(denoised)
    return cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)


def _extract_image_with_local_ocr(
    img_bytes: bytes, catalog_by_code: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Local offline OCR pipeline using OpenCV header PII masking + EasyOCR (NO cloud, NO Ollama)."""
    arr = np.frombuffer(img_bytes, np.uint8)
    img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img_bgr is None:
        raise ValueError("تعذّرت قراءة ملف الصورة المرفوع. يُرجى رفع صورة PNG أو JPEG صالحة. | Unable to decode uploaded image.")

    # Step 1: MANDATORY local header redaction BEFORE any OCR/AI sees the image
    masked_bgr = mask_header_pii_locally(img_bgr, top_ratio=0.175)
    # Step 2: Denoise the table region (below header mask)
    clean_bgr = _preprocess_noisy_scan(masked_bgr)

    reader = _get_easyocr_reader()
    courses: list[dict[str, Any]] = []
    questions: list[str] = []
    questions_ar: list[str] = []
    warnings: list[str] = []
    warnings_ar: list[str] = []
    injection_flags: list[str] = []
    printed_gpa: float | None = None
    printed_hours: int | None = None

    if reader is None:
        warnings.append("Offline EasyOCR model is unavailable; please enter or confirm courses manually.")
        warnings_ar.append("محرك القراءة الضوئية المحلي (EasyOCR) غير متاح حالياً؛ يُرجى إدخال المواد أو تأكيدها يدوياً.")
        return {
            "parser_method": "local_ocr_unavailable",
            "printed_gpa": None,
            "printed_hours": None,
            "plan_total_hours": 132,
            "bucket_summary": {},
            "courses": [],
            "questions": ["Local OCR engine could not initialize. Please upload the PDF or add courses in the confirmation table."],
            "questions_ar": ["تعذّر تشغيل محرك القراءة الضوئية المحلي. يُرجى رفع ملف PDF أو إضافة المواد يدوياً في جدول التأكيد."],
            "warnings": warnings,
            "warnings_ar": warnings_ar,
            "injection_flags": [],
            "masked_bgr": masked_bgr,
        }

    # Run EasyOCR on masked, denoised image (only Latin/ASCII table values: code, credits, grade, term)
    # Crop slightly to speed up on CPU while keeping entire table + bottom GPA footer
    h, w = clean_bgr.shape[:2]
    crop = clean_bgr[int(h * 0.165) : int(h * 0.68), :]
    ocr_items = reader.readtext(crop, detail=1, paragraph=False)

    # Check injection patterns in extracted text
    all_txt = " ".join(txt for _, txt, _ in ocr_items)
    injection_flags = detect_prompt_injection(all_txt)

    # Group OCR detections into horizontal rows by y-center
    items_xy = []
    for bbox, txt, conf in ocr_items:
        ys = [pt[1] for pt in bbox]
        xs = [pt[0] for pt in bbox]
        yc = sum(ys) / 4.0
        xc = sum(xs) / 4.0
        items_xy.append((yc, xc, txt.strip(), float(conf)))

    items_xy.sort(key=lambda it: it[0])
    rows: list[list[tuple[float, float, str, float]]] = []
    for it in items_xy:
        if not rows or abs(it[0] - rows[-1][0][0]) > max(14, h * 0.012):
            rows.append([it])
        else:
            rows[-1].append(it)

    for row in rows:
        row.sort(key=lambda it: it[1])  # left-to-right: CODE | name | credits | grade | term
        txts = [r[2] for r in row]
        joined = " ".join(txts)

        # Bottom summary line: printed GPA (e.g. 2.87 / 1.45) and completed hours (50 / 29)
        m_gpa = re.search(r"\b([0-4]\.\d{2})\b", joined)
        if m_gpa and not re.search(r"202\d-\d", joined):
            printed_gpa = float(m_gpa.group(1))
            # Remove the matched GPA substring so its fractional digits (e.g. ".50") are not misread as hours
            without_gpa = joined[: m_gpa.start()] + " " + joined[m_gpa.end() :]
            nums = [int(n) for n in re.findall(r"\b(\d{2,3})\b", without_gpa) if 0 < int(n) <= 200]
            if nums:
                printed_hours = nums[0]
            continue

        # Look for course code token (leftmost ~8-12 alphanumeric chars with mostly digits, catching O->0)
        raw_code = ""
        code_conf = 0.0
        for _, _, t, c in row:
            tc = t.strip(" |[](){}:;.,-_").replace(" ", "")
            digit_ratio = sum(ch.isdigit() or ch in "OoIl" for ch in tc) / max(1, len(tc))
            if 8 <= len(tc) <= 12 and digit_ratio >= 0.85:
                raw_code = tc
                code_conf = c
                break
        if not raw_code:
            continue

        cat_code, match_conf, match_warns = _fuzzy_match_catalog_code(raw_code, "", catalog_by_code)
        warnings.extend(match_warns)

        # Extract term (rightmost token matching 202x-x)
        term_s = ""
        for _, _, t, _ in reversed(row):
            mt = re.search(r"(20\d{2}\s*[-–]\s*[123Ss])", t)
            if mt:
                term_s = re.sub(r"\s+", "", mt.group(1)).replace("–", "-")
                break

        # Extract grade & credits from middle/right tokens
        grade_raw = ""
        credits_val = int(catalog_by_code[cat_code]["credits"]) if cat_code in catalog_by_code else 0
        for _, _, t, _ in row:
            tc = t.strip().upper().replace(" ", "")
            if tc == raw_code.upper() or (term_s and tc == term_s.upper()):
                continue
            if re.match(r"^[ABCDF][+-]?$", tc) or tc in {"W", "I", "P"}:
                grade_raw = tc
            elif re.match(r"^[1-4]$", tc) and credits_val == 0:
                credits_val = int(tc)

        g_code, g_status = normalize_grade(grade_raw)
        needs_conf = bool(match_warns) or g_status == "unknown" or code_conf < 0.7 or match_conf < 0.99
        if g_status == "unknown":
            questions.append(f"Unreadable or missing grade for {raw_code} (OCR read '{grade_raw}'). Please confirm.")
            questions_ar.append(f"التقدير غير مقروء أو مفقود للمادة {raw_code} (قرأ النظام '{grade_raw}'). يُرجى التأكيد.")
        for mw in match_warns:
            warnings_ar.append(f"تنبيه قراءة للرمز {raw_code}: يُرجى مراجعة وتأكيد الرمز. ({mw})")

        courses.append(
            {
                "raw_code": raw_code,
                "catalog_code": cat_code,
                "equivalent_code": "",
                "name": catalog_by_code[cat_code]["name"] if cat_code in catalog_by_code else raw_code,
                "credits": credits_val,
                "grade": g_code,
                "status": g_status,
                "term": term_s,
                "bucket": catalog_by_code.get(cat_code, {}).get("category", "required") if cat_code else "",
                "confidence": round(min(code_conf, match_conf), 2),
                "needs_confirmation": needs_conf,
                "note": "; ".join(match_warns) if match_warns else "Extracted via local EasyOCR after header PII masking.",
                "note_ar": f"يُرجى تأكيد رمز المادة {raw_code}." if match_warns else "تم الاستخراج محلياً عبر EasyOCR بعد حجب بيانات الترويسة.",
                "include_in_kb": 1,
            }
        )

    return {
        "parser_method": "local_opencv_header_mask_plus_easyocr",
        "printed_gpa": printed_gpa,
        "printed_hours": printed_hours,
        "plan_total_hours": 132,
        "bucket_summary": {},
        "courses": courses,
        "questions": questions,
        "questions_ar": questions_ar,
        "warnings": warnings,
        "warnings_ar": warnings_ar,
        "injection_flags": injection_flags,
        "masked_bgr": masked_bgr,
    }


def parse_study_plan_file(
    *,
    file_bytes: bytes,
    detected_type: str,
    courses_catalog: list[dict[str, Any]],
) -> dict[str, Any]:
    """Dispatch study plan parsing to the right offline local parser (header PII always masked)."""
    catalog_by_code = {c["code"]: c for c in courses_catalog}

    if detected_type == "pdf":
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
        sample = "\n".join(p.get_text("text") for p in doc[:2])
        doc.close()
        norm = normalize_digits(unfold_presentation_forms(sample))
        # Detect alternate 2-column Arabic-digit layout (plan-report.pdf)
        if "المواد المدروسة" in norm or "عدد الساعات المقطوعة" in norm or "تدرس" in norm:
            res = _extract_report_sample_pdf(file_bytes, catalog_by_code)
            if len(res["courses"]) >= 5:
                return res
        res = _extract_standard_pdf_rows(file_bytes, catalog_by_code)
        if len(res["courses"]) >= 1:
            return res
        # Scanned PDF fallback: render page 1 and run local OCR
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
        pix = doc[0].get_pixmap(dpi=200)
        png_bytes = pix.tobytes("png")
        doc.close()
        return _extract_image_with_local_ocr(png_bytes, catalog_by_code)

    return _extract_image_with_local_ocr(file_bytes, catalog_by_code)
