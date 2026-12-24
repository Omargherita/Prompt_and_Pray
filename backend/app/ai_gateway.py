from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
from typing import Any

import httpx

from .arabic import detect_prompt_injection, detect_style_and_dialect, normalize_arabic, normalize_digits
from .config import settings
from .db import ALLOWED_CLI_BINARIES, detect_installed_cli_binaries, get_ai_settings, utc_now

_DAY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Sun", re.compile(r"\b(sun|sunday)\b|الاحد|احد", re.I)),
    ("Mon", re.compile(r"\b(mon|monday)\b|الاثنين|اثنين", re.I)),
    ("Tue", re.compile(r"\b(tue|tuesday)\b|الثلاثاء|ثلاثاء", re.I)),
    ("Wed", re.compile(r"\b(wed|wednesday)\b|الاربعاء|اربعاء", re.I)),
    ("Thu", re.compile(r"\b(thu|thursday)\b|الخميس|خميس", re.I)),
    ("Sat", re.compile(r"\b(sat|saturday)\b|السبت|سبت", re.I)),
]

_DAY_LABELS_AR: dict[str, str] = {
    "Sun": "الأحد",
    "Mon": "الإثنين",
    "Tue": "الثلاثاء",
    "Wed": "الأربعاء",
    "Thu": "الخميس",
    "Sat": "السبت",
    "Fri": "الجمعة",
}

_ARABIC_CHAR_CLASSES: dict[str, str] = {
    "ا": "[اأإآٱ]",
    "أ": "[اأإآٱ]",
    "إ": "[اأإآٱ]",
    "آ": "[اأإآٱ]",
    "ٱ": "[اأإآٱ]",
    "ة": "[ةه]",
    "ه": "[ةه]",
    "ي": "[يىئ]",
    "ى": "[يىئ]",
    "ئ": "[يىئ]",
    "و": "[وؤ]",
    "ؤ": "[وؤ]",
}

_DIGIT_CHAR_CLASSES: dict[str, str] = {
    "0": "[0٠۰]",
    "1": "[1١۱]",
    "2": "[2٢۲]",
    "3": "[3٣۳]",
    "4": "[4٤۴]",
    "5": "[5٥۵]",
    "6": "[6٦۶]",
    "7": "[7٧۷]",
    "8": "[8٨۸]",
    "9": "[9٩۹]",
}

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_HYPHEN_ID_RE = re.compile(r"(?<![\d٠-٩۰-۹])(?:20|٢٠|۲۰)[\d٠-٩۰-۹]{2}-[\d٠-٩۰-۹]{3,5}(?![\d٠-٩۰-۹])")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?(?:962|٩٦٢)|00(?:962|٩٦٢)|[0٠۰])[7٧۷][\d٠-٩۰-۹][-\s]?[\d٠-٩۰-۹]{3}[-\s]?[\d٠-٩۰-۹]{4}(?!\d)"
)
_CUED_ID_RE = re.compile(
    r"((?:رقم(?:ي|\s*الجامعي|\s*جامعي|\s*الطالب)|university\s*id|student\s*id|id\s*#?)\s*[:：\-]?\s*)([\d٠-٩۰-۹]{6,10})",
    re.I,
)


def _build_variant_pii_regex(val: str) -> re.Pattern[str]:
    """Build a regex matching Arabic spelling variants (ة/ه, أ/إ/آ/ا, ى/ي) and ASCII/Arabic-Indic digits."""
    parts: list[str] = []
    for ch in normalize_digits(val):
        if ch in _ARABIC_CHAR_CLASSES:
            parts.append(_ARABIC_CHAR_CLASSES[ch] + "[\u064B-\u065F\u0640]*")
        elif ch in _DIGIT_CHAR_CLASSES:
            parts.append(_DIGIT_CHAR_CLASSES[ch])
        elif ch.isspace():
            parts.append(r"\s+")
        else:
            parts.append(re.escape(ch))
    return re.compile("".join(parts), re.I)


