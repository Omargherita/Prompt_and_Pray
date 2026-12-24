from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter
from typing import Any

from .arabic import detect_style_and_dialect, normalize_arabic

# Bilingual query expansion (English -> normalized Arabic guide terms)
_EN_TO_AR_TERMS: dict[str, list[str]] = {
    "probation": ["انذار", "الانذار", "اكاديمي", "12", "معدل"],
    "probationary": ["انذار", "الانذار", "اكاديمي", "12"],
    "warning": ["انذار", "الانذار", "اكاديمي"],
    "dismissal": ["فصل", "انذار", "اكاديمي"],
    "suspended": ["فصل", "انذار", "اكاديمي"],
    "credit": ["ساعه", "ساعات", "عبء", "العبء"],
    "credits": ["ساعه", "ساعات", "عبء", "العبء"],
    "hours": ["ساعه", "ساعات", "عبء"],
    "load": ["العبء", "ساعات", "الحد"],
    "limit": ["الحد", "الاعلي", "ساعات", "العبء"],
    "cap": ["الحد", "الاعلي", "ساعات", "العبء"],
    "max": ["الاعلي", "18", "21", "12"],
    "maximum": ["الاعلي", "18", "21", "12"],
    "min": ["الادني", "12"],
    "minimum": ["الادني", "12"],
    "overload": ["18", "21", "المرشد", "3.0"],
    "summer": ["الصيفي", "صيفي", "9"],
    "prerequisite": ["المتطلب", "السابق", "متطلب"],
    "prerequisites": ["المتطلب", "السابق", "متطلب"],
    "corequisite": ["المتزامن", "متزامن"],
    "corequisites": ["المتزامن", "متزامن"],
    "lab": ["مختبر", "متزامن", "المتزامن"],
    "laboratory": ["مختبر", "متزامن", "المتزامن"],
    "offered": ["مطروحه", "المطروحه", "الجدول"],
    "timetable": ["الجدول", "المطروحه", "مواعيد"],
    "schedule": ["الجدول", "تعارض", "مواعيد"],
    "conflict": ["تعارض", "تداخل", "دقيقه"],
    "overlap": ["تعارض", "تداخل", "دقيقه"],
    "clash": ["تعارض", "تداخل"],
    "seat": ["سعه", "مقاعد", "الشعبه"],
    "seats": ["سعه", "مقاعد", "الشعبه"],
    "capacity": ["سعه", "مقاعد", "الشعبه"],
    "full": ["اكتملت", "سعه", "الشعبه"],
    "closed": ["اكتملت", "سعه", "الشعبه"],
    "section": ["شعبه", "شعبتين", "الشعبه"],
    "sections": ["شعبه", "شعبتين", "الشعبه"],
    "hard": ["صعوبه", "صعبه", "مادتين", "4"],
    "difficult": ["صعوبه", "صعبه", "مادتين", "4"],
    "difficulty": ["صعوبه", "درجه", "4"],
    "repeat": ["اعاده", "المعاده", "تحسين"],
    "retake": ["اعاده", "المعاده", "تحسين"],
    "improve": ["تحسين", "اعاده", "المعاده"],
    "passed": ["ناجح", "نجاح", "اعاده", "المعاده"],
    "pass": ["ناجح", "نجاح", "d"],
    "passing": ["ناجح", "نجاح", "d"],
    "fail": ["رسوب", "راسب", "اعاده", "f"],
    "failed": ["رسوب", "راسب", "اعاده", "f"],
    "failing": ["رسوب", "راسب", "f"],
    "withdraw": ["الانسحاب", "انسحاب", "انسحب", "w"],
    "withdrawal": ["الانسحاب", "انسحاب", "w", "العاشر"],
    "drop": ["الانسحاب", "السحب", "الاضافه"],
    "incomplete": ["مكتمله", "غير", "i"],
    "gpa": ["المعدل", "التراكمي", "نقاط", "سلم"],
    "grade": ["تقدير", "التقديرات", "سلم", "نقاط"],
    "grades": ["تقدير", "التقديرات", "سلم", "نقاط"],
    "scale": ["سلم", "نقاط", "التقديرات"],
    "points": ["نقاط", "سلم", "التقديرات"],
    "exempt": ["معفي", "اعفاء", "المعفاة"],
    "exemption": ["معفي", "اعفاء"],
    "remedial": ["استدراكي", "استدراكيه", "مستوي"],
    "graduation": ["التخرج", "تخرج", "132"],
    "graduate": ["التخرج", "تخرج", "132"],
    "project": ["مشروع", "التخرج"],
    "training": ["تدريب", "ميداني"],
    "advisor": ["المرشد", "اتحاد", "مراجعه", "موافقه"],
    "union": ["اتحاد", "المرشد"],
    "approval": ["موافقه", "المرشد"],
    "privacy": ["خصوصيه", "سريه", "يحجب", "اسم", "حذف"],
    "private": ["خصوصيه", "سريه", "يحجب"],
    "anonymous": ["يحجب", "اسم", "خصوصيه", "سريه"],
    "consent": ["موافقه", "خصوصيه", "سريه"],
    "delete": ["حذف", "الخطه"],
    "erase": ["حذف", "الخطه"],
    "register": ["تسجيل", "تثبيت", "الذكي"],
    "registration": ["التسجيل", "فترات", "السحب"],
    "advisory": ["استشاري", "تثبيت", "الذكي"],
    "automatic": ["تلقائي", "تثبيت", "استشاري"],
    "deadline": ["فتره", "ينتهي", "الاسبوع"],
    "add": ["الاضافه", "السحب"],
    "elective": ["اختياري", "اختياريه", "متطلبات"],
}

