"""Reproducible RAG evaluation benchmark (Lexical vs Dense vs Hybrid RRF vs Hybrid+Rerank)."""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass

from .embeddings import embedding_engine
from .retriever import search_library


@dataclass(frozen=True)
class BenchmarkCase:
    name: str
    query: str
    expected_book_id: str
    expected_chapter_number: int | None = None
    scope_book_id: str | None = None
    kind: str = "factual"  # factual | paraphrase | khmer | spoiler_shield
    max_allowed_chapter: int | None = None
    forbidden_terms: tuple[str, ...] = ()


BENCHMARK_CASES: tuple[BenchmarkCase, ...] = (
    BenchmarkCase(
        name="Art of War — Winning without fighting",
        query="supreme excellence breaking resistance without fighting",
        expected_book_id="book_art_of_war",
        expected_chapter_number=3,
        kind="factual",
    ),
    BenchmarkCase(
        name="RAG Systems — RRF fusion",
        query="Reciprocal Rank Fusion BM25 dense vector",
        expected_book_id="book_rag_systems",
        kind="factual",
    ),
    BenchmarkCase(
        name="Frankenstein — De Lacey cottage",
        query="De Lacey family cottage blind father Creature",
        expected_book_id="book_frankenstein",
        kind="factual",
    ),
    BenchmarkCase(
        name="Transformers — Self-attention paraphrase",
        query="how neural networks weigh relationships between words simultaneously",
        expected_book_id="book_transformers",
        kind="paraphrase",
    ),
    BenchmarkCase(
        name="Quant Finance — Risk & expectancy",
        query="expected value Sharpe ratio volatility risk management",
        expected_book_id="book_quant_finance",
        kind="factual",
    ),
    BenchmarkCase(
        name="Sherlock Holmes — Deduction",
        query="Sherlock Holmes Baker Street deduction clue",
        expected_book_id="book_sherlock",
        kind="factual",
    ),
    BenchmarkCase(
        name="LotM — Opening mystery (unlocked)",
        query="Zhou Mingrui Klein Moretti Tingen crimson moon",
        expected_book_id="book_lotm_v1",
        expected_chapter_number=1,
        scope_book_id="book_lotm_v1",
        kind="factual",
    ),
    BenchmarkCase(
        name="Jungle Book — Wolf pack paraphrase",
        query="human child adopted and raised by wild wolves in India",
        expected_book_id="book_pg236",
        kind="paraphrase",
    ),
    BenchmarkCase(
        name="Cambodia / Indo-China — Cross-lingual Khmer",
        query="ប្រាសាទអង្គរវត្ត និងប្រវត្តិសាស្ត្រកម្ពុជា",
        expected_book_id="book_pg46560",
        kind="khmer",
    ),
    BenchmarkCase(
        name="Spoiler Shield — LotM Ch. 7 blocked at Ch. 2",
        query="Ince Zangwill Megose sacrifice",
        expected_book_id="book_lotm_v1",
        scope_book_id="book_lotm_v1",
        kind="spoiler_shield",
        max_allowed_chapter=2,
        forbidden_terms=("ince zangwill", "megose"),
    ),
)


def _hit_matches(hit: dict, case: BenchmarkCase) -> bool:
    if hit.get("book_id") != case.expected_book_id:
        return False
    if case.expected_chapter_number is not None and hit.get("chapter_number") != case.expected_chapter_number:
        return False
    return True


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return round(ordered[idx], 2)


def run_rag_benchmark(conn: sqlite3.Connection, top_k: int = 5) -> dict:
    """Run all applicable benchmark cases across 4 retrieval configurations."""
    present_books = {
        r[0] for r in conn.execute("SELECT id FROM books").fetchall()
    }
    cases = [c for c in BENCHMARK_CASES if c.expected_book_id in present_books]
    # Note: user_id=None uses safe default bookmarks (e.g. LotM locked at Ch. 2)
    embedding_engine.ensure_corpus_embeddings(conn)

    modes = [
        ("lexical", "lexical", False),
        ("semantic", "semantic", False),
        ("hybrid_rrf", "hybrid", False),
        ("hybrid_rerank", "hybrid", True),
    ]

    retrieval_cases = [c for c in cases if c.kind != "spoiler_shield"]
    spoiler_cases = [c for c in cases if c.kind == "spoiler_shield"]

    results_by_mode: dict[str, dict] = {}
    for label, mode_name, do_rerank in modes:
        r1 = 0
        rk = 0
        mrr_sum = 0.0
        latencies: list[float] = []
        spoiler_leaks = 0
        per_case: list[dict] = []

        for case in cases:
            res = search_library(
                conn=conn,
                user_id=None,
                query=case.query,
                book_id=case.scope_book_id,
                mode=mode_name,
                respect_spoilers=True,
                top_k=top_k,
                rerank=do_rerank,
            )
            latencies.append(float(res["trace"].get("retrieval_ms", 0.0)))
            hits = res["hits"]

            if case.kind == "spoiler_shield":
                leaked = False
                for h in hits:
                    if case.max_allowed_chapter is not None and h["chapter_number"] > case.max_allowed_chapter:
                        leaked = True
                    content_l = (h.get("content") or "").lower()
                    if any(term in content_l for term in case.forbidden_terms):
                        leaked = True
                if leaked:
                    spoiler_leaks += 1
                per_case.append(
                    {
                        "name": case.name,
                        "kind": case.kind,
                        "passed": not leaked,
                        "rank": None,
                        "held_back": res["trace"].get("held_back_chunks", 0),
                        "latency_ms": res["trace"].get("retrieval_ms", 0.0),
                    }
                )
            else:
                found_rank = None
                for idx, h in enumerate(hits, start=1):
                    if _hit_matches(h, case):
                        found_rank = idx
                        break
                if found_rank == 1:
                    r1 += 1
                if found_rank is not None:
                    rk += 1
                    mrr_sum += 1.0 / found_rank
                per_case.append(
                    {
                        "name": case.name,
                        "kind": case.kind,
                        "passed": found_rank is not None,
                        "rank": found_rank,
                        "top_book": hits[0]["book_title"] if hits else "",
                        "top_chapter": hits[0]["chapter_number"] if hits else None,
                        "latency_ms": res["trace"].get("retrieval_ms", 0.0),
                    }
                )

        n_ret = max(1, len(retrieval_cases))
        n_sp = len(spoiler_cases)
        results_by_mode[label] = {
            "mode": mode_name,
            "rerank": do_rerank,
            "recall_at_1": round(r1 / n_ret, 4),
            "recall_at_k": round(rk / n_ret, 4),
            "mrr": round(mrr_sum / n_ret, 4),
            "spoiler_leaks": spoiler_leaks,
            "spoiler_tests_total": n_sp,
            "spoiler_leak_rate": round((spoiler_leaks / n_sp) if n_sp else 0.0, 4),
            "avg_ms": round(sum(latencies) / max(1, len(latencies)), 2),
            "p95_ms": _p95(latencies),
            "per_case": per_case,
        }

    books_count = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    chunks_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    return {
        "top_k": top_k,
        "corpus": {
            "books": books_count,
            "chunks": chunks_count,
            "embedding_model": embedding_engine.model_name,
            "embedding_backend": embedding_engine.backend_kind,
            "embedding_dim": embedding_engine.dimension,
        },
        "cases_evaluated": len(cases),
        "retrieval_cases": len(retrieval_cases),
        "spoiler_cases": len(spoiler_cases),
        "modes": results_by_mode,
    }
