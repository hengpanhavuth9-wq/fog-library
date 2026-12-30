"""Spoiler-safe Hybrid RAG Retriever (SQL Pre-filter + FTS5 BM25 + Dense Cosine + RRF)."""

from __future__ import annotations

import re
import sqlite3
import time

from .embeddings import embedding_engine
from .reranker import rerank_candidates

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "did", "do", "does", "for",
    "from", "had", "has", "have", "he", "her", "hers", "him", "his", "how", "i",
    "in", "into", "is", "it", "its", "me", "my", "of", "on", "or", "our", "she",
    "that", "the", "their", "them", "these", "they", "this", "those", "to", "was", "were", "what",
    "when", "where", "which", "who", "whom", "why", "will", "with", "you", "your",
    "tell", "about", "book", "chapter", "chapters", "happens", "happen",
}

FTS_RESERVED = {"and", "or", "not", "near"}
WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


def extract_query_tokens(query: str, drop_stopwords: bool = True) -> list[str]:
    raw_tokens = WORD_RE.findall(query.lower())
    out: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        if len(tok) < 2 and not tok.isdigit():
            continue
        if drop_stopwords and tok in STOPWORDS:
            continue
        if tok in FTS_RESERVED:
            continue
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    if not out and drop_stopwords:
        return extract_query_tokens(query, drop_stopwords=False)
    return out


def sanitize_fts_query(query: str) -> str:
    """Convert any user string into a safe FTS5 MATCH expression."""
    tokens = extract_query_tokens(query, drop_stopwords=True)
    if not tokens:
        return ""
    # Quote each token cleanly so punctuation/operators never break FTS5 syntax
    quoted = [f'"{tok}"' for tok in tokens[:14]]
    return " OR ".join(quoted)


def make_excerpt(text: str, tokens: list[str], max_len: int = 240) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) <= max_len:
        return clean
    lower = clean.lower()
    hit_pos = -1
    for tok in tokens:
        pos = lower.find(tok.lower())
        if pos != -1:
            hit_pos = pos
            break
    if hit_pos == -1 or hit_pos < max_len // 2:
        return clean[: max_len - 1].rstrip() + "…"
    start = max(0, hit_pos - 70)
    if start > 0:
        space = clean.find(" ", start)
        if space != -1 and space < hit_pos:
            start = space + 1
    end = min(len(clean), start + max_len)
    snippet = clean[start:end].strip()
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return f"{prefix}{snippet}{suffix}"


