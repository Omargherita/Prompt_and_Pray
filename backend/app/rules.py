from __future__ import annotations

import re
from typing import Any

from .arabic import (
    GRADE_POINTS,
    GRADING_SCALES,
    PASSING_GRADES,
    REPEATABLE_GRADES,
    is_remedial_99,
    normalize_arabic,
    normalize_digits,
    parse_term_key,
)
from .data_loader import find_same_name_different_code

_BIDI_MARKS_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def _clean_course_code(val: str | None) -> str:
    if not val:
        return ""
    return normalize_digits(_BIDI_MARKS_RE.sub("", str(val))).strip()

DAY_ORDER = ["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"]
DAY_ALIASES = {
    "sat": "Sat", "saturday": "Sat", "السبت": "Sat", "سبت": "Sat",
    "sun": "Sun", "sunday": "Sun", "الاحد": "Sun", "احد": "Sun", "الأحد": "Sun",
    "mon": "Mon", "monday": "Mon", "الاثنين": "Mon", "اثنين": "Mon", "الإثنين": "Mon",
    "tue": "Tue", "tuesday": "Tue", "الثلاثاء": "Tue", "ثلاثاء": "Tue",
    "wed": "Wed", "wednesday": "Wed", "الاربعاء": "Wed", "اربعاء": "Wed", "الأربعاء": "Wed",
    "thu": "Thu", "thursday": "Thu", "الخميس": "Thu", "خميس": "Thu",
    "fri": "Fri", "friday": "Fri", "الجمعة": "Fri", "جمعه": "Fri", "جمعة": "Fri",
}


def parse_days(days_str: str | None) -> set[str]:
    if not days_str:
        return set()
    out: set[str] = set()
    for part in re.split(r"[|,/;\s]+", days_str.strip()):
        if not part:
            continue
        d = DAY_ALIASES.get(part.lower()) or DAY_ALIASES.get(normalize_arabic(part))
        if d:
            out.add(d)
    return out


def sections_overlap(sec_a: dict[str, Any], sec_b: dict[str, Any]) -> bool:
    """R3 (Art. 9): True if two sections overlap by even 1 minute on any common day.
    Sections without scheduled time clash with nothing (Edge case #5).
    """
    a_start, a_end = sec_a.get("start_min"), sec_a.get("end_min")
    b_start, b_end = sec_b.get("start_min"), sec_b.get("end_min")
    if a_start is None or a_end is None or b_start is None or b_end is None:
        return False
    days_a = parse_days(sec_a.get("days", ""))
    days_b = parse_days(sec_b.get("days", ""))
    if not days_a or not days_b or not (days_a & days_b):
        return False
    return max(a_start, b_start) < min(a_end, b_end)