# Stopwords ignored during scoring (all in normalized form!)
_STOPWORDS = {
    "من", "في", "علي", "عن", "الي", "هل", "ما", "هي", "هو", "مع", "او", "و", "ان", "لا",
    "كم", "كيف", "متي", "ليش", "شو", "وين", "ايش", "بدي", "انا", "هذا", "هذه", "ذلك",
    "التي", "الذي", "لماذا", "ماذا", "اذا", "لو", "حول", "انه", "انها", "فيها", "فيه", "عليه",
    "لها", "له", "لهم", "بها", "به", "عنها", "عنه", "منها", "منه", "اي", "كل",
    "بقدر", "بتقدر", "ممكن", "عندي", "ابي", "اريد", "ارغب", "يوجد", "هنا", "اين", "فيك",
    "the", "is", "are", "can", "i", "a", "an", "to", "of", "in", "for", "my", "me", "you",
    "what", "when", "where", "how", "why", "do", "does", "if", "it", "be", "with", "about",
    "this", "that", "from", "on", "at", "by", "or", "and", "not", "have", "has", "will",
    "would", "should", "could", "there", "their", "which", "who", "tell", "please", "know",
    "get", "take", "course", "courses",
}

# Ultra-generic domain terms that must NOT alone trigger a covered RAG hit on off-topic queries
# (e.g., "أين مطعم الجامعة؟", "هل مادة 1910011100 لها كافتيريا؟", "Where is the university cafeteria?")
_GENERIC_DOMAIN_TERMS = {
    "طالب", "الطالب", "طلبه", "الطلبه", "للطالب", "طلاب", "الطلاب",
    "جامعه", "الجامعه", "جامعي", "جامعيه", "الجامعيه",
    "فصل", "الفصل", "هالفصل", "سؤال", "السؤال", "نظام", "النظام",
    "دليل", "الدليل", "مساعد", "المساعد",
    "ماده", "الماده", "مواد", "المواد",
    "student", "students", "university", "northfield", "campus",
    "semester", "term", "question", "system", "guide", "article",
}