def _scrub_text_pii(
    text: str,
    compiled_pii: list[tuple[str, str, re.Pattern[str]]],
    stripped_fields: list[str],
) -> str:
    sanitized = text or ""
    if not sanitized:
        return sanitized

    for field, marker, pat in compiled_pii:
        if pat.search(sanitized):
            sanitized = pat.sub(marker, sanitized)
            if field not in stripped_fields:
                stripped_fields.append(field)

    if _EMAIL_RE.search(sanitized):
        sanitized = _EMAIL_RE.sub("[EMAIL]", sanitized)
        if "email_pattern" not in stripped_fields:
            stripped_fields.append("email_pattern")
    if _HYPHEN_ID_RE.search(sanitized):
        sanitized = _HYPHEN_ID_RE.sub("[STUDENT_ID_PATTERN]", sanitized)
        if "university_id_pattern" not in stripped_fields:
            stripped_fields.append("university_id_pattern")
    if _PHONE_RE.search(sanitized):
        sanitized = _PHONE_RE.sub("[PHONE]", sanitized)
        if "phone_pattern" not in stripped_fields:
            stripped_fields.append("phone_pattern")
    if _CUED_ID_RE.search(sanitized):
        sanitized = _CUED_ID_RE.sub(r"\1[STUDENT_ID_PATTERN]", sanitized)
        if "university_id_pattern" not in stripped_fields:
            stripped_fields.append("university_id_pattern")

    return sanitized


def _scrub_extra_payload(
    obj: Any,
    compiled_pii: list[tuple[str, str, re.Pattern[str]]],
    stripped_fields: list[str],
) -> Any:
    if isinstance(obj, str):
        return _scrub_text_pii(obj, compiled_pii, stripped_fields)
    if isinstance(obj, dict):
        return {k: _scrub_extra_payload(v, compiled_pii, stripped_fields) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub_extra_payload(item, compiled_pii, stripped_fields) for item in obj]
    return obj


def strip_pii_and_log(
    conn: sqlite3.Connection,
    *,
    student: dict[str, Any] | None,
    purpose: str,
    raw_text: str,
    extra_payload: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any], int]:
    """MANDATORY server-side PII stripping middleware before ANY AI call.

    Strips: student full_name (and name parts across Arabic spelling variants),
    university_id (Western and Arabic-Indic digits), email, phone numbers, and ID tokens
    across both raw_text and extra_payload.
    Logs the redacted outbound payload shape to outbound_ai_logs with leak verification.
    """
    stripped_fields: list[str] = []
    pii_values: list[tuple[str, str]] = []
    compiled_pii: list[tuple[str, str, re.Pattern[str]]] = []

    if student:
        for field, marker in [
            ("full_name", "[STUDENT_NAME]"),
            ("university_id", "[UNIVERSITY_ID]"),
            ("email", "[STUDENT_EMAIL]"),
        ]:
            val = str(student.get(field) or "").strip()
            if val:
                pii_values.append((field, val))
                compiled_pii.append((field, marker, _build_variant_pii_regex(val)))
                if field == "full_name":
                    for part in val.split():
                        if len(part) >= 3:
                            pii_values.append(("full_name", part))
                            compiled_pii.append(("full_name", "[NAME_PART]", _build_variant_pii_regex(part)))

    sanitized = _scrub_text_pii(raw_text or "", compiled_pii, stripped_fields)
    safe_extra = _scrub_extra_payload(extra_payload or {}, compiled_pii, stripped_fields)

    active_cfg = get_ai_settings(conn, include_secret=False)
    active_provider = (
        f"cli_agent:{active_cfg['cli_binary']}"
        if active_cfg["mode"] == "cli_agent"
        else active_cfg["mode"]
    )

    payload = {
        "purpose": purpose,
        "provider": active_provider,
        "text": sanitized,
        "context": safe_extra,
    }
    preview = json.dumps(payload, ensure_ascii=False)[:1500]

    # Verify ZERO leak of known student PII inside outbound payload preview (raw + normalized variants)
    preview_lower = preview.lower()
    preview_ar_norm = normalize_arabic(preview)
    preview_digits = normalize_digits(preview).lower()
    leak_passed = 1
    for _, val in pii_values:
        if len(val) < 3:
            continue
        val_lower = val.lower()
        val_ar_norm = normalize_arabic(val)
        val_digits = normalize_digits(val).lower()
        if (
            val_lower in preview_lower
            or (val_ar_norm and len(val_ar_norm) >= 3 and val_ar_norm in preview_ar_norm)
            or (val_digits and len(val_digits) >= 3 and val_digits in preview_digits)
        ):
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
            active_provider,
            json.dumps(sorted(set(stripped_fields)), ensure_ascii=False),
            preview,
            leak_passed,
            utc_now(),
        ),
    )
    return sanitized, payload, int(cur.lastrowid)


