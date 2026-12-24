from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter
from typing import Any

from .arabic import normalize_arabic

# Lightweight bilingual query expansion (English -> normalized Arabic guide terms)
_EN_TO_AR_TERMS: dict[str, list[str]] = {
    "probation": ["انذار", "الانذار", "اكاديمي", "12", "معدل"],
    "warning": ["انذار", "الانذار", "اكاديمي"],
    "credit": ["ساعه", "ساعات", "عبء", "العبء"],
    "credits": ["ساعه", "ساعات", "عبء", "العبء"],
    "hours": ["ساعه", "ساعات", "عبء"],
    "load": ["العبء", "ساعات", "الحد"],
    "max": ["الاعلي", "18", "21", "12"],
    "maximum": ["الاعلي", "18", "21", "12"],
    "min": ["الادني", "12"],
    "minimum": ["الادني", "12"],
    "overload": ["18", "21", "المرشد", "3.0"],
    "summer": ["الصيفي", "صيفي", "9"],
    "prerequisite": ["المتطلب", "السابق", "متطلب"],
    "prerequisites": ["المتطلب", "السابق"],
    "corequisite": ["المتزامن", "متزامن"],
    "corequisites": ["المتزامن", "متزامن"],
    "offered": ["مطروحه", "المطروحه", "الجدول"],
    "conflict": ["تعارض", "تداخل", "دقيقه"],
    "overlap": ["تعارض", "تداخل", "دقيقه"],
    "clash": ["تعارض", "تداخل"],
    "seat": ["سعه", "مقاعد", "الشعبه"],
    "seats": ["سعه", "مقاعد", "الشعبه"],
    "full": ["اكتملت", "سعه", "الشعبه"],
    "section": ["شعبه", "شعبتين", "الشعبه"],
    "hard": ["صعوبه", "صعبه", "مادتين", "4"],
    "difficulty": ["صعوبه", "درجه", "4"],
    "repeat": ["اعاده", "المعاده", "تحسين"],
    "retake": ["اعاده", "المعاده", "تحسين"],
    "withdraw": ["الانسحاب", "انسحب", "w"],
    "withdrawal": ["الانسحاب", "w", "العاشر"],
    "drop": ["الانسحاب", "السحب", "الاضافه"],
    "incomplete": ["مكتمله", "غير", "i"],
    "gpa": ["المعدل", "التراكمي", "نقاط", "سلم"],
    "grade": ["تقدير", "التقديرات", "سلم", "نقاط"],
    "grades": ["تقدير", "التقديرات", "سلم", "نقاط"],
    "graduation": ["التخرج", "تخرج", "132"],
    "graduate": ["التخرج", "تخرج", "132"],
    "advisor": ["المرشد", "اتحاد", "مراجعه", "موافقه"],
    "union": ["اتحاد", "المرشد"],
    "privacy": ["خصوصيه", "سريه", "يحجب", "اسم", "حذف"],
    "private": ["خصوصيه", "سريه", "يحجب"],
    "delete": ["حذف", "الخطه"],
    "register": ["تسجيل", "تثبيت", "الذكي"],
    "registration": ["التسجيل", "فترات", "السحب"],
    "deadline": ["فتره", "ينتهي", "الاسبوع"],
    "add": ["الاضافه", "السحب"],
}

# Stopwords ignored during scoring
_STOPWORDS = {
    "من", "في", "على", "عن", "الي", "هل", "ما", "هي", "هو", "مع", "او", "و", "ان", "لا",
    "كم", "كيف", "متي", "ليش", "شو", "وين", "ايش", "بدي", "انا", "هذا", "هذه",
    "the", "is", "are", "can", "i", "a", "an", "to", "of", "in", "for", "my", "me",
    "what", "when", "where", "how", "why", "do", "does", "if", "it", "be", "with",
}


def _tokenize_for_rag(text: str) -> list[str]:
    norm = normalize_arabic(text)
    toks = [t for t in norm.split() if len(t) >= 1 and t not in _STOPWORDS]
    return toks


def _build_tfidf_vector(text: str, idf: dict[str, float]) -> dict[str, float]:
    toks = _tokenize_for_rag(text)
    # Include unigrams + short Arabic prefix-stripped tokens (handle ال)
    expanded = list(toks)
    for t in toks:
        if t.startswith("ال") and len(t) > 3:
            expanded.append(t[2:])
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
        title_norm = normalize_arabic(art["title"])
        # Also store al-stripped terms for resilient Arabic recall
        body_norm_plus = f"{art['body_norm']} {normalize_arabic(art['body'], strip_al=True)}"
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
        toks = set(_tokenize_for_rag(txt))
        expanded = set(toks)
        for t in toks:
            if t.startswith("ال") and len(t) > 3:
                expanded.add(t[2:])
        joined = " ".join(_tokenize_for_rag(txt))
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