def _arabic_stems(tok: str) -> list[str]:
    """Return normalized token plus common Arabic prefix-stripped stems (ال/وال/بال/كال/فال/لل/و/ب/ف/ل)."""
    out = [tok]
    if not tok or not re.search(r"[\u0600-\u06FF]", tok):
        return out
    if len(tok) > 4 and tok[:3] in {"وال", "بال", "كال", "فال"}:
        stem = tok[3:]
        out.append(stem)
        out.append("ال" + stem)
    elif len(tok) > 4 and tok.startswith("لل"):
        stem = tok[2:]
        out.append(stem)
        out.append("ال" + stem)
    elif len(tok) > 3 and tok.startswith("ال"):
        out.append(tok[2:])
    elif len(tok) > 4 and tok[0] in {"و", "ب", "ف", "ل", "ك"}:
        out.append(tok[1:])
    return list(dict.fromkeys(out))


def _tokenize_for_rag(text: str) -> list[str]:
    norm = normalize_arabic(text)
    return [t for t in norm.split() if len(t) >= 1 and t not in _STOPWORDS]


def _expanded_stems(text: str) -> list[str]:
    toks = _tokenize_for_rag(text)
    out: list[str] = []
    for t in toks:
        out.extend(_arabic_stems(t))
    return out


def _build_tfidf_vector(text: str, idf: dict[str, float]) -> dict[str, float]:
    toks = _tokenize_for_rag(text)
    expanded: list[str] = []
    for t in toks:
        expanded.extend(_arabic_stems(t))
    # Include character 3-grams for fuzzy Arabic morphological matching
    joined = " ".join(toks)
    ngrams = [joined[i : i + 3] for i in range(max(0, len(joined) - 2)) if " " not in joined[i : i + 3]]
    counts = Counter(expanded + ngrams)
    vec: dict[str, float] = {}
    for term, tf in counts.items():
        w = (1.0 + math.log(tf)) * idf.get(term, 1.0)
        if w > 0:
            vec[term] = w
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return {k: round(v / norm, 5) for k, v in vec.items()}


def _cosine(v1: dict[str, float], v2: dict[str, float]) -> float:
    if len(v1) > len(v2):
        v1, v2 = v2, v1
    return sum(val * v2.get(k, 0.0) for k, val in v1.items())