def get_user_progress_map(conn: sqlite3.Connection, user_id: str | None) -> dict[str, tuple[int, bool]]:
    """Return {book_id: (current_chapter, spoiler_shield_enabled)} with safe defaults."""
    books = conn.execute(
        """
        SELECT b.id, b.default_bookmark, COALESCE(MAX(c.chapter_number), 0) AS max_chap
        FROM books b
        LEFT JOIN chapters c ON c.book_id = b.id
        GROUP BY b.id
        """
    ).fetchall()

    progress: dict[str, tuple[int, bool]] = {}
    for b in books:
        if b["default_bookmark"] is not None:
            progress[b["id"]] = (int(b["default_bookmark"]), True)
        else:
            # Unread books start at 0 chapters read with Spoiler Shield off until user enables it
            progress[b["id"]] = (0, False)

    if user_id:
        rows = conn.execute(
            "SELECT book_id, current_chapter, spoiler_shield_enabled FROM reading_progress WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        for r in rows:
            progress[r["book_id"]] = (int(r["current_chapter"]), bool(r["spoiler_shield_enabled"]))

    return progress


def search_library(
    conn: sqlite3.Connection,
    user_id: str | None,
    query: str,
    book_id: str | None = None,
    book_ids: list[str] | None = None,
    chapter_id: str | None = None,
    mode: str = "hybrid",
    respect_spoilers: bool = True,
    top_k: int = 6,
    rerank: bool = True,
    progress_override: dict[str, tuple[int, bool]] | None = None,
) -> dict:
    t0 = time.perf_counter()
    normalized_mode = mode if mode in {"hybrid", "semantic", "lexical"} else "hybrid"
    progress_map = get_user_progress_map(conn, user_id)
    if progress_override:
        progress_map.update(progress_override)

    effective_book_ids: list[str] | None = None
    if book_id:
        effective_book_ids = [book_id]
    elif book_ids:
        deduped = list(dict.fromkeys(b for b in book_ids if b))
        if deduped:
            effective_book_ids = deduped

    def _is_chunk_open(bid: str, chap_num: int) -> bool:
        if not respect_spoilers:
            return True
        cur_chap, shield_on = progress_map.get(bid, (0, False))
        return not (shield_on and chap_num > cur_chap)

    query_tokens = extract_query_tokens(query, drop_stopwords=True)
    eligible_mask = None

    # 1. Fast Scope & Spoiler-Shield Statistics (zero 32k-row Python scan)
    if normalized_mode == "lexical":
        scope_clauses = ["1=1"]
        scope_params: list[object] = []
        if effective_book_ids:
            marks = ",".join("?" * len(effective_book_ids))
            scope_clauses.append(f"ch.book_id IN ({marks})")
            scope_params.extend(effective_book_ids)
        if chapter_id:
            scope_clauses.append("ch.chapter_id = ?")
            scope_params.append(chapter_id)
        where_sql = " AND ".join(scope_clauses)

        total_in_scope = 0
        unlocked_count = 0
        for gr in conn.execute(
            f"SELECT ch.book_id, ch.chapter_number, COUNT(*) AS cnt FROM chunks ch WHERE {where_sql} GROUP BY ch.book_id, ch.chapter_number",
            scope_params,
        ).fetchall():
            cnt = int(gr["cnt"])
            total_in_scope += cnt
            if _is_chunk_open(gr["book_id"], int(gr["chapter_number"])):
                unlocked_count += cnt
        held_back_count = total_in_scope - unlocked_count

        sample_rows = conn.execute(
            f"SELECT ch.id, ch.book_id, ch.chapter_number FROM chunks ch WHERE {where_sql} LIMIT 400",
            scope_params,
        ).fetchall()
        chunk_map_status = [
            {
                "chunk_id": sr["id"],
                "book_id": sr["book_id"],
                "chapter_number": int(sr["chapter_number"]),
                "open": _is_chunk_open(sr["book_id"], int(sr["chapter_number"])),
            }
            for sr in sample_rows
        ]
    else:
        embedding_engine.ensure_corpus_embeddings(conn)
        (
            total_in_scope,
            unlocked_count,
            held_back_count,
            eligible_mask,
            chunk_map_status,
        ) = embedding_engine.build_scope_mask(
            conn, progress_map, effective_book_ids, chapter_id, respect_spoilers
        )

    # 2. Lexical BM25 via SQLite FTS5
    bm25_scores: dict[str, float] = {}
    fts_expr = sanitize_fts_query(query)
    if fts_expr and unlocked_count > 0 and normalized_mode in {"hybrid", "lexical"}:
        fts_clauses = ["chunks_fts MATCH ?"]
        fts_params: list[object] = [fts_expr]
        if effective_book_ids:
            marks = ",".join("?" * len(effective_book_ids))
            fts_clauses.append(f"book_id IN ({marks})")
            fts_params.extend(effective_book_ids)
        if effective_book_ids and len(effective_book_ids) == 1 and respect_spoilers:
            cur_chap, shield_on = progress_map.get(effective_book_ids[0], (0, False))
            if shield_on:
                fts_clauses.append("CAST(chapter_number AS INTEGER) <= ?")
                fts_params.append(cur_chap)
        if chapter_id:
            fts_clauses.append("chapter_id = ?")
            fts_params.append(chapter_id)
        fts_limit = 300 if held_back_count > 0 else 100
        try:
            fts_rows = conn.execute(
                f"""
                SELECT chunk_id, book_id, chapter_number,
                       bm25(chunks_fts, 0.0, 0.0, 0.0, 0.0, 2.0, 1.0) AS raw_bm25
                FROM chunks_fts
                WHERE {' AND '.join(fts_clauses)}
                ORDER BY raw_bm25 ASC
                LIMIT {fts_limit}
                """,
                fts_params,
            ).fetchall()
            for r in fts_rows:
                if _is_chunk_open(r["book_id"], int(r["chapter_number"])):
                    # SQLite bm25() is negative; smaller (more negative) = stronger match
                    bm25_scores[r["chunk_id"]] = max(0.001, -float(r["raw_bm25"]))
        except sqlite3.OperationalError:
            bm25_scores = {}

    # 3. Dense Vector Cosine Similarity (O(N) np.argpartition top-K + LRU query cache)
    vec_ranked: list[tuple[str, float]] = []
    vector_scores: dict[str, float] = {}
    vec_rank_map: dict[str, int] = {}
    if unlocked_count > 0 and query.strip() and normalized_mode in {"hybrid", "semantic"} and eligible_mask is not None:
        vec_ranked, vector_scores, vec_rank_map = embedding_engine.score_top_k_masked(
            conn=conn,
            query=query,
            eligible_mask=eligible_mask,
            top_n=max(top_k * 5, 48),
            extra_chunk_ids=list(bm25_scores.keys()),
        )

    # 4. Ranking & Reciprocal Rank Fusion (RRF) — fetch SQLite details ONLY for candidate pool
    top_vec_ids = [cid for cid, _ in vec_ranked[: max(top_k * 3, 18)]]
    need_ids = list(dict.fromkeys(list(bm25_scores.keys()) + top_vec_ids))
    detail_rows: dict[str, sqlite3.Row] = {}
    for s0 in range(0, len(need_ids), 400):
        part = need_ids[s0 : s0 + 400]
        if not part:
            continue
        marks = ",".join("?" * len(part))
        for dr in conn.execute(
            f"""
            SELECT ch.id, ch.book_id, ch.chapter_id, ch.chapter_number, ch.chunk_index,
                   ch.content, ch.char_start, ch.char_end,
                   b.title AS book_title, b.author AS book_author, cp.title AS chapter_title
            FROM chunks ch JOIN books b ON b.id = ch.book_id JOIN chapters cp ON cp.id = ch.chapter_id
            WHERE ch.id IN ({marks})
            """,
            part,
        ).fetchall():
            # Defense-in-depth Spoiler Shield check
            if _is_chunk_open(dr["book_id"], int(dr["chapter_number"])):
                detail_rows[dr["id"]] = dr
    eligible_by_id = {cid: detail_rows[cid] for cid in need_ids if cid in detail_rows}

    bm25_ranked = sorted(bm25_scores.items(), key=lambda x: x[1], reverse=True)
    bm25_rank_map = {cid: rank for rank, (cid, _) in enumerate(bm25_ranked, start=1)}

    scored_items: list[tuple[float, str]] = []
    k_rrf = 60.0

    if normalized_mode == "lexical":
        for cid, sc in bm25_ranked:
            if cid not in eligible_by_id:
                continue
            scored_items.append((sc, cid))
    elif normalized_mode == "semantic":
        for cid, sc in vec_ranked[: max(top_k * 3, 18)]:
            if cid not in eligible_by_id:
                continue
            if sc >= 0.05 or len(scored_items) < min(3, len(vec_ranked)):
                scored_items.append((sc, cid))
    else:
        # Hybrid RRF
        candidate_ids = set(bm25_rank_map.keys())
        for cid, sc in vec_ranked[: max(top_k * 3, 18)]:
            if cid not in eligible_by_id:
                continue
            if sc >= 0.14 or not candidate_ids:
                candidate_ids.add(cid)

        # Cross-lingual / paraphrase fallback: if neither lexical nor high-sim triggered, take top semantic hits
        if not candidate_ids and vec_ranked:
            for cid, _ in vec_ranked[:top_k]:
                if cid in eligible_by_id:
                    candidate_ids.add(cid)

        for cid in candidate_ids:
            r_vec = vec_rank_map.get(cid)
            r_bm25 = bm25_rank_map.get(cid)
            rrf = 0.0
            if r_vec is not None:
                rrf += 0.60 / (k_rrf + r_vec)
            if r_bm25 is not None:
                rrf += 0.40 / (k_rrf + r_bm25)
            # Slight title-boost when query tokens appear directly in chapter/book title
            row = eligible_by_id[cid]
            title_l = f"{row['book_title']} {row['chapter_title']}".lower()
            if query_tokens and any(tok in title_l for tok in query_tokens):
                rrf += 0.0025
            scored_items.append((rrf, cid))

    scored_items.sort(key=lambda x: x[0], reverse=True)
    rerank_meta = {"reranker": "none", "reranked_pool": 0, "rerank_ms": 0.0}
    rerank_scores_map: dict[str, float] = {}

    if normalized_mode == "hybrid" and rerank and len(scored_items) > 1:
        pool_limit = max(top_k * 3, 18)
        pool_items = scored_items[:pool_limit]
        pool_candidates = [
            {
                "chunk_id": cid,
                "content": eligible_by_id[cid]["content"],
                "book_title": eligible_by_id[cid]["book_title"],
                "chapter_title": eligible_by_id[cid]["chapter_title"],
                "rrf_score": float(sc),
                "vector_score": float(vector_scores.get(cid, 0.0)),
                "bm25_score": float(bm25_scores.get(cid, 0.0)),
            }
            for sc, cid in pool_items
        ]
        reranked, rerank_meta = rerank_candidates(query, query_tokens, pool_candidates, top_k=top_k)
        top_items = [(item["rrf_score"], item["chunk_id"]) for item in reranked]
        rerank_scores_map = {item["chunk_id"]: float(item["rerank_score"]) for item in reranked}
    else:
        top_items = scored_items[:top_k]

    used_ids = {cid for _, cid in top_items}

    hits: list[dict] = []
    for idx, (final_score, cid) in enumerate(top_items, start=1):
        row = eligible_by_id[cid]
        content_l = row["content"].lower()
        matched_terms = [t for t in query_tokens if t in content_l or t in row["chapter_title"].lower()]
        hits.append(
            {
                "citation": f"C{idx}",
                "chunk_id": cid,
                "book_id": row["book_id"],
                "book_title": row["book_title"],
                "book_author": row["book_author"],
                "chapter_id": row["chapter_id"],
                "chapter_number": row["chapter_number"],
                "chapter_title": row["chapter_title"],
                "chunk_index": row["chunk_index"],
                "char_start": row["char_start"],
                "char_end": row["char_end"],
                "content": row["content"],
                "excerpt": make_excerpt(row["content"], query_tokens),
                "matched_terms": matched_terms,
                "bm25_score": round(bm25_scores.get(cid, 0.0), 4),
                "vector_score": round(vector_scores.get(cid, 0.0), 4),
                "rrf_score": round(final_score, 5),
                "rerank_score": round(rerank_scores_map.get(cid, 0.0), 5),
            }
        )

    # 5. Book & Chapter matches for direct library navigation
    matching_books = _find_matching_books(conn, query, query_tokens, effective_book_ids)
    matching_chapters = _find_matching_chapters(
        conn, query, query_tokens, progress_map, effective_book_ids, chapter_id, respect_spoilers
    )
    matching_catalog = _find_matching_catalog(
        conn, query_tokens, progress_map, effective_book_ids, respect_spoilers
    )

    for item in chunk_map_status:
        item["used"] = item["chunk_id"] in used_ids

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "query": query,
        "mode": normalized_mode,
        "hits": hits,
        "matching_books": matching_books,
        "matching_chapters": matching_chapters,
        "matching_catalog": matching_catalog,
        "trace": {
            "total_chunks_in_scope": total_in_scope,
            "unlocked_chunks": unlocked_count,
            "held_back_chunks": held_back_count,
            "used_chunks": len(hits),
            "retrieval_ms": elapsed_ms,
            "embedding_model": embedding_engine.model_name,
            "embedding_backend": embedding_engine.backend_kind,
            "query_tokens": query_tokens,
            "reranker": rerank_meta["reranker"],
            "reranked_pool": rerank_meta["reranked_pool"],
            "rerank_ms": rerank_meta["rerank_ms"],
            "chunk_map": chunk_map_status,
        },
    }


