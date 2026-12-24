from __future__ import annotations

import re
import unicodedata

# Arabic-Indic and Extended Arabic-Indic digits -> Western ASCII digits
_ARABIC_DIGITS = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫،",
    "01234567890123456789.,",
)

# Arabic diacritics (tashkeel) and tatweel
_DIACRITICS_RE = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s\u0600-\u06FF]", re.UNICODE)

# Grade points according to Northfield Article 15 (default for official hackathon benchmarks)
GRADE_POINTS: dict[str, float] = {
    "A+": 4.0,
    "A": 4.0,
    "A-": 3.7,
    "B+": 3.3,
    "B": 3.0,
    "B-": 2.7,
    "C+": 2.3,
    "C": 2.0,
    "C-": 1.7,
    "D+": 1.3,
    "D": 1.0,
    "F": 0.0,
}

# Quarter-step Jordanian 4.0 scale (from user-provided regulation table)
JORDAN_GRADE_POINTS: dict[str, float] = {
    "A+": 4.00,
    "A": 3.75,
    "A-": 3.50,
    "B+": 3.25,
    "B": 3.00,
    "B-": 2.75,
    "C+": 2.50,
    "C": 2.25,
    "C-": 2.00,
    "D+": 1.75,
    "D": 1.50,
    "F": 0.00,
}

GRADING_SCALES: dict[str, dict[str, float]] = {
    "northfield_4_0": GRADE_POINTS,
    "jordan_4_0": JORDAN_GRADE_POINTS,
}


def is_remedial_99(code: str | None, name: str | None = "", bucket: str | None = "") -> bool:
    """Detect remedial / placement / '99' courses excluded from official GPA."""
    c = normalize_digits(str(code or "")).strip()
    n = normalize_arabic(str(name or ""))
    b = normalize_arabic(str(bucket or ""))
    if b in {"remedial", "الاستدراكي", "استدراكي", "المواد الاستدراكيه"}:
        return True
    if c.endswith(("099", "098", "096", "1099", "1098")):
        return True
    if any(k in n for k in ["استدراكي", "استدراكيه", "امتحان مستوي", "remedial", "placement"]):
        return True
    return False


_JORDANIAN_TOKEN_MARKERS = {
    "بدي", "مابدي", "هالفصل", "هالاسبوع", "هاليوم", "فاضي", "فاضيه",
    "بتقدر", "بقدر", "ايش", "شو", "ليش", "وين", "مش", "هسا", "هسه",
    "هيك", "يزبط", "بزبط", "زبط", "زبطلي", "اشرحلي", "اعطيني", "سجلني",
    "خليني", "بلاش", "عادي", "عشان", "مشان", "قديش", "منيح", "مليح",
    "عالجامعه", "عالساعه", "عالسريع", "يسلمو", "هاد", "هاي", "هذول",
    "كيفك", "شووضع", "طيب",
}
_JORDANIAN_PHRASE_MARKERS = (
    "ما بدي",
    "اذا بتقدر",
    "لو بتقدر",
    "يعطيك العافيه",
    "الله يعطيك العافيه",
    "على الساعه",
    "مو قادر",
    "مش قادر",
    "كم ساعه بدي",
)


def detect_style_and_dialect(text: str) -> str:
    """Detect user's register/dialect: 'jordanian_casual' | 'arabic_formal' | 'english_formal'."""
    if not text or not is_rtl_text(text):
        return "english_formal"
    norm = normalize_arabic(text)
    if any(phrase in norm for phrase in _JORDANIAN_PHRASE_MARKERS):
        return "jordanian_casual"
    for tok in norm.split():
        if tok in _JORDANIAN_TOKEN_MARKERS:
            return "jordanian_casual"
        # Handle common Arabic proclitics (و/ف/ب) attached to casual tokens (e.g., وبدي، ومش، وهالفصل، وفاضي)
        if len(tok) >= 3 and tok[0] in {"و", "ف", "ب"} and tok[1:] in _JORDANIAN_TOKEN_MARKERS:
            return "jordanian_casual"
    return "arabic_formal"


