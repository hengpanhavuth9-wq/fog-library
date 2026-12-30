"""Stage-2 pairwise hybrid reranker for The Fog Library."""

from __future__ import annotations

import math
import re
import time

_SPACE_RE = re.compile(r"\s+")


def _norm_text(text: str) -> str:
    return _SPACE_RE.sub(" ", (text or "").lower()).strip()


def _phrase_proximity_score(norm_query: str, query_tokens: list[str], norm_content: str) -> float:
    if not query_tokens or not norm_content:
        return 0.0
    if len(query_tokens) >= 2 and norm_query and norm_query in norm_content:
        return 1.0

    # Longest contiguous n-gram ratio (bigram/trigram overlap)
    ngram_score = 0.0
    n_tok = len(query_tokens)
    if n_tok >= 2:
        matched_ngrams = 0
        total_ngrams = n_tok - 1
        for i in range(total_ngrams):
            bigram = f"{query_tokens[i]} {query_tokens[i + 1]}"
            if bigram in norm_content:
                matched_ngrams += 1
        ngram_score = matched_ngrams / total_ngrams

    # Tight-span proximity bonus across matched tokens inside a 160-char window
    positions: list[int] = []
    for tok in query_tokens:
        pos = norm_content.find(tok)
        if pos != -1:
            positions.append(pos)
    prox_score = 0.0
    if len(positions) >= 2:
        positions.sort()
        span = positions[-1] - positions[0]
        if span <= 160:
            prox_score = 1.0 - (span / 200.0)
        elif span <= 400:
            prox_score = 0.25 * (1.0 - ((span - 160) / 240.0))
    elif len(positions) == 1:
        prox_score = 0.2

    return min(1.0, max(ngram_score, 0.5 * ngram_score + 0.5 * prox_score))


def rerank_candidates(
    query: str,
    query_tokens: list[str],
    candidates: list[dict],
    top_k: int,
) -> tuple[list[dict], dict]:
    """Rerank Stage-1 RRF candidates using pairwise query-passage interaction signals.

    Each candidate dict must provide: content, book_title, chapter_title,
    rrf_score, vector_score, bm25_score.
    Returns (top_k_reranked_candidates, trace_meta).
    """
    t0 = time.perf_counter()
    if not candidates:
        return [], {"reranker": "pairwise-hybrid-v1", "reranked_pool": 0, "rerank_ms": 0.0}

    norm_query = _norm_text(query)
    max_rrf = max((float(c.get("rrf_score", 0.0)) for c in candidates), default=0.0) or 1.0
    max_log_bm25 = max((math.log1p(max(0.0, float(c.get("bm25_score", 0.0)))) for c in candidates), default=0.0) or 1.0
    uniq_tokens = list(dict.fromkeys(t.lower() for t in query_tokens if t))
    denom_tokens = max(1, len(uniq_tokens))

    scored: list[tuple[float, float, dict]] = []
    for cand in candidates:
        rrf_val = float(cand.get("rrf_score", 0.0))
        vec_val = float(cand.get("vector_score", 0.0))
        bm25_val = float(cand.get("bm25_score", 0.0))

        norm_rrf = max(0.0, min(1.0, rrf_val / max_rrf))
        norm_vec = max(0.0, min(1.0, vec_val))
        norm_bm25 = max(0.0, min(1.0, math.log1p(max(0.0, bm25_val)) / max_log_bm25))

        norm_content = _norm_text(cand.get("content", ""))
        norm_title = _norm_text(f"{cand.get('book_title', '')} {cand.get('chapter_title', '')}")

        if uniq_tokens:
            covered = sum(1 for tok in uniq_tokens if tok in norm_content)
            term_coverage = covered / denom_tokens
            title_hits = sum(1 for tok in uniq_tokens if tok in norm_title)
            title_align = title_hits / denom_tokens
        else:
            term_coverage = 0.0
            title_align = 0.0

        phrase_prox = _phrase_proximity_score(norm_query, uniq_tokens, norm_content)

        rerank_score = (
            0.38 * norm_rrf
            + 0.22 * norm_vec
            + 0.14 * norm_bm25
            + 0.12 * term_coverage
            + 0.10 * phrase_prox
            + 0.04 * title_align
        )
        out = dict(cand)
        out["rerank_score"] = round(rerank_score, 5)
        scored.append((rerank_score, rrf_val, out))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    top = [item[2] for item in scored[:top_k]]
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return top, {
        "reranker": "pairwise-hybrid-v1",
        "reranked_pool": len(candidates),
        "rerank_ms": elapsed_ms,
    }