def split_codes(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [tok.strip() for tok in re.split(r"[|;,/\s]+", raw.strip()) if tok.strip()]


DEFAULT_GRADING_SCALE = "jordan_4_0"


def compute_academic_standing(
    plan_courses: list[dict[str, Any]],
    grading_scale: str = DEFAULT_GRADING_SCALE,
) -> dict[str, Any]:
    """Deterministically compute GPA, completed hours, and probation status per Art. 5, 12, 13, 14, 15.

    - Defaults to 'jordan_4_0' (official HU / Jordanian quarter-step 4.0 scale); also supports 'northfield_4_0' (Art. 15).
    - Remedial/'99' courses are ALWAYS excluded from GPA calculation (hours tracked separately).
    - Art. 12: Repeated courses use only the latest graded attempt in GPA and count credits once.
    - Art. 13/14: W and I do not count in GPA or completed hours.
    - In-progress ('تدرس') counts in neither GPA nor completed hours.
    - 'retaking_failed' ('تدرس/هـ') counts as F (0.0) in GPA to reflect prior fail while being retaken.
    """
    points_map = GRADING_SCALES.get(grading_scale, GRADE_POINTS)
    ordered = sorted(
        enumerate(plan_courses),
        key=lambda pair: (parse_term_key(pair[1].get("term", "")), pair[0]),
    )

    latest_by_code: dict[str, dict[str, Any]] = {}
    exempt_hours = 0
    remedial_99_hours = 0
    remedial_99_codes: list[str] = []
    remedial_99_counted: set[str] = set()
    in_progress_hours = 0
    in_progress_codes: set[str] = set()
    retaking_failed_codes: set[str] = set()
    attempts_history: dict[str, list[dict[str, Any]]] = {}
    excluded_breakdown: list[dict[str, Any]] = []
    alias_map: dict[str, set[str]] = {}

    for _, row in ordered:
        if not row.get("include_in_kb", 1):
            continue
        cat_code = _clean_course_code(row.get("catalog_code"))
        raw_code = _clean_course_code(row.get("raw_code"))
        eq_code = _clean_course_code(row.get("equivalent_code"))
        code = cat_code or raw_code
        if not code:
            continue
        for alt in (cat_code, raw_code, eq_code):
            if alt and alt != code:
                alias_map.setdefault(code, set()).add(alt)
        name = str(row.get("name") or "")
        bucket = str(row.get("bucket") or "")
        status = row.get("status", "unknown")
        grade = (row.get("grade") or "").strip().upper()
        credits = int(row.get("credits") or 0)
        is_rem = is_remedial_99(code, name, bucket)

        attempts_history.setdefault(code, []).append(
            {"term": row.get("term", ""), "grade": grade, "status": status, "credits": credits}
        )

        if is_rem:
            remedial_99_codes.append(code)
            if status in {"exempt", "passed"} and code not in remedial_99_counted:
                remedial_99_counted.add(code)
                remedial_99_hours += credits
                if status == "exempt":
                    exempt_hours += credits
            excluded_breakdown.append({
                "code": code,
                "name": name,
                "credits": credits,
                "grade": grade or status,
                "category": "remedial_99",
                "article": 15,
                "reason_ar": "مادة استدراكية / 99 — مستبعدة من حساب المعدل التراكمي وتُعرض ساعاتها منفصلة.",
                "reason_en": "Remedial / '99' course — excluded from GPA calculation; hours tracked separately.",
            })
            continue

        if status == "exempt":
            exempt_hours += credits
            excluded_breakdown.append({
                "code": code, "name": name, "credits": credits, "grade": grade or "EXEMPT",
                "category": "exempt", "article": 15,
                "reason_ar": "مادة معفاة — خارج حساب المعدل التراكمي.",
                "reason_en": "Exempted course — excluded from GPA.",
            })
            continue
        if status == "in_progress":
            in_progress_hours += credits
            in_progress_codes.add(code)
            excluded_breakdown.append({
                "code": code, "name": name, "credits": credits, "grade": "تدرس",
                "category": "in_progress", "article": 15,
                "reason_ar": "قيد الدراسة (تدرس) — لا تدخل لا في المعدل ولا في الساعات المقطوعة.",
                "reason_en": "In progress (تدرس) — counts in neither GPA nor completed hours.",
            })
            continue
        if status == "retaking_failed":
            in_progress_hours += credits
            in_progress_codes.add(code)
            retaking_failed_codes.add(code)
            latest_by_code[code] = {"credits": credits, "grade": "F", "status": "retaking_failed", "term": row.get("term", "")}
            continue
        if status in {"withdrawn", "incomplete", "unknown"}:
            if code not in latest_by_code:
                latest_by_code[code] = {"name": name, "credits": credits, "grade": grade, "status": status, "term": row.get("term", "")}
            excluded_breakdown.append({
                "code": code, "name": name, "credits": credits, "grade": grade or status,
                "category": status, "article": 13 if status == "withdrawn" else 14,
                "reason_ar": "مادة مسحوبة (W) أو غير مكتملة (I) — لا تدخل في المعدل أو الساعات المقطوعة.",
                "reason_en": "Withdrawn (W) / Incomplete (I) / unknown — excluded from GPA and completed hours.",
            })
            continue

        # Art. 12: record superseded prior attempt when replaced by a newer graded attempt
        if code in latest_by_code and latest_by_code[code]["status"] in {"passed", "failed", "retaking_failed"}:
            prev = latest_by_code[code]
            excluded_breakdown.append({
                "code": code, "name": name, "credits": prev["credits"], "grade": prev["grade"],
                "category": "repeat_superseded", "article": 12,
                "reason_ar": f"محاولة سابقة مُعادة ({prev['grade']} في {prev['term']}) — استُبدلت بالعلامة الأحدث ({grade}) وفق المادة 12.",
                "reason_en": f"Superseded repeat attempt ({prev['grade']} in {prev['term']}) — replaced by latest grade ({grade}) per Art. 12.",
            })
        latest_by_code[code] = {"name": name, "credits": credits, "grade": grade, "status": status, "term": row.get("term", "")}

    gpa_credits = 0
    gpa_points = 0.0
    passed_plan_hours = 0
    # Cleared placement requirements satisfy R1/R2 without adding graded credits.
    passed_grades: dict[str, str] = dict.fromkeys(remedial_99_counted, "P")
    failed_codes: set[str] = set()
    withdrawn_codes: set[str] = set()
    incomplete_codes: set[str] = set()
    repeated_codes: list[str] = []

    for code, hist in attempts_history.items():
        graded_hist = [h for h in hist if h["status"] in {"passed", "failed", "retaking_failed"}]
        if len(graded_hist) > 1:
            repeated_codes.append(code)

    for code, info in latest_by_code.items():
        g = info["grade"]
        st = info["status"]
        cr = info["credits"]
        if st == "withdrawn":
            withdrawn_codes.add(code)
            continue
        if st == "incomplete":
            incomplete_codes.add(code)
            continue
        if st == "unknown":
            continue
        if g == "P":
            passed_plan_hours += cr
            passed_grades[code] = "P"
            for alt in alias_map.get(code, ()):
                passed_grades.setdefault(alt, "P")
            excluded_breakdown.append({
                "code": code,
                "name": info.get("name", code),
                "credits": cr,
                "grade": "P",
                "category": "pass_no_gpa",
                "article": 15,
                "reason_ar": "مادة ناجح (P) / معادلة بدون نقاط — تُحسب في الساعات المقطوعة وتُستبعد من المعدل التراكمي.",
                "reason_en": "Pass (P) / non-graded transfer credit — counts toward completed hours, excluded from GPA.",
            })
            continue
        if g in points_map:
            gpa_credits += cr
            gpa_points += cr * points_map[g]
            if g in PASSING_GRADES and st == "passed":
                passed_plan_hours += cr
                passed_grades[code] = g
                for alt in alias_map.get(code, ()):
                    passed_grades.setdefault(alt, g)
            else:
                failed_codes.add(code)

    # Propagate equivalent/raw aliases for currently in-progress courses too (no double-counting of hours)
    for ip_code in list(in_progress_codes):
        for alt in alias_map.get(ip_code, ()):
            in_progress_codes.add(alt)

    gpa = round(gpa_points / gpa_credits, 2) if gpa_credits > 0 else 0.0
    gpa_raw = (gpa_points / gpa_credits) if gpa_credits > 0 else 0.0
    completed_hours = passed_plan_hours + exempt_hours
    on_probation = gpa_credits > 0 and gpa < 2.0

    # Classification thresholds per selected scale
    if grading_scale == "jordan_4_0":
        if gpa >= 3.50:
            classification_ar, classification_en = "ممتاز", "Excellent"
        elif gpa >= 3.00:
            classification_ar, classification_en = "جيد جداً", "Very Good"
        elif gpa >= 2.50:
            classification_ar, classification_en = "جيد", "Good"
        elif gpa >= 2.00:
            classification_ar, classification_en = "مقبول", "Acceptable"
        else:
            classification_ar, classification_en = "ضعيف (إنذار أكاديمي)", "Weak (Probation)"
    else:
        if gpa >= 3.65:
            classification_ar, classification_en = "ممتاز", "Excellent"
        elif gpa >= 3.0:
            classification_ar, classification_en = "جيد جداً", "Very Good"
        elif gpa >= 2.5:
            classification_ar, classification_en = "جيد", "Good"
        elif gpa >= 2.0:
            classification_ar, classification_en = "مقبول", "Acceptable"
        else:
            classification_ar, classification_en = "إنذار أكاديمي", "Academic Probation"

    return {
        "grading_scale": grading_scale,
        "gpa": gpa,
        "gpa_raw": round(gpa_raw, 4),
        "gpa_credits": gpa_credits,
        "passed_plan_hours": passed_plan_hours,
        "exempt_hours": exempt_hours,
        "remedial_99_hours": remedial_99_hours,
        "remedial_99_codes": sorted(set(remedial_99_codes)),
        "completed_hours": completed_hours,
        "completed_hours_without_remedial": passed_plan_hours,
        "in_progress_hours": in_progress_hours,
        "on_probation": on_probation,
        "standing": "probation" if on_probation else classification_en.lower().replace(" ", "_"),
        "classification_ar": classification_ar,
        "classification_en": classification_en,
        "passed_grades": passed_grades,
        "failed_codes": sorted(failed_codes),
        "in_progress_codes": sorted(in_progress_codes),
        "retaking_failed_codes": sorted(retaking_failed_codes),
        "withdrawn_codes": sorted(withdrawn_codes),
        "incomplete_codes": sorted(incomplete_codes),
        "repeated_codes": sorted(repeated_codes),
        "excluded_breakdown": excluded_breakdown,
        "max_credits": 12 if on_probation else 18,
        "max_credits_with_advisor": 12 if on_probation else (21 if gpa >= 3.0 else 18),
        "max_hard_courses": 1 if on_probation else 2,
    }


def verify_gpa_anti_tampering(
    *,
    plan_courses: list[dict[str, Any]],
    printed_gpa: float | None,
    printed_hours: int | None,
    grading_scale: str = DEFAULT_GRADING_SCALE,
    gpa_tolerance: float = 0.01,
    hours_tolerance: int = 0,
) -> dict[str, Any]:
    """Deterministic Anti-Tampering GPA Verifier (OWASP A08:2025).

    Recomputes GPA & credit hours from raw rows, compares against printed values,
    and rejects trusting printed numbers whenever delta > 0.01 GPA or >= 1 hr.
    """
    st_active = compute_academic_standing(plan_courses, grading_scale=grading_scale)
    st_north = compute_academic_standing(plan_courses, grading_scale="northfield_4_0")
    st_jordan = compute_academic_standing(plan_courses, grading_scale="jordan_4_0")

    gpa_delta: float | None = None
    hours_delta: int | None = None
    gpa_mismatch = False
    hours_mismatch = False

    if printed_gpa is not None:
        gpa_delta = round(float(st_active["gpa"]) - float(printed_gpa), 4)
        if abs(gpa_delta) > gpa_tolerance:
            gpa_mismatch = True

    if printed_hours is not None:
        hours_delta = int(st_active["completed_hours"]) - int(printed_hours)
        if abs(hours_delta) > hours_tolerance:
            hours_mismatch = True

    if printed_gpa is None and printed_hours is None:
        status = "no_printed_baseline"
        trust_printed = False
        summary_ar = "لا يوجد معدل/ساعات مطبوعة للمقارنة؛ تم اعتماد الحساب الحتمي مباشرةً."
        summary_en = "No printed GPA/hours found in document; using deterministic calculation directly."
    elif gpa_mismatch or hours_mismatch:
        status = "suspected_tampering_or_ocr_error"
        trust_printed = False
        summary_ar = (
            "يحتاج مراجعة: اشتباه تعديل أو خطأ قراءة! تم رفض الرقم المطبوع تلقائياً واعتماد الحساب الحتمي."
        )
        summary_en = (
            "Needs review: suspected tampering or OCR error! Printed value rejected; using deterministic calculation."
        )
    else:
        status = "verified"
        trust_printed = True
        summary_ar = "تم التحقق: المعدل والساعات المطبوعة مطابقة للحساب اليدوي الحتمي."
        summary_en = "Verified: printed GPA and credit hours match deterministic recomputation."

    return {
        "status": status,
        "trust_printed_values": trust_printed,
        "gpa_mismatch": gpa_mismatch,
        "hours_mismatch": hours_mismatch,
        "gpa_tolerance": gpa_tolerance,
        "summary_ar": summary_ar,
        "summary_en": summary_en,
        "comparison": {
            "printed_gpa": printed_gpa,
            "computed_gpa": st_active["gpa"],
            "gpa_delta": gpa_delta,
            "printed_hours": printed_hours,
            "computed_hours_with_exempt": st_active["completed_hours"],
            "computed_hours_plan_only": st_active["completed_hours_without_remedial"],
            "remedial_99_hours": st_active["remedial_99_hours"],
            "hours_delta": hours_delta,
        },
        "dual_scale_comparison": {
            "active_scale": grading_scale,
            "northfield_4_0": st_north["gpa"],
            "jordan_4_0": st_jordan["gpa"],
            "delta_between_scales": round(st_jordan["gpa"] - st_north["gpa"], 4),
        },
        "excluded_breakdown": st_active["excluded_breakdown"],
    }


def _quote_for_article(articles_by_num: dict[int, dict[str, Any]], art_num: int, snippet_hint: str = "") -> dict[str, Any]:
    art = articles_by_num.get(art_num)
    if not art:
        return {"article": art_num, "page": None, "title": f"Article {art_num}", "quote": ""}
    body = art["body"]
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    quote = lines[0] if lines else body
    if snippet_hint:
        norm_hint = normalize_arabic(snippet_hint)
        for ln in lines:
            if norm_hint in normalize_arabic(ln):
                quote = ln
                break
    return {
        "article": art["article_number"],
        "page": art["page_number"],
        "title": art["title"],
        "quote": quote,
        "verified_verbatim": quote in body,
    }


# Policy Sign-Off #2: 1910011250 Data Structures requires BOTH OOP 1 Lecture & OOP 1 Lab
_POLICY_REQUIRED_PREREQS: dict[str, tuple[str, ...]] = {
    "1910011250": ("1910011110", "1910011111"),
}


def effective_prerequisites(course: dict[str, Any]) -> list[str]:
    """Return effective flat AND-list prerequisites (Policy Sign-Off #1 & #2).

    For the real Northfield/HU catalog entry 1910011250 (which lists 1910011110),
    require BOTH 1910011110 (OOP 1 Lecture) AND 1910011111 (OOP 1 Lab).
    """
    code = str(course.get("code") or "").strip()
    prereqs = split_codes(course.get("prerequisites", ""))
    if code == "1910011250" and prereqs:
        for req in _POLICY_REQUIRED_PREREQS[code]:
            if req not in prereqs:
                prereqs.append(req)
    return prereqs


def is_summer_term(term: str | None) -> bool:
    """Return True for summer terms ending in -S / -3 or containing 'صيفي' / 'summer' (Policy Sign-Off #3)."""
    if not term:
        return False
    s = str(term).strip()
    if re.search(r"[-/](?:[Ss]|3)$", s):
        return True
    norm = normalize_arabic(s)
    return "صيفي" in norm or "summer" in norm


def evaluate_course_eligibility(
    *,
    courses: list[dict[str, Any]],
    sections: list[dict[str, Any]],
    standing: dict[str, Any],
    articles_by_num: dict[int, dict[str, Any]],
    bucket_summary: dict[str, Any] | None = None,
    postponed_or_failed_codes: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Evaluate every catalog course for 'What Can I Take?' with exact rules and verbatim citations."""
    course_map = {c["code"]: c for c in courses}
    sections_by_code: dict[str, list[dict[str, Any]]] = {}
    for s in sections:
        sections_by_code.setdefault(s["code"], []).append(s)

    passed: dict[str, str] = dict(standing["passed_grades"])
    in_progress: set[str] = set(standing["in_progress_codes"])
    if postponed_or_failed_codes:
        # Used for 'What if?' simulation: pretend these courses are NOT passed (and not in progress)
        for c in postponed_or_failed_codes:
            passed.pop(c, None)
            in_progress.discard(c)

    # Policy Sign-Off #5: exclude remedial '99' & exempt hours from 80CH/90CH prerequisite gates
    completed_hours = int(standing.get("completed_hours_without_remedial", standing.get("passed_plan_hours", standing["completed_hours"])))
    completed_buckets: set[str] = set()
    if bucket_summary:
        for bname, info in bucket_summary.items():
            req = int(info.get("required") or 0)
            done = int(info.get("completed") or 0)
            if req > 0 and done >= req:
                completed_buckets.add(bname)

    results: list[dict[str, Any]] = []
    for c in courses:
        code = c["code"]
        name = c["name"]
        credits = int(c["credits"])
        diff = int(c.get("difficulty") or 2)
        category = c.get("category") or "required"
        notes = c.get("notes") or ""
        prereqs = effective_prerequisites(c)
        coreqs = split_codes(c.get("corequisites", ""))
        course_secs = sections_by_code.get(code, [])

        reasons_ar: list[str] = []
        reasons_en: list[str] = []
        citations: list[dict[str, Any]] = []
        alt_offered: list[dict[str, Any]] = []
        status = "allowed"  # allowed | conditional | repeatable | blocked | completed
        rule_codes: list[str] = []

        # Already currently in progress ('تدرس')
        if code in in_progress and code not in (standing.get("retaking_failed_codes") or []):
            status = "in_progress"
            reasons_ar.append("المادة قيد الدراسة حالياً (تدرس).")
            reasons_en.append("Course is currently in progress (تدرس).")
            results.append({
                "code": code, "name": name, "credits": credits, "difficulty": diff,
                "category": category, "status": status, "rule_codes": [],
                "reasons_ar": reasons_ar, "reasons_en": reasons_en,
                "citations": citations, "sections": course_secs, "alternate_offerings": [],
                "notes": notes, "prior_grade": None,
            })
            continue

        # Check R7 (Art. 12): Already passed
        prior_grade = passed.get(code)
        if prior_grade is not None:
            if prior_grade in REPEATABLE_GRADES:
                status = "repeatable"
                reasons_ar.append(f"مسموح إعادتها لتحسين المعدل لأن تقديرها السابق ({prior_grade}) أقل من C.")
                reasons_en.append(f"Eligible to repeat to improve GPA because prior grade ({prior_grade}) is below C.")
                citations.append(_quote_for_article(articles_by_num, 12, "أقل من C"))
                rule_codes.append("R7")
            else:
                status = "completed"
                reasons_ar.append(f"مادة مجتازة بتقدير ({prior_grade}) — لا يجوز إعادتها (C أو أعلى).")
                reasons_en.append(f"Already passed with ({prior_grade}) — cannot repeat (C or higher).")
                citations.append(_quote_for_article(articles_by_num, 12, "تقدير C أو أعلى"))
                rule_codes.append("R7")
                results.append({
                    "code": code, "name": name, "credits": credits, "difficulty": diff,
                    "category": category, "status": status, "rule_codes": rule_codes,
                    "reasons_ar": reasons_ar, "reasons_en": reasons_en,
                    "citations": citations, "sections": course_secs, "alternate_offerings": [],
                    "notes": notes, "prior_grade": prior_grade,
                })
                continue

        # Edge case #8: Completed requirement bucket (e.g., university electives 9/9)
        if status in {"allowed", "repeatable"} and category in completed_buckets:
            status = "blocked"
            reasons_ar.append("تم استيفاء ساعات هذا المتطلب بالكامل — لا يُقترح تسجيل مواد إضافية منه.")
            reasons_en.append(f"Requirement bucket '{category}' is already completed — no more courses suggested.")
            rule_codes.append("BUCKET")

        # Check R6 (Art. 8): Offered this term
        if not course_secs:
            alt_offered = find_same_name_different_code(name, code, sections)
            status = "blocked"
            rule_codes.append("R6")
            if alt_offered:
                alts_txt = ", ".join(f"{a['code']} ({a['name']}, {a['credits']} cr)" for a in alt_offered)
                reasons_ar.append(f"المادة غير مطروحة برمزها {code}، لكن وُجدت مادة باسم مطابق/مشابه برمز مختلف: {alts_txt}. يُرجى التحقق من المعادلة.")
                reasons_en.append(f"Not offered under code {code}, but found matching/similar title under different code: {alts_txt}. Verify equivalence.")
            else:
                reasons_ar.append("المادة غير مطروحة في الجدول الدراسي لهذا الفصل.")
                reasons_en.append("Course is not offered in this term's timetable.")
            citations.append(_quote_for_article(articles_by_num, 8, "غير مطروحة"))
        else:
            # Check R5 (Art. 10): Are all sections full (seats == 0)?
            has_free_or_unknown = any(
                (s.get("seats_known", 0) == 0) or ((s.get("seats") or 0) > 0) for s in course_secs
            )
            if not has_free_or_unknown:
                status = "blocked"
                rule_codes.append("R5")
                reasons_ar.append("جميع شعب المادة ممتلئة (0 مقاعد متاحة).")
                reasons_en.append("All sections of this course are full (0 available seats).")
                citations.append(_quote_for_article(articles_by_num, 10, "اكتملت سعتها"))

        # Check R1 (Art. 6): Prerequisites (incl. 80CH/90CH & conditional on in-progress prereq)
        missing_prereqs: list[str] = []
        conditional_prereqs: list[str] = []
        for p in prereqs:
            m_ch = re.match(r"^(\d+)CH$", p, re.I)
            if m_ch:
                req_ch = int(m_ch.group(1))
                if completed_hours < req_ch:
                    missing_prereqs.append(f"{req_ch}CH (current: {completed_hours})")
                continue
            if p in passed:
                continue
            if p in in_progress:
                conditional_prereqs.append(p)
            else:
                # Special note: remedial placement exemption (e.g., 121601099 / 121602099)
                missing_prereqs.append(p)

        if missing_prereqs:
            status = "blocked"
            rule_codes.append("R1")
            names_desc = ", ".join(
                f"{p} ({course_map[p]['name']})" if p in course_map else p for p in missing_prereqs
            )
            reasons_ar.append(f"متطلب سابق غير مستوفى: {names_desc}.")
            reasons_en.append(f"Unmet prerequisite(s): {names_desc}.")
            citations.append(_quote_for_article(articles_by_num, 6, "قبل أن ينجح"))
        elif conditional_prereqs and status != "blocked":
            status = "conditional"
            names_desc = ", ".join(
                f"{p} ({course_map[p]['name']})" if p in course_map else p for p in conditional_prereqs
            )
            reasons_ar.append(f"مسموح بشرط النجاح في المتطلب السابق قيد الدراسة (تدرس): {names_desc}.")
            reasons_en.append(f"Conditionally allowed pending passing in-progress prerequisite(s): {names_desc}.")
            citations.append(_quote_for_article(articles_by_num, 6, "D أو أعلى"))
            rule_codes.append("R1-COND")

        # Check R2 (Art. 7): Corequisites
        missing_coreqs: list[str] = []
        for co in coreqs:
            if co in passed or co in in_progress:
                continue
            if co in sections_by_code and any(
                (s.get("seats_known", 0) == 0) or ((s.get("seats") or 0) > 0) for s in sections_by_code[co]
            ):
                continue  # Can be taken together in the same schedule
            missing_coreqs.append(co)
        if missing_coreqs and status != "blocked":
            status = "blocked"
            rule_codes.append("R2")
            reasons_ar.append(f"المتطلب المتزامن غير متاح في الجدول: {', '.join(missing_coreqs)}.")
            reasons_en.append(f"Required corequisite not available this term: {', '.join(missing_coreqs)}.")
            citations.append(_quote_for_article(articles_by_num, 7, "المتطلب المتزامن"))

        # Check difficulty info note (R9 / Art. 11)
        if diff >= 4 and status in {"allowed", "conditional", "repeatable"}:
            reasons_ar.append(f"مادة صعبة (مستوى الصعوبة {diff}/5) — الحد الأقصى {standing['max_hard_courses']} في الفصل.")
            reasons_en.append(f"Hard course (difficulty {diff}/5) — max {standing['max_hard_courses']} per term.")
            citations.append(_quote_for_article(articles_by_num, 11, "درجة صعوبة"))

        if not reasons_ar and status in {"allowed", "conditional"}:
            reasons_ar.append("مستوفية لجميع الشروط ومطروحة لهذا الفصل.")
            reasons_en.append("All prerequisites met and offered this term.")
            citations.append(_quote_for_article(articles_by_num, 8, "المواد المطروحة"))

        # Deduplicate citations by article number
        seen_art: set[int] = set()
        dedup_cit: list[dict[str, Any]] = []
        for cit in citations:
            if cit["article"] not in seen_art:
                seen_art.add(cit["article"])
                dedup_cit.append(cit)

        results.append(
            {
                "code": code,
                "name": name,
                "credits": credits,
                "difficulty": diff,
                "category": category,
                "status": status,
                "rule_codes": rule_codes,
                "reasons_ar": reasons_ar,
                "reasons_en": reasons_en,
                "citations": dedup_cit,
                "sections": course_secs,
                "alternate_offerings": alt_offered,
                "notes": notes,
                "prior_grade": prior_grade,
                "prerequisites": prereqs,
                "corequisites": coreqs,
            }
        )

    order = {"allowed": 0, "conditional": 1, "repeatable": 2, "in_progress": 3, "blocked": 4, "completed": 5}
    results.sort(key=lambda r: (order.get(r["status"], 9), r["code"]))
    return results


def validate_schedule_rules(
    *,
    chosen_sections: list[dict[str, Any]],
    courses_by_code: dict[str, dict[str, Any]],
    standing: dict[str, Any],
    advisor_approved_overload: bool = False,
    allow_under_12_graduating: bool = False,
    term: str | None = None,
    semester_type: str | None = None,
) -> list[dict[str, Any]]:
    """Validate a candidate schedule against ALL 9 mandatory rules (R1–R9).

    Policy Sign-Off updates:
    - #2: 1910011250 requires BOTH 1910011110 and 1910011111.
    - #3: Summer term (-S/-3 or semester_type='summer') max 9 credits (min 0).
      First/Second regular term min 9 credits (max 18, 21 overload, 12 probation).
    - #5: 80CH/90CH gates use completed_hours_without_remedial (excludes remedial 99 & exempt).

    Returns list of violations; empty list means 100% valid schedule.
    """
    violations: list[dict[str, Any]] = []
    passed = standing["passed_grades"]
    in_progress = set(standing["in_progress_codes"])
    completed_hours = int(standing.get("completed_hours_without_remedial", standing.get("passed_plan_hours", standing["completed_hours"])))
    on_probation = bool(standing["on_probation"])
    gpa = float(standing["gpa"])
    inferred_term = term or next((s.get("term") for s in chosen_sections if s.get("term")), None)
    sem_norm = (semester_type or "").strip().lower()
    summer = (sem_norm == "summer") if sem_norm in {"first", "second", "summer"} else is_summer_term(inferred_term)

    chosen_codes: list[str] = []
    code_counts: dict[str, int] = {}
    total_credits = 0
    hard_count = 0

    def _viol(rule: str, article: int, course: str, msg_en: str, msg_ar: str) -> dict[str, Any]:
        return {
            "rule": rule,
            "article": article,
            "course": course,
            "message": msg_en,
            "message_en": msg_en,
            "message_ar": msg_ar,
        }

    for sec in chosen_sections:
        code = sec["code"]
        chosen_codes.append(code)
        code_counts[code] = code_counts.get(code, 0) + 1
        course = courses_by_code.get(code)
        cr = int(course["credits"]) if course else int(sec.get("credits") or 0)
        total_credits += cr
        if course and int(course.get("difficulty") or 2) >= 4:
            hard_count += 1

        # R6: Offered
        if not sec.get("term"):
            violations.append(_viol("R6", 8, code, f"{code} is not offered this term.", f"المادة {code} غير مطروحة لهذا الفصل."))
        # R5: Seat free if seats listed
        if sec.get("seats_known", 0) == 1 and int(sec.get("seats") or 0) <= 0:
            violations.append(
                _viol(
                    "R5", 10, code,
                    f"{code} section {sec.get('section')} is full (0 seats).",
                    f"الشعبة {sec.get('section')} للمادة {code} ممتلئة (0 مقاعد متاحة).",
                )
            )
        # R7: Passed >= C cannot repeat
        if code in passed and passed[code] not in REPEATABLE_GRADES:
            violations.append(
                _viol(
                    "R7", 12, code,
                    f"{code} already passed with {passed[code]} (>= C); cannot repeat.",
                    f"المادة {code} مجتازة مسبقاً بتقدير {passed[code]} (C أو أعلى) ولا يجوز إعادتها.",
                )
            )
        # R1: Prerequisites (Policy Sign-Off #2 & #5)
        if course:
            for p in effective_prerequisites(course):
                m_ch = re.match(r"^(\d+)CH$", p, re.I)
                if m_ch:
                    if completed_hours < int(m_ch.group(1)):
                        violations.append(
                            _viol(
                                "R1", 6, code,
                                f"{code} requires {p} (have {completed_hours}).",
                                f"المادة {code} تتطلب إنجاز {m_ch.group(1)} ساعة معتمدة (المنجز حالياً: {completed_hours}).",
                            )
                        )
                elif p not in passed and p not in in_progress:
                    violations.append(
                        _viol(
                            "R1", 6, code,
                            f"{code} missing prerequisite {p}.",
                            f"المادة {code} تتطلب اجتياز المتطلب السابق {p} أولاً.",
                        )
                    )

    # R8: Exactly one section per course
    for code, cnt in code_counts.items():
        if cnt > 1:
            violations.append(
                _viol(
                    "R8", 10, code,
                    f"{code} appears in {cnt} sections (max 1).",
                    f"تم اختيار {cnt} شعب للمادة {code} (المسموح شعبة واحدة فقط لكل مادة).",
                )
            )

    # R2: Corequisites
    chosen_set = set(chosen_codes)
    for code in chosen_set:
        course = courses_by_code.get(code)
        if not course:
            continue
        for co in split_codes(course.get("corequisites", "")):
            if co not in passed and co not in in_progress and co not in chosen_set:
                violations.append(
                    _viol(
                        "R2", 7, code,
                        f"{code} requires corequisite {co} in the same schedule.",
                        f"المادة {code} تتطلب تسجيل المتطلب المتزامن {co} في نفس الجدول.",
                    )
                )

    # R3: Time overlap (even 1 minute)
    for i in range(len(chosen_sections)):
        for j in range(i + 1, len(chosen_sections)):
            if sections_overlap(chosen_sections[i], chosen_sections[j]):
                a, b = chosen_sections[i], chosen_sections[j]
                violations.append(
                    _viol(
                        "R3", 9, f"{a['code']},{b['code']}",
                        f"Time overlap between {a['code']} sec {a['section']} and {b['code']} sec {b['section']}.",
                        f"يوجد تعارض زمني بين {a['code']} (شعبة {a['section']}) و{b['code']} (شعبة {b['section']}).",
                    )
                )

    # R4: Credit limits (Policy Sign-Off #3: summer max 9 / min 0; regular min 9, max 18 / 21 overload / 12 probation)
    if summer:
        if total_credits > 9:
            violations.append(
                _viol(
                    "R4", 4, "",
                    f"Summer term maximum load is 9 credits, got {total_credits}.",
                    f"الحد الأقصى في الفصل الصيفي هو 9 ساعات معتمدة (المختار حالياً: {total_credits}).",
                )
            )
    else:
        if on_probation:
            if total_credits > 12:
                violations.append(
                    _viol(
                        "R4", 5, "",
                        f"On probation (GPA {gpa} < 2.0): max 12 credits, got {total_credits}.",
                        f"تحت الإنذار الأكاديمي (المعدل {gpa} < 2.0) الحد الأقصى 12 ساعة (المختار: {total_credits}).",
                    )
                )
        else:
            if total_credits > 21:
                violations.append(
                    _viol(
                        "R4", 4, "",
                        f"Absolute max is 21 credits, got {total_credits}.",
                        f"الحد الأقصى المطلق هو 21 ساعة معتمدة (المختار: {total_credits}).",
                    )
                )
            elif total_credits > 18:
                if gpa < 3.0 or not advisor_approved_overload:
                    violations.append(
                        _viol(
                            "R4", 4, "",
                            f"Over 18 credits ({total_credits}) requires GPA >= 3.0 and advisor approval.",
                            f"تجاوز 18 ساعة ({total_credits} ساعة) يشترط معدلاً ≥ 3.0 وموافقة المرشد الأكاديمي.",
                        )
                    )
        if total_credits < 9 and not allow_under_12_graduating:
            violations.append(
                _viol(
                    "R4", 3, "",
                    f"Minimum load is 9 credits, got {total_credits}.",
                    f"الحد الأدنى للعبء الدراسي هو 9 ساعات معتمدة (المختار: {total_credits}).",
                )
            )

    # R9: Max hard courses
    max_hard = 1 if on_probation else 2
    if hard_count > max_hard:
        violations.append(
            _viol(
                "R9", 11, "",
                f"Too many hard courses (difficulty >= 4): {hard_count} > max {max_hard}.",
                f"عدد المواد الصعبة (صعوبة ≥ 4) هو {hard_count} ويتجاوز الحد الأقصى المسموح ({max_hard}).",
            )
        )

    return violations
