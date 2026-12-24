from __future__ import annotations

import re
from typing import Any

from .arabic import GRADE_POINTS, PASSING_GRADES, REPEATABLE_GRADES, normalize_arabic, parse_term_key
from .data_loader import find_same_name_different_code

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


def compute_academic_standing(plan_courses: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministically compute GPA, completed hours, and probation status per Art. 5, 12, 13, 14, 15.

    - Art. 12: Repeated courses use only the latest graded attempt in GPA and count credits once.
    - Art. 13/14: W and I do not count in GPA or completed hours.
    - In-progress ('تدرس') counts in neither GPA nor completed hours.
    - 'retaking_failed' ('تدرس/هـ') counts as F (0.0) in GPA to reflect prior fail while being retaken.
    - Exempt remedial courses ('معفى') count toward total completed hours when flagged include_in_kb, never GPA.
    """
    ordered = sorted(
        enumerate(plan_courses),
        key=lambda pair: (parse_term_key(pair[1].get("term", "")), pair[0]),
    )

    latest_by_code: dict[str, dict[str, Any]] = {}
    exempt_hours = 0
    in_progress_hours = 0
    in_progress_codes: set[str] = set()
    retaking_failed_codes: set[str] = set()
    attempts_history: dict[str, list[dict[str, Any]]] = {}

    for _, row in ordered:
        if not row.get("include_in_kb", 1):
            continue
        code = (row.get("catalog_code") or row.get("raw_code") or "").strip()
        if not code:
            continue
        status = row.get("status", "unknown")
        grade = (row.get("grade") or "").strip().upper()
        credits = int(row.get("credits") or 0)

        attempts_history.setdefault(code, []).append(
            {"term": row.get("term", ""), "grade": grade, "status": status, "credits": credits}
        )

        if status == "exempt":
            exempt_hours += credits
            continue
        if status == "in_progress":
            in_progress_hours += credits
            in_progress_codes.add(code)
            continue
        if status == "retaking_failed":
            in_progress_hours += credits
            in_progress_codes.add(code)
            retaking_failed_codes.add(code)
            latest_by_code[code] = {"credits": credits, "grade": "F", "status": "retaking_failed", "term": row.get("term", "")}
            continue
        if status in {"withdrawn", "incomplete", "unknown"}:
            # Keep track of withdrawn/incomplete only if no graded attempt exists
            if code not in latest_by_code:
                latest_by_code[code] = {"credits": credits, "grade": grade, "status": status, "term": row.get("term", "")}
            continue
        # Graded attempt (passed or failed) replaces any previous attempt per Art. 12
        latest_by_code[code] = {"credits": credits, "grade": grade, "status": status, "term": row.get("term", "")}

    gpa_credits = 0
    gpa_points = 0.0
    passed_plan_hours = 0
    passed_grades: dict[str, str] = {}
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
            # P counts toward passed hours, NOT GPA (Art. 15)
            passed_plan_hours += cr
            passed_grades[code] = "P"
            continue
        if g in GRADE_POINTS:
            gpa_credits += cr
            gpa_points += cr * GRADE_POINTS[g]
            if g in PASSING_GRADES and st == "passed":
                passed_plan_hours += cr
                passed_grades[code] = g
            else:
                failed_codes.add(code)

    gpa = round(gpa_points / gpa_credits, 2) if gpa_credits > 0 else 0.0
    gpa_raw = (gpa_points / gpa_credits) if gpa_credits > 0 else 0.0
    completed_hours = passed_plan_hours + exempt_hours
    on_probation = gpa_credits > 0 and gpa < 2.0

    # Art. 15 classification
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
        "gpa": gpa,
        "gpa_raw": round(gpa_raw, 4),
        "gpa_credits": gpa_credits,
        "passed_plan_hours": passed_plan_hours,
        "exempt_hours": exempt_hours,
        "completed_hours": completed_hours,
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
        "max_credits": 12 if on_probation else 18,
        "max_credits_with_advisor": 12 if on_probation else (21 if gpa >= 3.0 else 18),
        "max_hard_courses": 1 if on_probation else 2,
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

    completed_hours = int(standing["completed_hours"])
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
        prereqs = split_codes(c.get("prerequisites", ""))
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
) -> list[dict[str, Any]]:
    """Validate a candidate schedule against ALL 9 mandatory rules (R1–R9).

    Returns list of violations; empty list means 100% valid schedule.
    """
    violations: list[dict[str, Any]] = []
    passed = standing["passed_grades"]
    in_progress = set(standing["in_progress_codes"])
    completed_hours = int(standing["completed_hours"])
    on_probation = bool(standing["on_probation"])
    gpa = float(standing["gpa"])

    chosen_codes: list[str] = []
    code_counts: dict[str, int] = {}
    total_credits = 0
    hard_count = 0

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
            violations.append({"rule": "R6", "article": 8, "course": code, "message": f"{code} is not offered this term."})
        # R5: Seat free if seats listed
        if sec.get("seats_known", 0) == 1 and int(sec.get("seats") or 0) <= 0:
            violations.append({"rule": "R5", "article": 10, "course": code, "message": f"{code} section {sec.get('section')} is full (0 seats)."})
        # R7: Passed >= C cannot repeat
        if code in passed and passed[code] not in REPEATABLE_GRADES:
            violations.append({"rule": "R7", "article": 12, "course": code, "message": f"{code} already passed with {passed[code]} (>= C); cannot repeat."})
        # R1: Prerequisites
        if course:
            for p in split_codes(course.get("prerequisites", "")):
                m_ch = re.match(r"^(\d+)CH$", p, re.I)
                if m_ch:
                    if completed_hours < int(m_ch.group(1)):
                        violations.append({"rule": "R1", "article": 6, "course": code, "message": f"{code} requires {p} (have {completed_hours})."})
                elif p not in passed and p not in in_progress:
                    violations.append({"rule": "R1", "article": 6, "course": code, "message": f"{code} missing prerequisite {p}."})

    # R8: Exactly one section per course
    for code, cnt in code_counts.items():
        if cnt > 1:
            violations.append({"rule": "R8", "article": 10, "course": code, "message": f"{code} appears in {cnt} sections (max 1)."})

    # R2: Corequisites
    chosen_set = set(chosen_codes)
    for code in chosen_set:
        course = courses_by_code.get(code)
        if not course:
            continue
        for co in split_codes(course.get("corequisites", "")):
            if co not in passed and co not in in_progress and co not in chosen_set:
                violations.append({"rule": "R2", "article": 7, "course": code, "message": f"{code} requires corequisite {co} in the same schedule."})

    # R3: Time overlap (even 1 minute)
    for i in range(len(chosen_sections)):
        for j in range(i + 1, len(chosen_sections)):
            if sections_overlap(chosen_sections[i], chosen_sections[j]):
                a, b = chosen_sections[i], chosen_sections[j]
                violations.append({
                    "rule": "R3", "article": 9,
                    "course": f"{a['code']},{b['code']}",
                    "message": f"Time overlap between {a['code']} sec {a['section']} and {b['code']} sec {b['section']}.",
                })

    # R4: Credit limits
    if on_probation:
        if total_credits > 12:
            violations.append({"rule": "R4", "article": 5, "course": "", "message": f"On probation (GPA {gpa} < 2.0): max 12 credits, got {total_credits}."})
    else:
        if total_credits > 21:
            violations.append({"rule": "R4", "article": 4, "course": "", "message": f"Absolute max is 21 credits, got {total_credits}."})
        elif total_credits > 18:
            if gpa < 3.0 or not advisor_approved_overload:
                violations.append({"rule": "R4", "article": 4, "course": "", "message": f"Over 18 credits ({total_credits}) requires GPA >= 3.0 and advisor approval."})
    if total_credits < 12 and not allow_under_12_graduating:
        violations.append({"rule": "R4", "article": 3, "course": "", "message": f"Minimum load is 12 credits, got {total_credits}."})

    # R9: Max hard courses
    max_hard = 1 if on_probation else 2
    if hard_count > max_hard:
        violations.append({"rule": "R9", "article": 11, "course": "", "message": f"Too many hard courses (difficulty >= 4): {hard_count} > max {max_hard}."})

    return violations
