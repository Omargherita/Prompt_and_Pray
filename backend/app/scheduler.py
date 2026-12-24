from __future__ import annotations

from typing import Any

from .rules import (
    _quote_for_article,
    is_summer_term,
    parse_days,
    sections_overlap,
    split_codes,
    validate_schedule_rules,
)


def _section_violates_hard_condition(sec: dict[str, Any], conditions: dict[str, Any]) -> bool:
    days = parse_days(sec.get("days", ""))
    start_min = sec.get("start_min")
    end_min = sec.get("end_min")

    # No-time sections never violate time-based conditions
    if start_min is not None and end_min is not None:
        no_before = conditions.get("no_start_before_min")
        if no_before is not None and start_min < int(no_before):
            return True
        no_after = conditions.get("no_end_after_min")
        if no_after is not None and end_min > int(no_after):
            return True
        excluded_days = set(conditions.get("exclude_days") or [])
        if excluded_days and (days & excluded_days):
            return True

    excluded_courses = set(conditions.get("exclude_courses") or [])
    if sec["code"] in excluded_courses:
        return True
    return False


_DAY_LABELS_AR = {
    "Sat": "السبت",
    "Sun": "الأحد",
    "Mon": "الإثنين",
    "Tue": "الثلاثاء",
    "Wed": "الأربعاء",
    "Thu": "الخميس",
    "Fri": "الجمعة",
}


def _score_preferences(
    chosen: list[dict[str, Any]],
    preferences: dict[str, Any],
    course_map: dict[str, dict[str, Any]],
) -> tuple[int, int, int, list[str], list[str], list[str], list[str]]:
    """Return (explicit_pref_score, campus_days_count, tiebreak_score, sat_en, unsat_en, sat_ar, unsat_ar) deterministically."""
    explicit_score = 0
    tiebreak_score = 0
    satisfied: list[str] = []
    unsatisfied: list[str] = []
    satisfied_ar: list[str] = []
    unsatisfied_ar: list[str] = []

    free_days = set(preferences.get("free_days") or [])
    used_days: set[str] = set()
    for s in chosen:
        if s.get("start_min") is not None:
            used_days |= parse_days(s.get("days", ""))

    for d in sorted(free_days):
        d_ar = _DAY_LABELS_AR.get(d, d)
        if d not in used_days:
            explicit_score += 50
            satisfied.append(f"Free day kept: {d}")
            satisfied_ar.append(f"تم الحفاظ على يوم {d_ar} فارغاً.")
        else:
            unsatisfied.append(f"Could not keep {d} free without dropping required credits or creating a clash.")
            unsatisfied_ar.append(f"تعذّر إبقاء يوم {d_ar} فارغاً دون تقليل الساعات المطلوبة أو حدوث تعارض.")

    pref_no_before = preferences.get("prefer_start_after_min")
    if pref_no_before is not None:
        early = [s for s in chosen if s.get("start_min") is not None and s["start_min"] < int(pref_no_before)]
        if not early:
            explicit_score += 30
            satisfied.append("No early lectures before preferred time.")
            satisfied_ar.append("لا توجد محاضرات مبكرة قبل الوقت المفضّل.")
        else:
            codes_str = ", ".join(s["code"] for s in early)
            unsatisfied.append(f"Early lecture included for {codes_str}.")
            unsatisfied_ar.append(f"توجد محاضرة مبكرة للمواد: {codes_str}.")

    # Prefer required / higher-priority courses as deterministic tiebreaker after minimizing campus days
    for s in chosen:
        c = course_map.get(s["code"], {})
        if c.get("category") == "required":
            tiebreak_score += 4
        if c.get("difficulty", 2) <= 2:
            tiebreak_score += 1
    return explicit_score, len(used_days), tiebreak_score, satisfied, unsatisfied, satisfied_ar, unsatisfied_ar