def _find_matching_books(
    conn: sqlite3.Connection,
    query: str,
    tokens: list[str],
    book_ids: list[str] | None,
) -> list[dict]:
    if not query.strip():
        return []
    clauses = ["1=1"]
    params: list[object] = []
    if book_ids:
        marks = ",".join("?" * len(book_ids))
        clauses.append(f"b.id IN ({marks})")
        params.extend(book_ids)
    rows = conn.execute(
        f"""
        SELECT b.id, b.title, b.author, b.genre, b.cover_accent, b.description,
               COUNT(c.id) AS chapter_count
        FROM books b
        LEFT JOIN chapters c ON c.book_id = b.id
        WHERE {' AND '.join(clauses)}
        GROUP BY b.id
        """,
        params,
    ).fetchall()
    q_low = query.strip().lower()
    matched = []
    for r in rows:
        hay = f"{r['title']} {r['author']} {r['genre']} {r['description']}".lower()
        score = (5 if q_low in hay else 0) + sum(1 for t in tokens if t in hay)
        if score > 0:
            matched.append(
                {
                    "id": r["id"],
                    "title": r["title"],
                    "author": r["author"],
                    "genre": r["genre"],
                    "cover_accent": r["cover_accent"],
                    "chapter_count": r["chapter_count"],
                    "score": score,
                }
            )
    matched.sort(key=lambda x: x["score"], reverse=True)
    return matched[:5]