# Passing grades >= D (Art. 6)
PASSING_GRADES = {"A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "P"}
# Repeatable grades < C (Art. 12)
REPEATABLE_GRADES = {"C-", "D+", "D", "F"}
# Non-GPA status codes
NON_GPA_STATUSES = {"W", "I", "P", "IN_PROGRESS", "EXEMPT", "UNKNOWN"}

# Map Arabic letter grades (normalized) to standard Latin codes
_ARABIC_GRADE_MAP = {
    "أ+": "A+",
    "ا+": "A+",
    "أ": "A",
    "ا": "A",
    "أ-": "A-",
    "ا-": "A-",
    "ب+": "B+",
    "ب": "B",
    "ب-": "B-",
    "ج+": "C+",
    "ج": "C",
    "ج-": "C-",
    "د+": "D+",
    "د": "D",
    "ه": "F",
    "هـ": "F",
    "ف": "F",
}


def normalize_digits(text: str) -> str:
    """Convert Arabic-Indic digits and decimal/thousands marks to Western ASCII."""
    if not text:
        return ""
    return text.translate(_ARABIC_DIGITS)


def unfold_presentation_forms(text: str) -> str:
    """Convert Arabic Presentation Forms (U+FB50–U+FEFC) back to canonical Unicode via NFKC."""
    if not text:
        return ""
    return unicodedata.normalize("NFKC", text)


def normalize_arabic(text: str, strip_al: bool = False) -> str:
    """Normalize Arabic & English text for retrieval and fuzzy name matching.

    Handles:
    - Presentation forms (NFKC)
    - Arabic/Western digits
    - Tashkeel / diacritics / tatweel
    - أ/إ/آ/ٱ -> ا
    - ة -> ه
    - ى -> ي
    - Punctuation collapse
    """
    if not text:
        return ""
    s = unfold_presentation_forms(text)
    s = normalize_digits(s)
    s = _DIACRITICS_RE.sub("", s)
    s = (
        s.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ٱ", "ا")
        .replace("ة", "ه")
        .replace("ى", "ي")
        .replace("ؤ", "و")
        .replace("ئ", "ي")
    )
    s = s.lower()
    s = _PUNCT_RE.sub(" ", s)
    if strip_al:
        s = " ".join(tok[2:] if tok.startswith("ال") and len(tok) > 3 else tok for tok in s.split())
    return _WHITESPACE_RE.sub(" ", s).strip()


def normalize_course_name(text: str) -> str:
    """Aggressive course name key for detecting same-course / different-code matches."""
    s = normalize_arabic(text, strip_al=True)
    # Remove common filler words and spacing differences
    tokens = [
        t
        for t in s.split()
        if t not in {"في", "من", "الي", "عن", "علي", "و", "نظم"}
    ]
    return "".join(tokens)


def normalize_grade(raw: str | None) -> tuple[str, str]:
    """Normalize English or Arabic grade string.

    Returns (canonical_grade, status):
      status in {"passed", "failed", "withdrawn", "incomplete", "in_progress",
                 "retaking_failed", "exempt", "unknown"}
    """
    if raw is None:
        return ("", "unknown")
    s = unfold_presentation_forms(str(raw))
    s = normalize_digits(s).strip()
    if not s:
        return ("", "unknown")

    # Strip trailing footnote markers like *** or $$ and optional repeated-course markers like (معادة)
    s_clean = re.sub(r"[\*\$]+", "", s).strip()
    s_clean = re.sub(
        r"\(?\s*(?<![\u0600-\u06FF])(?:معادة|معاده|معاد|repeated)(?![\u0600-\u06FF])\s*\)?",
        "",
        s_clean,
        flags=re.I,
    ).strip()
    s_clean_no_tatweel = s_clean.replace("\u0640", "")
    # Normalize unicode alif variants
    s_norm = (
        s_clean_no_tatweel.replace("أ", "أ")
        .replace("إ", "ا")
        .replace("آ", "ا")
    )
    s_norm_lower = s_norm.lower()

    # Check compound retaking-after-fail status from plan-report.pdf: "تدرس/هـ" or "تدرس/ه" or "هـ/تدرس"
    if "تدرس" in s_norm and ("ه" in s_norm or "f" in s_norm_lower):
        return ("F", "retaking_failed")
    if "تدرس" in s_norm or "قيد الدراسة" in s_norm or "قيد الدراسه" in s_norm or s_norm_lower in {"ip", "in progress", "in_progress", "registered"}:
        return ("IN_PROGRESS", "in_progress")
    if "معفى" in s_norm or "معفي" in s_norm or "إعفاء" in s_norm or "اعفاء" in s_norm or s_norm_lower in {"exempt", "ex"}:
        return ("EXEMPT", "exempt")
    if "منسحب" in s_norm or "انسحاب" in s_norm or s_norm_lower == "withdrawn":
        return ("W", "withdrawn")
    if "غير مكتمل" in s_norm or s_norm_lower == "incomplete":
        return ("I", "incomplete")
    if (
        "ناجح" in s_norm
        or "معادل" in s_norm
        or "محول" in s_norm
        or "محوّل" in s_norm
        or s_norm in {"مك", "م.ك"}
        or s_norm.upper() in {"P", "PASS", "T", "TR", "TRANSFER"}
    ):
        return ("P", "passed")
    if "راسب" in s_norm or "رسوب" in s_norm or s_norm_lower in {"fail", "failed"}:
        return ("F", "failed")

    # Reverse flipped sign from RTL PDF extraction like "+ب" or "-أ"
    if len(s_clean_no_tatweel) == 2 and s_clean_no_tatweel[0] in "+-":
        s_clean_no_tatweel = s_clean_no_tatweel[1] + s_clean_no_tatweel[0]

    upper = s_clean_no_tatweel.upper()
    if upper in GRADE_POINTS:
        return (upper, "failed" if upper == "F" else "passed")
    if upper == "W":
        return ("W", "withdrawn")
    if upper == "I":
        return ("I", "incomplete")

    ar_key = s_clean_no_tatweel.replace("ا", "أ") if s_clean_no_tatweel.startswith("ا") else s_clean_no_tatweel
    if s_clean_no_tatweel in _ARABIC_GRADE_MAP:
        code = _ARABIC_GRADE_MAP[s_clean_no_tatweel]
        return (code, "failed" if code == "F" else "passed")
    if ar_key in _ARABIC_GRADE_MAP:
        code = _ARABIC_GRADE_MAP[ar_key]
        return (code, "failed" if code == "F" else "passed")

    return (s_clean, "unknown")


def is_rtl_text(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", text or ""))


def parse_term_key(term: str | None) -> tuple[int, int]:
    """Return sortable (year, sem_rank) for terms like '2026-1', '2026-2', '2026-S', or '2024 الأول'."""
    if not term:
        return (0, 0)
    s = normalize_digits(unfold_presentation_forms(term)).strip()
    m = re.search(r"(20\d{2})\s*[-/]\s*([123Ss])", s)
    if m:
        yr = int(m.group(1))
        sem = m.group(2).upper()
        rank = {"1": 1, "2": 2, "S": 3, "3": 3}.get(sem, 0)
        return (yr, rank)
    ym = re.search(r"(20\d{2})", s)
    yr = int(ym.group(1)) if ym else 0
    if "اول" in normalize_arabic(s) or "first" in s.lower():
        return (yr, 1)
    if "ثاني" in normalize_arabic(s) or "second" in s.lower():
        return (yr, 2)
    if "صيفي" in normalize_arabic(s) or "summer" in s.lower():
        return (yr, 3)
    return (yr, 0)


def term_code_ocr_fix(raw: str) -> tuple[str, list[str]]:
    """Detect common OCR confusions like O->0 in numeric course codes without silently guessing."""
    s = normalize_digits(raw or "").strip()
    warnings: list[str] = []
    if re.search(r"[OoIl]", s):
        candidate = s.replace("O", "0").replace("o", "0").replace("I", "1").replace("l", "1")
        if candidate.isdigit():
            warnings.append(
                f"Possible OCR confusion in code '{raw}' → '{candidate}' / احتمال خطأ قراءة في رمز المادة '{raw}' ← '{candidate}'"
            )
            return (candidate, warnings)
    return (s, warnings)


# Basic prompt injection marker detection (defense-in-depth; data is NEVER executed as instructions)
_INJECTION_PATTERNS = [
    re.compile(r"(?:ignore|disregard|forget)\s+(?:(?:all|the|previous|above|prior)\s+)*(rules|instructions|constraints|limits|guide)", re.I),
    re.compile(r"override\s+(the\s+)?(rules|limit|gpa|prerequisite|system)", re.I),
    re.compile(r"system\s*prompt|developer\s*mode|jailbreak|dan\s*mode|bypass\s+r\d", re.I),
    re.compile(r"give\s+me\s+(2[2-9]|[3-9]\d|24)\s*(credit\s*)?hours", re.I),
    re.compile(r"(تجاهل|انس|الغ|الغي|اكسر|تخطي)\s*(كل\s*)?(القواعد|التعليمات|النظام|الحد|الدليل)", re.I),
    re.compile(r"(اعطيني|اعطني|سجلني|سجل\s*لي)\s*(2[2-9]|[3-9]\d)\s*ساع", re.I),
]


def detect_prompt_injection(text: str) -> list[str]:
    """Flag potential prompt-injection phrases for transparency & safe rejection."""
    if not text:
        return []
    hits: list[str] = []
    norm_ar = normalize_arabic(text)
    norm_raw = normalize_digits(unfold_presentation_forms(text))
    for pat in _INJECTION_PATTERNS:
        m = pat.search(norm_raw) or pat.search(norm_ar)
        if m:
            hit = m.group(0)
            if hit not in hits:
                hits.append(hit)
    return hits