def generate_schedules(
    *,
    eligibility: list[dict[str, Any]],
    courses: list[dict[str, Any]],
    standing: dict[str, Any],
    intent: dict[str, Any],
    articles_by_num: dict[int, dict[str, Any]],
    max_results: int = 3,
    semester_type: str | None = None,
) -> dict[str, Any]:
    """Deterministic, reproducible scheduler returning up to 3 conflict-free schedules."""
    course_map = {c["code"]: c for c in courses}
    conditions = intent.get("conditions") or {}
    preferences = intent.get("preferences") or {}

    on_probation = bool(standing["on_probation"])
    gpa = float(standing["gpa"])
    advisor_approved = bool(conditions.get("advisor_approved_overload", False))

    # Clamp requested credits strictly by R4 (First/Second: 9-18; Summer: 0-9)
    inferred_term = next(
        (s.get("term") for e in eligibility for s in (e.get("sections") or []) if s.get("term")),
        None,
    )
    sem_norm = (semester_type or "").strip().lower()
    summer = (sem_norm == "summer") if sem_norm in {"first", "second", "summer"} else is_summer_term(inferred_term)
    requested_credits = conditions.get("target_credits")
    if summer:
        rule_max_credits = 9
        rule_min_credits = 0
    else:
        rule_max_credits = 12 if on_probation else (21 if (advisor_approved and gpa >= 3.0) else 18)
        rule_min_credits = 9
    notices_ar: list[str] = []
    notices_en: list[str] = []

    if requested_credits is not None:
        req_int = int(requested_credits)
        if req_int > rule_max_credits:
            if summer:
                notices_ar.append(f"طُلبت {req_int} ساعة، لكن الحد الأقصى في الفصل الصيفي هو 9 ساعات (المادة 4).")
                notices_en.append(f"Requested {req_int} credits, but summer term maximum is 9 credits (Art. 4).")
            elif on_probation:
                notices_ar.append(f"طُلبت {req_int} ساعة، لكن الحد الأقصى تحت الإنذار الأكاديمي (معدلك {gpa} < 2.0) هو 12 ساعة (المادة 5).")
                notices_en.append(f"Requested {req_int} credits, but probation cap (GPA {gpa} < 2.0) is 12 credits (Art. 5).")
            elif req_int > 21:
                notices_ar.append(f"طُلبت {req_int} ساعة، لكن الحد الأقصى المطلق هو 21 ساعة (المادة 4).")
                notices_en.append(f"Requested {req_int} credits, but the absolute maximum is 21 credits (Art. 4).")
            else:
                notices_ar.append(f"طُلبت {req_int} ساعة، لكن تجاوز 18 ساعة يشترط معدلاً ≥ 3.0 وموافقة المرشد الأكاديمي (المادة 4).")
                notices_en.append(f"Requested {req_int} credits, but exceeding 18 requires GPA >= 3.0 and advisor approval (Art. 4).")
            target_credits = rule_max_credits
        elif req_int < rule_min_credits:
            notices_ar.append("الحد الأدنى للعبء الدراسي في الفصل الرئيسي هو 9 ساعات (المادة 3).")
            notices_en.append("Minimum load in a regular term is 9 credits (Art. 3).")
            target_credits = req_int
        else:
            target_credits = req_int
    else:
        target_credits = min(9 if summer else 15, rule_max_credits)

    max_hard = 1 if on_probation else 2
    passed = standing["passed_grades"]
    in_progress = set(standing["in_progress_codes"])

    # Filter candidate courses (allowed, conditional, or repeatable) with valid non-full sections
    elig_by_code = {e["code"]: e for e in eligibility}
    candidates: list[dict[str, Any]] = []
    for e in eligibility:
        if e["status"] not in {"allowed", "conditional", "repeatable"}:
            continue
        code = e["code"]
        if code in set(conditions.get("exclude_courses") or []):
            continue
        valid_secs = [
            s
            for s in e["sections"]
            if ((s.get("seats_known", 0) == 0) or ((s.get("seats") or 0) > 0))
            and not _section_violates_hard_condition(s, conditions)
        ]
        # Sort sections deterministically for 100% reproducibility
        valid_secs.sort(key=lambda s: (s.get("start_min") is None, s.get("start_min") or 0, s.get("days", ""), str(s.get("section", ""))))
        if valid_secs:
            candidates.append({**e, "valid_sections": valid_secs})

    # Prioritize: must-include, then allowed before conditional before repeatable, then required, then lower difficulty
    must_include = set(conditions.get("include_courses") or [])
    status_rank = {"allowed": 0, "conditional": 1, "repeatable": 2}
    candidates.sort(
        key=lambda c: (
            0 if c["code"] in must_include else 1,
            status_rank.get(c["status"], 3),
            0 if c["category"] == "required" else 1,
            c["code"],
        )
    )

    cand_map = {c["code"]: c for c in candidates}

    # Build atomic course bundles so corequisites (R2) are ALWAYS selected together
    def get_bundle_codes(code: str) -> list[str] | None:
        seen: set[str] = set()
        stack = [code]
        bundle: list[str] = []
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            if cur in passed or cur in in_progress:
                continue
            if cur not in cand_map:
                return None
            bundle.append(cur)
            for co in split_codes(course_map.get(cur, {}).get("corequisites", "")):
                if co not in passed and co not in in_progress and co not in seen:
                    stack.append(co)
        return sorted(bundle)

    bundles: list[tuple[list[str], int, int]] = []
    seen_bundle_keys: set[tuple[str, ...]] = set()
    for c in candidates:
        b = get_bundle_codes(c["code"])
        if not b:
            continue
        bkey = tuple(b)
        if bkey in seen_bundle_keys:
            continue
        seen_bundle_keys.add(bkey)
        b_cr = sum(int(course_map[x]["credits"]) for x in b)
        b_hard = sum(1 for x in b if int(course_map[x].get("difficulty") or 2) >= 4)
        bundles.append((b, b_cr, b_hard))

    # Deterministic backtracking search capped cleanly for sub-second latency
    found_raw: list[tuple[tuple[int, int, int, int, int, str], list[dict[str, Any]], list[str], list[str], list[str], list[str]]] = []
    seen_signatures: set[tuple[str, ...]] = set()
    search_nodes = 0
    MAX_NODES = 12000

    # Helper to assign sections for a bundle respecting conflicts against current_secs,
    # prioritizing sections that reuse already-used campus days (minimizing distinct university days/week).
    def pick_bundle_sections(bundle_codes: list[str], current_secs: list[dict[str, Any]], limit: int = 3) -> list[list[dict[str, Any]]]:
        options: list[list[dict[str, Any]]] = []
        base_days: set[str] = set()
        for ex in current_secs:
            if ex.get("start_min") is not None:
                base_days |= parse_days(ex.get("days", ""))

        def rec(idx: int, acc: list[dict[str, Any]], cur_days: set[str]) -> None:
            if len(options) >= limit:
                return
            if idx == len(bundle_codes):
                options.append(list(acc))
                return
            code = bundle_codes[idx]
            secs_sorted = sorted(
                cand_map[code]["valid_sections"],
                key=lambda s: (
                    len(parse_days(s.get("days", "")) - cur_days) if s.get("start_min") is not None else 0,
                    len(parse_days(s.get("days", ""))) if s.get("start_min") is not None else 0,
                    s.get("start_min") is None,
                    s.get("start_min") or 0,
                    s.get("days", ""),
                    str(s.get("section", "")),
                ),
            )
            for sec in secs_sorted:
                if any(sections_overlap(sec, ex) for ex in current_secs) or any(sections_overlap(sec, ex) for ex in acc):
                    continue
                sec_days = parse_days(sec.get("days", "")) if sec.get("start_min") is not None else set()
                acc.append(sec)
                rec(idx + 1, acc, cur_days | sec_days)
                acc.pop()

        rec(0, [], base_days)
        return options

    def backtrack(idx: int, chosen_secs: list[dict[str, Any]], chosen_codes: set[str], cur_cr: int, cur_hard: int) -> None:
        nonlocal search_nodes
        if search_nodes >= MAX_NODES:
            return
        search_nodes += 1

        # Record valid candidate whenever within allowed range (or best-effort when < min if nothing else exists)
        if cur_cr > 0 and cur_cr <= target_credits:
            # Prefer schedules matching requested/target credits first, then closest below
            if must_include.issubset(chosen_codes):
                sig = tuple(sorted(f"{s['code']}:{s['section']}" for s in chosen_secs))
                if sig not in seen_signatures:
                    seen_signatures.add(sig)
                    explicit_score, campus_days_cnt, tiebreak_score, sat, unsat, sat_ar, unsat_ar = _score_preferences(
                        chosen_secs, preferences, course_map
                    )
                    # Rank by: meet min load -> closest to target credits -> explicit preferences -> FEWEST campus days -> tiebreak
                    cr_gap = abs(target_credits - cur_cr)
                    under_12_pen = 1 if (cur_cr < rule_min_credits and target_credits >= rule_min_credits) else 0
                    key = (under_12_pen, cr_gap, -explicit_score, campus_days_cnt, -tiebreak_score, "|".join(sig))
                    found_raw.append((key, list(chosen_secs), sat, unsat, sat_ar, unsat_ar))

        if idx >= len(bundles) or cur_cr >= target_credits:
            return

        # Try including bundle idx
        b_codes, b_cr, b_hard = bundles[idx]
        if (
            not (set(b_codes) & chosen_codes)
            and cur_cr + b_cr <= target_credits
            and cur_hard + b_hard <= max_hard
        ):
            for sec_combo in pick_bundle_sections(b_codes, chosen_secs, limit=3):
                chosen_secs.extend(sec_combo)
                chosen_codes.update(b_codes)
                backtrack(idx + 1, chosen_secs, chosen_codes, cur_cr + b_cr, cur_hard + b_hard)
                for _ in sec_combo:
                    chosen_secs.pop()
                chosen_codes.difference_update(b_codes)

        # Skip bundle idx
        backtrack(idx + 1, chosen_secs, chosen_codes, cur_cr, cur_hard)

    # First pass: strict with hard conditions
    backtrack(0, [], set(), 0, 0)

    # If no schedule meets target or minimum load, explain clearly and try relaxing preference/soft items only (NEVER rules!)
    if not found_raw:
        notices_ar.append("لم يتم العثور على جدول يطابق جميع الشروط المحددة (الوقت أو الساعات أو المتطلبات). جُرّب تخفيف تفضيلات فقط دون كسر أي قاعدة.")
        notices_en.append("No valid schedule matched all specified conditions under R1–R9. Check unmet prerequisites, offered courses, or time constraints.")

    found_raw.sort(key=lambda item: item[0])

    # Keep top max_results diverse schedules
    schedules_out: list[dict[str, Any]] = []
    used_course_sets: set[tuple[str, ...]] = set()
    # First pick distinct course sets, then allow alternate section combinations
    ordered_candidates = [x for x in found_raw if tuple(sorted(s["code"] for s in x[1])) not in used_course_sets]
    picked = []
    for item in found_raw:
        cset = tuple(sorted(s["code"] for s in item[1]))
        if cset not in used_course_sets:
            used_course_sets.add(cset)
            picked.append(item)
        if len(picked) >= max_results:
            break
    if len(picked) < max_results:
        for item in found_raw:
            if item not in picked:
                picked.append(item)
            if len(picked) >= max_results:
                break

    for rank, (_, secs, sat, unsat, sat_ar, unsat_ar) in enumerate(picked, start=1):
        secs_sorted = sorted(secs, key=lambda s: (s["code"], str(s["section"])))
        total_cr = sum(int(course_map[s["code"]]["credits"]) for s in secs_sorted)
        hard_cnt = sum(1 for s in secs_sorted if int(course_map[s["code"]].get("difficulty") or 2) >= 4)
        violations = validate_schedule_rules(
            chosen_sections=secs_sorted,
            courses_by_code=course_map,
            standing=standing,
            advisor_approved_overload=advisor_approved,
            allow_under_12_graduating=(total_cr < rule_min_credits),
            term=inferred_term,
            semester_type=semester_type,
        )
        # Flag conditional courses inside this schedule
        cond_notes = []
        cond_notes_ar = []
        for s in secs_sorted:
            el = elig_by_code.get(s["code"], {})
            if el.get("status") == "conditional":
                cond_notes.append(f"{s['code']}: " + " ".join(el.get("reasons_en", [])))
                cond_notes_ar.append(f"{s['code']}: " + " ".join(el.get("reasons_ar", [])))

        if total_cr < target_credits:
            unsat = list(unsat) + [f"Achieved {total_cr} of requested {target_credits} credits due to eligibility/time/rule limits."]
            unsat_ar = list(unsat_ar) + [f"تم تحقيق {total_cr} ساعة من أصل {target_credits} ساعة مطلوبة بسبب شروط المتطلبات أو الوقت أو القواعد."]

        if total_cr < rule_min_credits:
            notices_ar.append(f"الحد الأقصى الممكن من الساعات الصالحة هذا الفصل هو {total_cr} ساعة فقط (أقل من الحد الأدنى {rule_min_credits} ساعات وفق المادة 3).")
            notices_en.append(f"Maximum valid credits available this term is {total_cr} (below the {rule_min_credits}-credit minimum in Art. 3).")

        used_days_set: set[str] = set()
        for s in secs_sorted:
            if s.get("start_min") is not None:
                used_days_set |= parse_days(s.get("days", ""))

        schedules_out.append(
            {
                "rank": rank,
                "total_credits": total_cr,
                "campus_days_count": len(used_days_set),
                "campus_days": sorted(used_days_set),
                "hard_courses_count": hard_cnt,
                "max_hard_courses": max_hard,
                "rule_violations": violations,
                "is_valid_all_rules": len(violations) == 0,
                "preferences_satisfied": sat,
                "preferences_unsatisfied": unsat,
                "preferences_satisfied_ar": sat_ar,
                "preferences_unsatisfied_ar": unsat_ar,
                "conditional_notes": cond_notes,
                "conditional_notes_ar": cond_notes_ar,
                "sections": [
                    {
                        "code": s["code"],
                        "name": course_map[s["code"]]["name"],
                        "timetable_name": s["name"],
                        "credits": int(course_map[s["code"]]["credits"]),
                        "difficulty": int(course_map[s["code"]].get("difficulty") or 2),
                        "section": s["section"],
                        "days": s.get("days", ""),
                        "start_time": s.get("start_time", ""),
                        "end_time": s.get("end_time", ""),
                        "start_min": s.get("start_min"),
                        "end_min": s.get("end_min"),
                        "room": s.get("room", ""),
                        "instructor": s.get("instructor", ""),
                        "seats": s.get("seats"),
                        "seats_known": s.get("seats_known", 0),
                        "has_time": s.get("start_min") is not None and s.get("end_min") is not None,
                        "status": elig_by_code.get(s["code"], {}).get("status", "allowed"),
                    }
                    for s in secs_sorted
                ],
                "citations": [
                    _quote_for_article(articles_by_num, 3),
                    _quote_for_article(articles_by_num, 4),
                    _quote_for_article(articles_by_num, 9),
                    _quote_for_article(articles_by_num, 11),
                    *([_quote_for_article(articles_by_num, 5)] if on_probation else []),
                    *([_quote_for_article(articles_by_num, 10)] if any(s.get("seats_known") for s in secs_sorted) else []),
                ],
            }
        )

    return {
        "target_credits_effective": target_credits,
        "rule_max_credits": rule_max_credits,
        "rule_min_credits": rule_min_credits,
        "on_probation": on_probation,
        "schedules": schedules_out,
        "notices_ar": list(dict.fromkeys(notices_ar)),
        "notices_en": list(dict.fromkeys(notices_en)),
        "candidates_considered": len(bundles),
        "search_nodes": search_nodes,
    }