def _find_matching_chapters(
    conn: sqlite3.Connection,
    query: str,
    tokens: list[str],
    progress_map: dict[str, tuple[int, bool]],
    book_ids: list[str] | None,
    chapter_id: str | None,
    respect_spoilers: bool,
) -> list[dict]:
    if not query.strip():
        return []
    clauses = ["1=1"]
    params: list[object] = []
    if book_ids:
        marks = ",".join("?" * len(book_ids))
        clauses.append(f"c.book_id IN ({marks})")
        params.extend(book_ids)
    if chapter_id:
        clauses.append("c.id = ?")
        params.append(chapter_id)
    rows = conn.execute(
        f"""
        SELECT c.id, c.book_id, c.chapter_number, c.title, c.summary, c.word_count,
               b.title AS book_title
        FROM chapters c
        JOIN books b ON b.id = c.book_id
        WHERE {' AND '.join(clauses)}
        ORDER BY b.title, c.chapter_number
        """,
        params,
    ).fetchall()
    q_low = query.strip().lower()
    matched = []
    for r in rows:
        cur_chap, shield_on = progress_map.get(r["book_id"], (999999, True))
        if respect_spoilers and shield_on and r["chapter_number"] > cur_chap:
            continue
        hay = f"{r['title']} {r['summary']} ch {r['chapter_number']} chapter {r['chapter_number']}".lower()
        score = (5 if q_low in hay else 0) + sum(1 for t in tokens if t in hay)
        if score > 0:
            matched.append(
                {
                    "id": r["id"],
                    "book_id": r["book_id"],
                    "book_title": r["book_title"],
                    "chapter_number": r["chapter_number"],
                    "title": r["title"],
                    "summary": r["summary"],
                    "word_count": r["word_count"],
                    "score": score,
                }
            )
    matched.sort(key=lambda x: x["score"], reverse=True)
    return matched[:6]