def invoke_configured_ai_text(
    conn: sqlite3.Connection,
    *,
    student: dict[str, Any] | None,
    purpose: str,
    prompt_text: str,
    system_prompt: str = "",
) -> dict[str, Any]:
    """Invoke the Admin-configured CLI agent or API provider strictly on PII-stripped text.

    Always runs strip_pii_and_log() first. Falls back gracefully to local deterministic mode
    if mode is 'local_binary', binary/key is missing, or any external call fails.
    """
    sanitized, payload, ai_log_id = strip_pii_and_log(
        conn,
        student=student,
        purpose=purpose,
        raw_text=prompt_text,
    )
    cfg = get_ai_settings(conn, include_secret=True)
    mode = cfg["mode"]
    if mode == "local_binary":
        return {"used_external": False, "provider": "local_binary", "text": "", "outbound_ai_log_id": ai_log_id}

    full_prompt = f"{system_prompt.strip()}\n\n{sanitized}".strip() if system_prompt else sanitized

    if mode == "cli_agent":
        binary = cfg["cli_binary"]
        if binary not in ALLOWED_CLI_BINARIES:
            return {"used_external": False, "provider": "local_binary", "text": "", "outbound_ai_log_id": ai_log_id}
        detected_map = {item["name"]: item for item in detect_installed_cli_binaries()}
        resolved = (detected_map.get(binary) or {}).get("path") or shutil.which(binary)
        if not resolved:
            return {"used_external": False, "provider": f"cli_agent:{binary}", "text": "", "outbound_ai_log_id": ai_log_id}
        cmd_map = {
            "codex": [resolved, "exec", full_prompt],
            "gemini": [resolved, "-p", full_prompt],
            "claude": [resolved, "-p", full_prompt],
            "t3": [resolved, "-p", full_prompt],
            "t3-code": [resolved, "-p", full_prompt],
            "agy": [resolved, "-p", full_prompt],
            "opencode": [resolved, "run", full_prompt],
            "aider": [resolved, "--message", full_prompt, "--yes-always", "--no-git"],
        }
        cmd = cmd_map.get(binary)
        if not cmd:
            return {"used_external": False, "provider": f"cli_agent:{binary}", "text": "", "outbound_ai_log_id": ai_log_id}
        try:
            proc = subprocess.run(
                cmd,
                shell=False,
                capture_output=True,
                text=True,
                timeout=25,
                check=False,
            )
            out = (proc.stdout or "").strip()
            if proc.returncode == 0 and out:
                return {"used_external": True, "provider": f"cli_agent:{binary}", "text": out, "outbound_ai_log_id": ai_log_id}
        except Exception:
            pass
        return {"used_external": False, "provider": f"cli_agent:{binary}", "text": "", "outbound_ai_log_id": ai_log_id}

    api_key = str(cfg.get("api_key") or "").strip()
    if not api_key:
        return {"used_external": False, "provider": mode, "text": "", "outbound_ai_log_id": ai_log_id}

    try:
        if mode == "gemini":
            model = cfg.get("model") or settings.GEMINI_MODEL or "gemini-2.5-flash"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            r = httpx.post(
                url,
                params={"key": api_key},
                json={"contents": [{"parts": [{"text": full_prompt}]}]},
                timeout=20.0,
            )
            if r.status_code == 200:
                cands = r.json().get("candidates") or []
                parts = (cands[0].get("content") or {}).get("parts") or [] if cands else []
                txt = "".join(str(p.get("text") or "") for p in parts).strip()
                if txt:
                    return {"used_external": True, "provider": "gemini", "text": txt, "outbound_ai_log_id": ai_log_id}
        elif mode == "claude":
            model = cfg.get("model") or "claude-3-5-sonnet-latest"
            base = (cfg.get("base_url") or "https://api.anthropic.com").rstrip("/")
            r = httpx.post(
                f"{base}/v1/messages",
                headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
                json={
                    "model": model,
                    "max_tokens": 512,
                    "messages": [{"role": "user", "content": full_prompt}],
                },
                timeout=20.0,
            )
            if r.status_code == 200:
                blocks = r.json().get("content") or []
                txt = "".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text").strip()
                if txt:
                    return {"used_external": True, "provider": "claude", "text": txt, "outbound_ai_log_id": ai_log_id}
        elif mode == "codex":
            model = cfg.get("model") or settings.OPENAI_COMPAT_MODEL or "gpt-4o-mini"
            base = (cfg.get("base_url") or settings.OPENAI_COMPAT_BASE_URL or "https://api.openai.com/v1").rstrip("/")
            r = httpx.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": full_prompt}],
                },
                timeout=20.0,
            )
            if r.status_code == 200:
                choices = r.json().get("choices") or []
                txt = str((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
                if txt:
                    return {"used_external": True, "provider": "codex", "text": txt, "outbound_ai_log_id": ai_log_id}
    except Exception:
        pass
    return {"used_external": False, "provider": mode, "text": "", "outbound_ai_log_id": ai_log_id}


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
    detected_style = detect_style_and_dialect(sanitized_text)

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

    # Preserve colons for HH:MM time extraction (normalize_arabic strips ':')
    time_norm = (
        digits_text.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ة", "ه")
        .replace("ى", "ي")
        .lower()
    )

    # 2) "No 8 o'clock lectures" / "ما بدي محاضرات الساعة 8" / "no classes before 9:30"
    m_no_early = re.search(
        r"(?:ما\s*بدي|بدون|مش|لا\s*اريد|دون|no|avoid|don'?t\s*want|without)"
        r"[^,.،؛]{0,30}?"
        r"(?:الساعه|عالساعه|ساعه|محاضرات|محاضره|before|at|قبل)"
        r"[^,.،؛]{0,12}?"
        r"(\d{1,2})(?::(\d{2}))?\s*(?:صباحا|ص|am|o'?clock)?(?!\s*(?:ساعات|ساعه\s*معتمد|credit|hr))",
        time_norm,
        re.I,
    )
    if m_no_early and not re.search(r"(?:بعد|after)\s*(?:الساعه\s*)?" + re.escape(m_no_early.group(1)), m_no_early.group(0), re.I):
        hh = int(m_no_early.group(1))
        mm = int(m_no_early.group(2) or 0)
        if 6 <= hh <= 12:
            if "قبل" in m_no_early.group(0) or "before" in m_no_early.group(0).lower():
                cutoff = hh * 60 + mm
                label_en = f"{hh:02d}:{mm:02d}"
                label_ar = f"{hh:02d}:{mm:02d}"
            elif hh == 8 and mm == 0:
                cutoff = 9 * 60
                label_en = "09:00 (no 8:00 lectures)"
                label_ar = "09:00 (بدون محاضرات 8:00)"
            else:
                cutoff = (hh + 1) * 60 if mm == 0 else hh * 60 + mm
                label_en = f"{cutoff // 60:02d}:{cutoff % 60:02d}"
                label_ar = label_en
            conditions["no_start_before_min"] = cutoff
            understood_items.append({
                "kind": "condition",
                "text_en": f"No lectures starting before {label_en}",
                "text_ar": f"بدون محاضرات قبل الساعة {label_ar}",
            })

    # 2b) "No classes after 2 pm" / "ما بدي محاضرات بعد الساعة 2" / "finish before 15:00"
    m_no_late = re.search(
        r"(?:ما\s*بدي|بدون|مش|لا\s*اريد|دون|no|avoid|don'?t\s*want|without|finish\s*by)[^,.،؛]{0,30}?"
        r"(?:بعد|after|by)\s*(?:الساعه\s*)?(\d{1,2})(?::(\d{2}))?\s*(?:مساء|م|pm|الظهر|العصر)?",
        time_norm,
        re.I,
    )
    if m_no_late:
        hh = int(m_no_late.group(1))
        mm = int(m_no_late.group(2) or 0)
        if 1 <= hh <= 6:
            hh += 12
        if 12 <= hh <= 21:
            cutoff_end = hh * 60 + mm
            label_end = f"{hh:02d}:{mm:02d}"
            conditions["no_end_after_min"] = cutoff_end
            understood_items.append({
                "kind": "condition",
                "text_en": f"No lectures ending after {label_end}",
                "text_ar": f"بدون محاضرات بعد الساعة {label_end}",
            })

    # 3) Free days — distinguish PREFERENCE ("إذا بتقدر / if you can / prefer") vs CONDITION ("ما بدي / no")
    clauses = re.split(r"[،,;؛\.]|\band\b|\bو(?=(?:ال)?(?:خميس|اربعاء|ثلاثاء|اثنين|احد|سبت))", digits_text)
    for clause in clauses:
        cl_norm = normalize_arabic(clause)
        is_soft = any(
            k in cl_norm
            for k in ["اذا بتقدر", "اذا ممكن", "ان امكن", "يفضل", "بفضل", "لو بتقدر", "if you can", "if possible", "prefer", "ideally", "try to"]
        )
        is_free_or_no = any(
            k in cl_norm
            for k in ["فاضي", "فراغ", "عطله", "اجازه", "بدون", "ما بدي", "مابدي", "لا اريد", "مش", "free", "off", "no ", "avoid", "without"]
        )
        if not (is_soft or is_free_or_no):
            continue
        for day_code, pat in _DAY_PATTERNS:
            if pat.search(cl_norm) or pat.search(clause):
                day_ar = _DAY_LABELS_AR.get(day_code, day_code)
                if is_soft:
                    if day_code not in preferences["free_days"]:
                        preferences["free_days"].append(day_code)
                        understood_items.append({
                            "kind": "preference",
                            "text_en": f"{day_code} free (if possible)",
                            "text_ar": (
                                f"يوم {day_ar} فاضي (تفضيل إذا بزبط)"
                                if detected_style == "jordanian_casual"
                                else f"إبقاء يوم {day_ar} فارغاً (تفضيل إن أمكن)"
                            ),
                        })
                else:
                    if day_code not in conditions["exclude_days"]:
                        conditions["exclude_days"].append(day_code)
                        understood_items.append({
                            "kind": "condition",
                            "text_en": f"No lectures on {day_code}",
                            "text_ar": f"بدون محاضرات يوم {day_ar}",
                        })

    # 4) Explicit course codes mentioned in prompt
    cat_codes = {c["code"] for c in catalog_courses}
    for code in re.findall(r"\b\d{8,11}\b", digits_text):
        if code in cat_codes:
            if any(k in norm for k in ["بدون", "ما بدي", "مابدي", "exclude", "skip", "not take"]):
                if code not in conditions["exclude_courses"]:
                    conditions["exclude_courses"].append(code)
            else:
                if code not in conditions["include_courses"]:
                    conditions["include_courses"].append(code)

    if injection_flags:
        if detected_style == "jordanian_casual":
            inj_ar = "انتبه: في جملة بطلبك بتحاول تتجاوز القواعد، بس تجاهلناها كبيانات عادية — القواعد التسع R1–R9 بتتطبق دايماً بدون استثناء."
        else:
            inj_ar = "تنبيه أمني: تم رصد محاولة لتجاوز القواعد داخل الطلب ومعاملتها كبيانات غير موثوقة — تبقى القواعد التسع R1–R9 سارية دائماً."
        inj_en = "Detected an instruction-override / prompt-injection attempt and treated it strictly as untrusted data. Rules R1–R9 remain unchanged."
    else:
        inj_ar = ""
        inj_en = ""

    return {
        "ai_mode": settings.AI_MODE,
        "outbound_ai_log_id": ai_log_id,
        "sanitized_text": sanitized_text,
        "detected_style": detected_style,
        "conditions": conditions,
        "preferences": preferences,
        "understood_items": understood_items,
        "injection_flags": injection_flags,
        "injection_notice_ar": inj_ar,
        "injection_notice_en": inj_en,
    }


def _localize_pref_note_ar(note: str, style: str) -> str:
    """Translate standard English scheduler preference notes into Jordanian casual or formal MSA."""
    m_day = re.match(r"Could not keep (\w+) free", note)
    if m_day:
        day_ar = _DAY_LABELS_AR.get(m_day.group(1), m_day.group(1))
        if style == "jordanian_casual":
            return f"ما زبط نخلّي يوم {day_ar} فاضي بدون ما نخسر ساعات مطلوبة أو يصير تعارض."
        return f"تعذّر إبقاء يوم {day_ar} فارغاً دون إنقاص الساعات المطلوبة أو حدوث تعارض في المواعيد."
    m_early = re.match(r"Early lecture included for (.+?)\.?$", note)
    if m_early:
        codes = m_early.group(1)
        if style == "jordanian_casual":
            return f"اضطرينا نضيف محاضرة بكير للمادة ({codes}) عشان يكمل الجدول."
        return f"تضمّن الخيار محاضرة مبكرة للمادة ({codes}) لاستيفاء متطلبات الجدول."
    return note


def _arabic_count_schedules(n: int, casual: bool) -> str:
    if n == 1:
        return "خيار واحد" if casual else "جدولاً واحداً"
    if n == 2:
        return "خيارين" if casual else "جدولين"
    return f"{n} خيارات" if casual else f"{n} جداول"


def _arabic_count_hard(n: int, max_h: int) -> str:
    return f"{n}/{max_h} مواد صعبة"


def build_grounded_explanation(
    *,
    lang: str,
    intent: dict[str, Any],
    result: dict[str, Any],
    standing: dict[str, Any],
) -> dict[str, str]:
    """Generate concise, strictly grounded bilingual explanation adapting to student's dialect/style.

    Supports three distinct registers:
      - jordanian_casual: natural Jordanian university advisor tone
      - arabic_formal: polished formal Modern Standard Arabic (فصحى)
      - english_formal: polished formal academic English
    """
    schedules = result.get("schedules") or []
    notices_ar = result.get("notices_ar") or []
    notices_en = result.get("notices_en") or []
    style = intent.get("detected_style") or ("english_formal" if lang == "en" else "arabic_formal")

    if not schedules:
        if style == "jordanian_casual":
            ar = "للأسف ما زبط نلاقي جدول بدون تعارض يغطي كل شروطك ضمن القواعد R1–R9."
            if intent.get("injection_flags"):
                ar += " " + intent["injection_notice_ar"]
            if notices_ar:
                ar += " " + " ".join(notices_ar)
            ar += " جرّب تخفف شرط واحد (مثل يوم أو وقت) ومنعيد نرتّبلك إياه."
        else:
            ar = "تعذّر إيجاد جدول خالٍ من التعارض يستوفي جميع الشروط المطلوبة وفق القواعد R1–R9."
            if intent.get("injection_flags"):
                ar += " " + intent["injection_notice_ar"]
            if notices_ar:
                ar += " " + " ".join(notices_ar)
            ar += " يُنصح بتخفيف أحد القيود الزمنية وإعادة المحاولة."
        en_parts = ["No conflict-free schedule satisfies all requested conditions under rules R1–R9."]
        if intent.get("injection_flags"):
            en_parts.append(intent["injection_notice_en"])
        if notices_en:
            en_parts.extend(notices_en)
        en_parts.append("Consider relaxing one time or day constraint and trying again.")
        return {"en": " ".join(en_parts).strip(), "ar": ar.strip(), "style": style}

    top = schedules[0]
    n_sched = len(schedules)
    sched_word_en = "schedule" if n_sched == 1 else "schedules"
    standing_en = "academic probation" if standing["on_probation"] else "good academic standing"

    en_parts = [
        f"Prepared {n_sched} conflict-free {sched_word_en} based on your record "
        f"(GPA {standing['gpa']}, {standing['completed_hours']} completed credit hours, {standing_en}). "
        f"The top recommendation totals {top['total_credits']} credit hours with "
        f"{top['hard_courses_count']}/{top['max_hard_courses']} high-difficulty courses."
    ]

    if style == "jordanian_casual":
        ar_parts = [
            f"جهّزتلك {_arabic_count_schedules(n_sched, casual=True)} بدون أي تعارض "
            f"(معدلك {standing['gpa']}، ومنجز {standing['completed_hours']} ساعة، "
            f"{'عليك إنذار أكاديمي' if standing['on_probation'] else 'وضعك الأكاديمي تمام'}). "
            f"أحسن خيار طلع {top['total_credits']} ساعة وفيه {_arabic_count_hard(top['hard_courses_count'], top['max_hard_courses'])}."
        ]
    else:
        ar_parts = [
            f"تم إعداد {_arabic_count_schedules(n_sched, casual=False)} خالية من التعارض بناءً على سجلك الأكاديمي "
            f"(المعدل التراكمي {standing['gpa']}، الساعات المنجزة {standing['completed_hours']}، "
            f"{'تحت الإنذار الأكاديمي' if standing['on_probation'] else 'وضع أكاديمي منتظم'}). "
            f"يتضمن الخيار الأعلى أولوية {top['total_credits']} ساعة معتمدة "
            f"و{_arabic_count_hard(top['hard_courses_count'], top['max_hard_courses'])}."
        ]

    if intent.get("injection_flags"):
        en_parts.append(intent["injection_notice_en"])
        ar_parts.append(intent["injection_notice_ar"])
    if notices_en:
        en_parts.extend(notices_en)
        ar_parts.extend(notices_ar)
    if top.get("preferences_unsatisfied"):
        en_parts.append("Preference note: " + " ".join(top["preferences_unsatisfied"]))
        localized_notes = [_localize_pref_note_ar(n, style) for n in top["preferences_unsatisfied"]]
        prefix_ar = "تنبيه عالسريع: " if style == "jordanian_casual" else "ملاحظة حول التفضيلات: "
        ar_parts.append(prefix_ar + " ".join(localized_notes))

    en_parts.append("This recommendation is advisory only — the system never registers courses automatically (Article 19).")
    ar_parts.append(
        "هاد اقتراح استشاري فقط — التسجيل النهائي بكون من خلالك وما بنسجّل عنك تلقائياً (المادة 19)."
        if style == "jordanian_casual"
        else "هذا الاقتراح استشاري فقط ولا يُعد تسجيلاً نهائياً أو تلقائياً للمواد (المادة 19)."
    )
    return {"en": " ".join(en_parts), "ar": " ".join(ar_parts), "style": style}