def index_guide_articles(conn: sqlite3.Connection, dataset_id: int, articles: list[dict[str, Any]]) -> None:
    """Persist guide articles + SQLite FTS5 BM25 index + local TF-IDF cosine vectors."""
    conn.execute("DELETE FROM guide_articles WHERE dataset_id = ?", (dataset_id,))
    conn.execute("DELETE FROM guide_fts WHERE dataset_id = ?", (str(dataset_id),))
    conn.execute("DELETE FROM guide_vectors WHERE dataset_id = ?", (dataset_id,))

    for art in articles:
        conn.execute(
            """
            INSERT INTO guide_articles (dataset_id, article_number, page_number, chapter, title, body, body_norm)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                dataset_id,
                art["article_number"],
                art["page_number"],
                art.get("chapter", ""),
                art["title"],
                art["body"],
                art["body_norm"],
            ),
        )
        title_norm = " ".join(_expanded_stems(art["title"])) or normalize_arabic(art["title"])
        # Store both normalized text and proclitic/al-stripped stems for resilient Arabic recall
        body_stems = " ".join(dict.fromkeys(_expanded_stems(art["body"])))
        body_norm_plus = f"{art['body_norm']} {body_stems}".strip()
        conn.execute(
            """
            INSERT INTO guide_fts (dataset_id, article_number, page_number, title_norm, body_norm)
            VALUES (?, ?, ?, ?, ?)
            """,
            (str(dataset_id), art["article_number"], art["page_number"], title_norm, body_norm_plus),
        )

    # Compute corpus IDF and store sparse vectors locally in SQLite
    df: Counter[str] = Counter()
    doc_texts = [f"{a['title']} {a['title']} {a['body']}" for a in articles]
    n_docs = max(1, len(doc_texts))
    for txt in doc_texts:
        toks = _tokenize_for_rag(txt)
        expanded = set()
        for t in toks:
            expanded.update(_arabic_stems(t))
        joined = " ".join(toks)
        for i in range(max(0, len(joined) - 2)):
            ng = joined[i : i + 3]
            if " " not in ng:
                expanded.add(ng)
        for term in expanded:
            df[term] += 1
    idf = {term: math.log((n_docs + 1) / (cnt + 1)) + 1.0 for term, cnt in df.items()}

    for art, txt in zip(articles, doc_texts):
        vec = _build_tfidf_vector(txt, idf)
        conn.execute(
            """
            INSERT INTO guide_vectors (dataset_id, article_number, page_number, vector_json)
            VALUES (?, ?, ?, ?)
            """,
            (dataset_id, art["article_number"], art["page_number"], json.dumps(vec, ensure_ascii=False)),
        )


def load_articles_map(conn: sqlite3.Connection, dataset_id: int) -> dict[int, dict[str, Any]]:
    rows = conn.execute(
        "SELECT article_number, page_number, chapter, title, body, body_norm FROM guide_articles WHERE dataset_id = ? ORDER BY article_number",
        (dataset_id,),
    ).fetchall()
    return {int(r["article_number"]): dict(r) for r in rows}


def _expand_query(query: str) -> tuple[str, list[str], int]:
    """Return (expanded_query_str, specific_search_tokens, specific_concept_count)."""
    norm = normalize_arabic(query)
    raw_toks = [t for t in norm.split() if len(t) >= 1 and t not in _STOPWORDS]
    expanded_all: list[str] = []
    specific_terms: list[str] = []
    specific_concepts = 0

    for t in raw_toks:
        stems = _arabic_stems(t)
        expanded_all.extend(stems)
        is_generic = any(st in _GENERIC_DOMAIN_TERMS for st in stems)
        en_mapped = _EN_TO_AR_TERMS.get(t)
        if en_mapped:
            expanded_all.extend(en_mapped)
            specific_terms.extend(en_mapped)
            specific_concepts += 1
            for m in en_mapped:
                specific_terms.extend(_arabic_stems(m))
        elif not is_generic:
            specific_concepts += 1
            for st in stems:
                if len(st) >= 2 or st in {"w", "i", "f", "d", "4", "9"}:
                    specific_terms.append(st)

    return (
        " ".join(expanded_all),
        list(dict.fromkeys(specific_terms)),
        specific_concepts,
    )


def _extract_verbatim_line(body: str, query_tokens: set[str], preferred_substrings: tuple[str, ...] = ()) -> str:
    """Pick the most relevant exact verbatim line from article body, guaranteed `line in body`."""
    if not body:
        return ""
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    if not lines:
        return body

    if preferred_substrings:
        for ln in lines:
            if any(sub in ln for sub in preferred_substrings):
                if ln in body:
                    return ln

    best_line = lines[0]
    best_overlap = -1
    for ln in lines:
        ln_stems = set(_expanded_stems(ln))
        ov = len(query_tokens & ln_stems)
        if ov > best_overlap:
            best_overlap = ov
            best_line = ln

    if best_line and best_line in body:
        return best_line
    return body


def _build_art19_referral(articles: dict[int, dict[str, Any]]) -> dict[str, Any]:
    """Construct a guaranteed verbatim Article 19 referral citation with exact page number."""
    art19 = articles.get(19)
    if art19:
        quote = _extract_verbatim_line(
            art19["body"],
            set(),
            preferred_substrings=("إذا لم يجد", "دائرة القبول والتسجيل"),
        )
        return {
            "article": 19,
            "page": int(art19["page_number"]),
            "title": art19["title"],
            "quote": quote,
            "verified_verbatim": bool(quote and quote in art19["body"]),
        }
    return {
        "article": 19,
        "page": None,
        "title": "المادة 19",
        "quote": "",
        "verified_verbatim": False,
    }


def retrieve_guide(
    conn: sqlite3.Connection,
    dataset_id: int,
    query: str,
    top_k: int = 3,
    min_score: float = 0.14,
) -> dict[str, Any]:
    """Hybrid local RAG over registration-guide.md (FTS5 BM25 + Arabic-normalized TF-IDF cosine).

    - Handles Arabic spelling & proclitic variants (أ/إ/آ/ا, ة/ه, ى/ي, ال/لل/بال/وال) and English queries.
    - Verifies every returned quote (including Art. 19 referral) is an exact verbatim substring of the guide.
    - Returns covered=False with Art. 19 referral if sources do not answer the question (never guesses!).
    """
    style = detect_style_and_dialect(query)
    articles = load_articles_map(conn, dataset_id)
    if not articles:
        return {
            "covered": False,
            "query": query,
            "detected_style": style,
            "results": [],
            "answer_ar": "لا يوجد دليل تسجيل محمّل حالياً. يرجى التواصل مع مشرف التسجيل لرفع دليل التسجيل.",
            "answer_en": "No registration guide is currently loaded. Please contact the Registration Admin to upload the registration guide.",
            "fallback_ar": "لا يوجد دليل تسجيل محمّل حالياً. يرجى التواصل مع مشرف التسجيل لرفع دليل التسجيل.",
            "fallback_en": "No registration guide is currently loaded. Please contact the Registration Admin to upload the registration guide.",
        }

    if not (query or "").strip():
        ref = _build_art19_referral(articles)
        return {
            "covered": False,
            "query": query,
            "detected_style": style,
            "results": [],
            "answer_ar": "يرجى كتابة سؤالك حول تعليمات التسجيل للبحث في الدليل.",
            "answer_en": "Please enter a question about registration policies to search the guide.",
            "referral_citation": ref,
        }

    expanded_q, specific_tokens, specific_concepts = _expand_query(query)
    q_tokens = [t for t in expanded_q.split() if len(t) >= 2 and t not in _STOPWORDS]
    specific_set = set(specific_tokens)

    # Detect explicit article number lookup ("المادة 12" / "ماده ١٢" / "Article 12" / "art. 6" / "المادة رقم 5")
    # Word boundary \b prevents course codes like "مادة 1910011100" from matching Article 19!
    art_match = re.search(
        r"(?:الماده|ماده|article|art\.?)\s*(?:رقم\s*|no\.?\s*|#\s*)?(\d{1,2})\b",
        normalize_arabic(query),
    )
    explicit_art = int(art_match.group(1)) if art_match else None
    if explicit_art is not None and explicit_art not in articles:
        explicit_art = None

    # 1) SQLite FTS5 BM25 scores (query only specific terms so generic words like "الجامعة" don't false-hit!)
    fts_scores: dict[int, float] = {}
    fts_terms_source = specific_tokens if specific_tokens else []
    if fts_terms_source:
        safe_terms = []
        for t in dict.fromkeys(fts_terms_source[:16]):
            clean_t = re.sub(r"[^\w\u0600-\u06FF]", "", t)
            if len(clean_t) >= 2:
                safe_terms.append(f'"{clean_t}"*')
        if safe_terms:
            fts_q = " OR ".join(safe_terms)
            try:
                rows = conn.execute(
                    """
                    SELECT article_number, bm25(guide_fts) AS rank_score
                    FROM guide_fts
                    WHERE dataset_id = ? AND guide_fts MATCH ?
                    ORDER BY rank_score
                    LIMIT 10
                    """,
                    (str(dataset_id), fts_q),
                ).fetchall()
                if rows:
                    # bm25() in SQLite returns negative values (more negative = better)
                    mags = [abs(float(r["rank_score"])) for r in rows]
                    max_mag = max(mags) or 1.0
                    for r, mag in zip(rows, mags):
                        fts_scores[int(r["article_number"])] = mag / max_mag
            except sqlite3.OperationalError:
                pass

    # 2) Vector cosine similarity from stored SQLite vectors
    vec_rows = conn.execute(
        "SELECT article_number, vector_json FROM guide_vectors WHERE dataset_id = ?",
        (dataset_id,),
    ).fetchall()
    q_vec = _build_tfidf_vector(expanded_q, {})
    vec_scores: dict[int, float] = {}
    for vr in vec_rows:
        art_num = int(vr["article_number"])
        d_vec = json.loads(vr["vector_json"])
        vec_scores[art_num] = _cosine(q_vec, d_vec)

    # 3) Combine hybrid score with specificity guard against out-of-scope false positives
    all_art_nums = sorted(articles.keys())
    scored: list[tuple[float, int]] = []
    denom = max(1, min(3, specific_concepts))
    for num in all_art_nums:
        art = articles[num]
        art_stems = set(_expanded_stems(f"{art['title']} {art['body']}"))
        specific_overlap = len(specific_set & art_stems)

        s_fts = fts_scores.get(num, 0.0)
        s_vec = vec_scores.get(num, 0.0)

        if explicit_art == num:
            score = 1.0 + 0.55 * s_fts + 0.45 * s_vec
        else:
            # Out-of-scope guard: require at least one specific-term overlap or strong vector similarity
            if specific_overlap == 0 and s_vec < 0.22:
                score = 0.0
            elif s_fts == 0.0 and s_vec < 0.16:
                score = 0.0
            else:
                coverage_factor = 0.45 + 0.55 * min(1.0, specific_overlap / denom)
                score = 0.55 * s_fts * coverage_factor + 0.45 * s_vec

        scored.append((score, num))

    scored.sort(key=lambda x: (-x[0], x[1]))
    top = [(sc, num) for sc, num in scored if sc >= min_score][:top_k]

    if not top:
        ref = _build_art19_referral(articles)
        if style == "jordanian_casual":
            ans_ar = (
                "للأسف ما لقيت نص بدليل التسجيل بجاوب على سؤالك هاد. "
                "حسب المادة 19، الأفضل تراجع دائرة القبول والتسجيل عشان يعطوك الجواب الأكيد."
            )
        else:
            ans_ar = (
                "لم أجد نصاً في دليل التسجيل يجيب عن هذا السؤال. "
                "وفق المادة 19، يُرجى مراجعة دائرة القبول والتسجيل."
            )
        ans_en = (
            "The registration guide does not contain an answer to this question. "
            "Per Article 19, please contact the Admissions and Registration Department."
        )
        return {
            "covered": False,
            "query": query,
            "detected_style": style,
            "results": [],
            "answer_ar": ans_ar,
            "answer_en": ans_en,
            "referral_citation": ref,
        }

    overlap_tokens = set(q_tokens) | specific_set
    results: list[dict[str, Any]] = []
    for sc, num in top:
        art = articles[num]
        best_line = _extract_verbatim_line(art["body"], overlap_tokens)
        results.append(
            {
                "article": int(num),
                "page": int(art["page_number"]),
                "chapter": art["chapter"],
                "title": art["title"],
                "quote": best_line,
                "full_body": art["body"],
                "score": round(sc, 3),
                "verified_verbatim": bool(best_line and best_line in art["body"]),
            }
        )

    best = results[0]
    if style == "jordanian_casual":
        answer_ar = f"حسب {best['title']} (صفحة {best['page']}): «{best['quote']}»"
    else:
        answer_ar = f"استناداً إلى {best['title']} (صفحة {best['page']}): «{best['quote']}»"
    answer_en = f"Based on {best['title']} (page {best['page']}): \"{best['quote']}\""

    return {
        "covered": True,
        "query": query,
        "detected_style": style,
        "results": results,
        "answer_ar": answer_ar,
        "answer_en": answer_en,
    }