def _find_matching_catalog(
    conn: sqlite3.Connection,
    tokens: list[str],
    progress_map: dict[str, tuple[int, bool]],
    book_ids: list[str] | None,
    respect_spoilers: bool,
) -> list[dict]:
    if not tokens:
        return []
    clauses = ["1=1"]
    params: list[object] = []
    if book_ids:
        marks = ",".join("?" * len(book_ids))
        clauses.append(f"ce.book_id IN ({marks})")
        params.extend(book_ids)
    rows = conn.execute(
        f"""
        SELECT ce.*, b.title AS book_title
        FROM catalog_entries ce
        JOIN books b ON b.id = ce.book_id
        WHERE {' AND '.join(clauses)}
        """,
        params,
    ).fetchall()
    is_scoped = bool(book_ids)
    generic_catalog_tokens = {
        "main", "character", "characters", "protagonist", "protagonists",
        "person", "hero", "who", "what", "concept", "term", "role",
    }
    search_tokens = tokens if is_scoped else [t for t in tokens if t not in generic_catalog_tokens]
    if not search_tokens:
        return []
    matched = []
    for r in rows:
        cur_chap, shield_on = progress_map.get(r["book_id"], (999999, True))
        if respect_spoilers and shield_on and r["unlock_chapter"] > cur_chap:
            continue
        content_hay = f"{r['title']} {r['description']} {r['keywords']}".lower()
        # Unscoped searches must match specific character/concept/faction names, never generic entry_type
        full_hay = f"{content_hay} {r['entry_type']}".lower() if is_scoped else content_hay
        score = sum(
            (3 if t in r["title"].lower() else 1)
            for t in search_tokens
            if t in full_hay
        )
        if score > 0:
            matched.append(
                {
                    "id": r["id"],
                    "code": r["code"],
                    "book_id": r["book_id"],
                    "book_title": r["book_title"],
                    "unlock_chapter": r["unlock_chapter"],
                    "entry_type": r["entry_type"],
                    "title": r["title"],
                    "description": r["description"],
                    "score": score,
                }
            )
    matched.sort(key=lambda x: x["score"], reverse=True)
    return matched[:6]
