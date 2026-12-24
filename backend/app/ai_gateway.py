from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from .arabic import detect_prompt_injection, detect_style_and_dialect, normalize_arabic, normalize_digits
from .config import settings
from .db import utc_now

_DAY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Sun", re.compile(r"\b(sun|sunday)\b|الاحد|احد", re.I)),
    ("Mon", re.compile(r"\b(mon|monday)\b|الاثنين|اثنين", re.I)),
    ("Tue", re.compile(r"\b(tue|tuesday)\b|الثلاثاء|ثلاثاء", re.I)),
    ("Wed", re.compile(r"\b(wed|wednesday)\b|الاربعاء|اربعاء", re.I)),
    ("Thu", re.compile(r"\b(thu|thursday)\b|الخميس|خميس", re.I)),
    ("Sat", re.compile(r"\b(sat|saturday)\b|السبت|سبت", re.I)),
]


def strip_pii_and_log(
    conn: sqlite3.Connection,
    *,
    student: dict[str, Any] | None,
    purpose: str,
    raw_text: str,
    extra_payload: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any], int]:
    """MANDATORY server-side PII stripping middleware before ANY AI call.

    Strips: student full_name, university_id, email, phone-like patterns, and ID tokens.
    Logs the redacted outbound payload shape to outbound_ai_logs for inspection.
    """
    sanitized = raw_text or ""
    stripped_fields: list[str] = []
    pii_values: list[tuple[str, str]] = []

    if student:
        for field, marker in [
            ("full_name", "[STUDENT_NAME]"),
            ("university_id", "[UNIVERSITY_ID]"),
            ("email", "[STUDENT_EMAIL]"),
        ]:
            val = str(student.get(field) or "").strip()
            if val:
                pii_values.append((field, val))
                if val in sanitized or val.lower() in sanitized.lower():
                    sanitized = re.sub(re.escape(val), marker, sanitized, flags=re.I)
                    stripped_fields.append(field)
                # Also strip individual name parts (>= 3 chars)
                if field == "full_name":
                    for part in val.split():
                        if len(part) >= 3 and re.search(re.escape(part), sanitized, re.I):
                            sanitized = re.sub(re.escape(part), "[NAME_PART]", sanitized, flags=re.I)
                            if "full_name" not in stripped_fields:
                                stripped_fields.append("full_name")

    # Generic regex scrubbing for emails, Northfield IDs (2024-0457 / 8800215), and phone numbers
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", sanitized):
        sanitized = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[EMAIL]", sanitized)
        stripped_fields.append("email_pattern")
    if re.search(r"\b20\d{2}-\d{3,5}\b", sanitized):
        sanitized = re.sub(r"\b20\d{2}-\d{3,5}\b", "[STUDENT_ID_PATTERN]", sanitized)
        stripped_fields.append("university_id_pattern")
    if re.search(r"\b07\d{8}\b", sanitized):
        sanitized = re.sub(r"\b07\d{8}\b", "[PHONE]", sanitized)
        stripped_fields.append("phone_pattern")

    payload = {
        "purpose": purpose,
        "provider": settings.AI_MODE,
        "text": sanitized,
        "context": extra_payload or {},
    }
    preview = json.dumps(payload, ensure_ascii=False)[:1500]

    # Verify ZERO leak of known student PII inside outbound payload preview
    leak_passed = 1
    for _, val in pii_values:
        if len(val) >= 3 and val.lower() in preview.lower():
            leak_passed = 0
            break

    cur = conn.execute(
        """
        INSERT INTO outbound_ai_logs (student_id, purpose, provider, pii_fields_stripped_json, redacted_payload_preview, leak_check_passed, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            student["id"] if student else None,
            purpose,
            settings.AI_MODE,
            json.dumps(sorted(set(stripped_fields)), ensure_ascii=False),
            preview,
            leak_passed,
            utc_now(),
        ),
    )
    return sanitized, payload, int(cur.lastrowid)


def parse_student_request_local(
    *,
    conn: sqlite3.Connection,
    student: dict[str, Any],
    request_text: str,
    catalog_courses: list[dict[str, Any]],
    has_approved_overload_review: bool = False,
) -> dict[str, Any]:
    """Offline bilingual Arabic (incl. Levantine/Jordanian) + English NLU parser.

    Separates:
      - conditions (hard constraints — never broken)
      - preferences (soft constraints — satisfied when possible, explained when not)
    Treats ALL user input strictly as data (prompt injections flagged & ignored).
    """
    sanitized_text, _, ai_log_id = strip_pii_and_log(
        conn,
        student=student,
        purpose="parse_schedule_intent",
        raw_text=request_text,
        extra_payload={"catalog_size": len(catalog_courses)},
    )

    norm = normalize_arabic(sanitized_text)
    digits_text = normalize_digits(sanitized_text)
    injection_flags = detect_prompt_injection(digits_text)

    conditions: dict[str, Any] = {
        "target_credits": None,
        "no_start_before_min": None,
        "no_end_after_min": None,
        "exclude_days": [],
        "include_courses": [],
        "exclude_courses": [],
        "advisor_approved_overload": has_approved_overload_review,
    }
    preferences: dict[str, Any] = {
        "free_days": [],
        "prefer_start_after_min": None,
    }
    understood_items: list[dict[str, str]] = []

    # 1) Credit hours (e.g., "15 ساعة", "١٥ ساعة", "15 credit hours", "18 credits")
    m_cr = re.search(r"\b(\d{1,2})\s*(?:ساعات?|ساعه|credit\s*hours?|credits?|hrs?|ch)\b", norm, re.I)
    if not m_cr:
        m_cr = re.search(r"(?:اسجل|سجل|بدي|want|need|take)\s*(\d{1,2})\b", norm, re.I)
    if m_cr:
        hrs = int(m_cr.group(1))
        if 1 <= hrs <= 40:
            conditions["target_credits"] = hrs
            understood_items.append({
                "kind": "condition",
                "text_en": f"{hrs} credit hours",
                "text_ar": f"{hrs} ساعة معتمدة",
            })

    # 2) "No 8 o'clock lectures" / "ما بدي محاضرات الساعة 8" / "no classes before 9:30"
    m_no8 = re.search(
        r"(?:ما\s*بدي|بدون|مش|لا\s*اريد|no|avoid|don'?t\s*want|without)[^,.،؛]{0,30}?(?:الساعه|ساعه|before|at|قبل)?\s*(\d{1,2})(?::(\d{2}))?\s*(?:ص|am|o'?clock)?",
        norm,
        re.I,
    )
    if m_no8:
        hh = int(m_no8.group(1))
        mm = int(m_no8.group(2) or 0)
        if 6 <= hh <= 12:
            # e.g., "no 8 o'clock" -> nothing starting before 09:00; "before 9:30" -> 09:30
            if "قبل" in norm or "before" in norm:
                cutoff = hh * 60 + mm
                label_t = f"{hh:02d}:{mm:02d}"
            elif hh == 8 and mm == 0:
                cutoff = 9 * 60
                label_t = "09:00 (no 8:00 lectures)"
            else:
                cutoff = (hh + 1) * 60 if mm == 0 else hh * 60 + mm
                label_t = f"{cutoff // 60:02d}:{cutoff % 60:02d}"
            conditions["no_start_before_min"] = cutoff
            understood_items.append({
                "kind": "condition",
                "text_en": f"No lectures starting before {label_t}",
                "text_ar": f"بدون محاضرات قبل الساعة {label_t}",
            })

    # 3) Free days — distinguish PREFERENCE ("إذا بتقدر / if you can / prefer") vs CONDITION ("ما بدي / no")
    clauses = re.split(r"[،,;؛\.]|\band\b|\bو(?=(?:ال)?(?:خميس|اربعاء|ثلاثاء|اثنين|احد|سبت))", digits_text)
    for clause in clauses:
        cl_norm = normalize_arabic(clause)
        is_soft = any(
            k in cl_norm
            for k in ["اذا بتقدر", "اذا ممكن", "ان امكن", "يفضل", "بفضل", "if you can", "if possible", "prefer", "ideally", "try to"]
        )
        is_free_or_no = any(
            k in cl_norm
            for k in ["فاضي", "فراغ", "عطله", "اجازه", "بدون", "ما بدي", "لا اريد", "مش", "free", "off", "no ", "avoid", "without"]
        )
        if not (is_soft or is_free_or_no):
            continue
        for day_code, pat in _DAY_PATTERNS:
            if pat.search(cl_norm) or pat.search(clause):
                if is_soft:
                    if day_code not in preferences["free_days"]:
                        preferences["free_days"].append(day_code)
                        understood_items.append({
                            "kind": "preference",
                            "text_en": f"{day_code} free (if possible)",
                            "text_ar": f"يوم {day_code} فاضي (تفضيل إذا أمكن)",
                        })
                else:
                    if day_code not in conditions["exclude_days"]:
                        conditions["exclude_days"].append(day_code)
                        understood_items.append({
                            "kind": "condition",
                            "text_en": f"No lectures on {day_code}",
                            "text_ar": f"بدون محاضرات يوم {day_code}",
                        })

    # 4) Explicit course codes mentioned in prompt
    cat_codes = {c["code"] for c in catalog_courses}
    for code in re.findall(r"\b\d{8,11}\b", digits_text):
        if code in cat_codes:
            if any(k in norm for k in ["بدون", "ما بدي", "exclude", "skip", "not take"]):
                if code not in conditions["exclude_courses"]:
                    conditions["exclude_courses"].append(code)
            else:
                if code not in conditions["include_courses"]:
                    conditions["include_courses"].append(code)

    return {
        "ai_mode": settings.AI_MODE,
        "outbound_ai_log_id": ai_log_id,
        "sanitized_text": sanitized_text,
        "detected_style": detect_style_and_dialect(sanitized_text),
        "conditions": conditions,
        "preferences": preferences,
        "understood_items": understood_items,
        "injection_flags": injection_flags,
        "injection_notice_ar": (
            "تم رصد محاولة لتغيير القواعد داخل الطلب وتجاهلها كبيانات غير موثوقة — القواعد التسع تُطبَّق دائماً."
            if injection_flags
            else ""
        ),
        "injection_notice_en": (
            "Detected an instruction-override / prompt-injection attempt and treated it strictly as untrusted data. Rules R1–R9 remain unchanged."
            if injection_flags
            else ""
        ),
    }


def build_grounded_explanation(
    *,
    lang: str,
    intent: dict[str, Any],
    result: dict[str, Any],
    standing: dict[str, Any],
) -> dict[str, str]:
    """Generate concise, strictly grounded bilingual explanation adapting to student's dialect/style."""
    schedules = result.get("schedules") or []
    notices_ar = result.get("notices_ar") or []
    notices_en = result.get("notices_en") or []
    style = intent.get("detected_style", "arabic_formal")

    if not schedules:
        if style == "jordanian_casual":
            ar = "ما زبط نلاقي جدول بدون تعارض يغطي كل شروطك ضمن القواعد R1–R9. " + " ".join(notices_ar)
        else:
            ar = "لم يتم العثور على جدول خالٍ من التعارض يطابق الشروط ضمن القواعد R1–R9. " + " ".join(notices_ar)
        en = "No conflict-free schedule satisfies all requested conditions under rules R1–R9. " + " ".join(notices_en)
        return {"en": en.strip(), "ar": ar.strip(), "style": style}

    top = schedules[0]
    en_parts = [
        f"Found {len(schedules)} conflict-free schedule(s) (GPA {standing['gpa']}, "
        f"{standing['completed_hours']} completed hrs, {'probation' if standing['on_probation'] else 'good standing'}). "
        f"Best option has {top['total_credits']} credits and {top['hard_courses_count']}/{top['max_hard_courses']} hard courses."
    ]
    if style == "jordanian_casual":
        ar_parts = [
            f"جهّزتلك {len(schedules)} خيارات بدون أي تعارض (معدلك {standing['gpa']}، "
            f"ومنِجز {standing['completed_hours']} ساعة، {'وضع إنذار أكاديمي' if standing['on_probation'] else 'وضعك منتظم'}). "
            f"أحسن خيار طلع {top['total_credits']} ساعة وفيه {top['hard_courses_count']}/{top['max_hard_courses']} مواد صعبة."
        ]
    else:
        ar_parts = [
            f"تم اقتراح {len(schedules)} جدول/جداول خالية من التعارض (المعدل {standing['gpa']}، "
            f"الساعات المنجزة {standing['completed_hours']}، {'إنذار أكاديمي' if standing['on_probation'] else 'وضع أكاديمي منتظم'}). "
            f"أفضل خيار يتضمن {top['total_credits']} ساعة و{top['hard_courses_count']}/{top['max_hard_courses']} مواد صعبة."
        ]
    if intent.get("injection_flags"):
        en_parts.append(intent["injection_notice_en"])
        ar_parts.append(intent["injection_notice_ar"])
    if notices_en:
        en_parts.extend(notices_en)
        ar_parts.extend(notices_ar)
    if top.get("preferences_unsatisfied"):
        en_parts.append("Note: " + " ".join(top["preferences_unsatisfied"]))
        ar_parts.append(("تنبيه عالسريع: " if style == "jordanian_casual" else "ملاحظة حول التفضيلات: ") + " ".join(top["preferences_unsatisfied"]))
    en_parts.append("Advisory only — the system never registers you automatically (Art. 19).")
    ar_parts.append(
        "هاد اقتراح استشاري فقط — التسجيل النهائي بكون من خلالك (المادة 19)."
        if style == "jordanian_casual"
        else "هذا الاقتراح استشاري فقط ولا يُعد تسجيلاً نهائياً (المادة 19)."
    )
    return {"en": " ".join(en_parts), "ar": " ".join(ar_parts), "style": style}