def _expand_query(query: str) -> str:
    norm = normalize_arabic(query)
    toks = norm.split()
    extras: list[str] = []
    for t in toks:
        if t in _EN_TO_AR_TERMS:
            extras.extend(_EN_TO_AR_TERMS[t])
        if t.startswith("ال") and len(t) > 3:
            extras.append(t[2:])
    return " ".join(toks + extras)


def retrieve_guide(
    conn: sqlite3.Connection,
    dataset_id: int,
    query: str,
    top_k: int = 3,
    min_score: float = 0.14,
) -> dict[str, Any]:
    """Hybrid local RAG over registration-guide.md (FTS5 BM25 + Arabic-normalized TF-IDF cosine).

    - Verifies every returned quote is an exact verbatim substring of the guide.
    - Returns covered=False if sources do not answer the question (never guesses!).
    """
    articles = load_articles_map(conn, dataset_id)
    if not articles:
        return {"covered": False, "query": query, "results": [], "fallback_ar": "لا يوجد دليل تسجيل محمّل حالياً.", "fallback_en": "No registration guide is currently loaded."}

    expanded_q = _expand_query(query)
    q_tokens = [t for t in expanded_q.split() if len(t) >= 2 and t not in _STOPWORDS]
    # Also detect explicit article number lookup ("المادة 12" / "Article 12" / "art 6")
    art_match = re.search(r"(?:الماده|ماده|article|art\.?)\s*(\d{1,2})", normalize_arabic(query))
    explicit_art = int(art_match.group(1)) if art_match else None

    # 1) SQLite FTS5 BM25 scores
    fts_scores: dict[int, float] = {}
    if q_tokens:
        safe_terms = []
        for t in dict.fromkeys(q_tokens[:12]):
            clean_t = re.sub(r"[^\w\u0600-\u06FF]", "", t)
            if clean_t:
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
    # Quick local query vector (uniform IDF for query terms)
    q_vec = _build_tfidf_vector(expanded_q, {})
    vec_scores: dict[int, float] = {}
    for vr in vec_rows:
        art_num = int(vr["article_number"])
        d_vec = json.loads(vr["vector_json"])
        vec_scores[art_num] = _cosine(q_vec, d_vec)

    # 3) Combine hybrid score (0.55 FTS5 BM25 + 0.45 TF-IDF cosine + explicit article boost)
    all_art_nums = sorted(articles.keys())
    scored: list[tuple[float, int]] = []
    for num in all_art_nums:
        s_fts = fts_scores.get(num, 0.0)
        s_vec = vec_scores.get(num, 0.0)
        score = 0.55 * s_fts + 0.45 * s_vec
        if explicit_art == num:
            score += 1.0
        # Guard against generic 1-word overlap on totally off-topic queries (e.g. bus stop!)
        if s_fts == 0.0 and s_vec < 0.16 and explicit_art != num:
            score = 0.0
        scored.append((score, num))

    scored.sort(key=lambda x: (-x[0], x[1]))
    top = [(sc, num) for sc, num in scored if sc >= min_score][:top_k]

    if not top:
        return {
            "covered": False,
            "query": query,
            "results": [],
            "answer_ar": "لم أجد نصاً في دليل التسجيل يجيب عن هذا السؤال. وفق المادة 19، يُرجى مراجعة دائرة القبول والتسجيل.",
            "answer_en": "The registration guide does not contain an answer to this question. Per Article 19, please contact the Admissions and Registration Department.",
            "referral_citation": {
                "article": 19,
                "page": articles[19]["page_number"] if 19 in articles else 8,
                "title": articles[19]["title"] if 19 in articles else "المادة 19",
                "quote": (
                    "إذا لم يجد المساعد الذكي نصاً في هذا الدليل يجيب عن السؤال فعليه أن يوضح ذلك وأن يحيل الطالب إلى دائرة القبول والتسجيل."
                    if 19 in articles and "إذا لم يجد" in articles[19]["body"]
                    else ""
                ),
            },
        }

    results: list[dict[str, Any]] = []
    for sc, num in top:
        art = articles[num]
        # Pick the most relevant verbatim sentence/line from the article body
        lines = [ln.strip() for ln in art["body"].splitlines() if ln.strip()]
        best_line = lines[0] if lines else art["body"]
        best_overlap = -1
        qt_set = set(q_tokens)
        for ln in lines:
            ln_toks = set(_tokenize_for_rag(ln))
            ov = len(qt_set & ln_toks)
            if ov > best_overlap:
                best_overlap = ov
                best_line = ln
        results.append(
            {
                "article": num,
                "page": art["page_number"],
                "chapter": art["chapter"],
                "title": art["title"],
                "quote": best_line,
                "full_body": art["body"],
                "score": round(sc, 3),
                "verified_verbatim": best_line in art["body"],
            }
        )

    best = results[0]
    return {
        "covered": True,
        "query": query,
        "results": results,
        "answer_ar": f"استناداً إلى {best['title']} (صفحة {best['page']}): «{best['quote']}»",
        "answer_en": f"Based on {best['title']} (page {best['page']}): \"{best['quote']}\"",
    }
