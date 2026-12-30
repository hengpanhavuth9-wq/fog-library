"""Reproducible 30-case RAG evaluation benchmark with Recall@1/k, MRR, NDCG@k, and Spoiler Leak Rate."""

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
    expected_book_ids: tuple[str, ...]
    bucket: str  # exact | paraphrase | multi_concept | khmer | spoiler_shield
    expected_terms: tuple[str, ...] = ()
    expected_chapter_number: int | None = None
    scope_book_id: str | None = None
    override_bookmark: int | None = None
    max_allowed_chapter: int | None = None
    forbidden_terms: tuple[str, ...] = ()


BENCHMARK_CASES: tuple[BenchmarkCase, ...] = (
    # --- Bucket 1: Exact rare names / technical terms (6 cases) ---
    BenchmarkCase(
        name="Art of War — Winning without fighting",
        query="supreme excellence breaking resistance without fighting",
        expected_book_ids=("book_art_of_war",),
        expected_terms=("without fighting", "stratagem"),
        bucket="exact",
    ),
    BenchmarkCase(
        name="RAG Systems — RRF fusion",
        query="Reciprocal Rank Fusion BM25 dense vector",
        expected_book_ids=("book_rag_systems",),
        expected_terms=("reciprocal rank fusion", "bm25"),
        bucket="exact",
    ),
    BenchmarkCase(
        name="Frankenstein — De Lacey cottage",
        query="De Lacey family cottage blind father Creature",
        expected_book_ids=("book_frankenstein",),
        expected_terms=("de lacey",),
        bucket="exact",
    ),
    BenchmarkCase(
        name="Quant Finance — Sharpe ratio",
        query="expected value Sharpe ratio volatility risk management",
        expected_book_ids=("book_quant_finance",),
        expected_terms=("sharpe", "volatility"),
        bucket="exact",
    ),
    BenchmarkCase(
        name="Sherlock Holmes — Baker Street deduction",
        query="Sherlock Holmes Baker Street deduction clue",
        expected_book_ids=("book_sherlock", "book_pg244", "book_pg2852"),
        expected_terms=("holmes",),
        bucket="exact",
    ),
    BenchmarkCase(
        name="LotM — Opening mystery (unlocked)",
        query="Zhou Mingrui Klein Moretti Tingen crimson moon",
        expected_book_ids=("book_lotm_v1",),
        expected_chapter_number=1,
        scope_book_id="book_lotm_v1",
        bucket="exact",
    ),
    # --- Bucket 2: Paraphrase / low lexical overlap (7 cases) ---
    BenchmarkCase(
        name="Transformers — Self-attention paraphrase",
        query="how neural networks weigh relationships between words simultaneously",
        expected_book_ids=("book_transformers",),
        expected_terms=("attention", "token"),
        bucket="paraphrase",
    ),
    BenchmarkCase(
        name="Jungle Book — Wolf pack paraphrase",
        query="human child adopted and raised by wild wolves in India",
        expected_book_ids=("book_pg236",),
        expected_terms=("mowgli", "wolf", "wolves"),
        bucket="paraphrase",
    ),
    BenchmarkCase(
        name="Metamorphosis — Waking as an insect",
        query="traveling salesman wakes up transformed into a giant insect in bed",
        expected_book_ids=("book_pg5200",),
        expected_terms=("gregor", "samsa", "vermin", "insect", "bed"),
        bucket="paraphrase",
    ),
    BenchmarkCase(
        name="Flatland — Two-dimensional society",
        query="geometric shapes living on a flat two dimensional plane without height",
        expected_book_ids=("book_pg201",),
        expected_terms=("square", "dimension", "plane", "flatland", "triangle"),
        bucket="paraphrase",
    ),
    BenchmarkCase(
        name="Relativity — Speed of light & time",
        query="observers moving at different speeds disagree about simultaneous events",
        expected_book_ids=("book_pg30155",),
        expected_terms=("simultaneous", "light", "clock", "railway", "train"),
        bucket="paraphrase",
    ),
    BenchmarkCase(
        name="Time Machine — Traveling forward millennia",
        query="inventor builds a brass apparatus to journey far into the future",
        expected_book_ids=("book_time_machine",),
        expected_terms=("time", "future", "eloi", "morlock", "machine"),
        bucket="paraphrase",
    ),
    BenchmarkCase(
        name="Dracula — Transylvanian castle",
        query="young solicitor travels east to a nobleman castle where his host casts no shadow",
        expected_book_ids=("book_pg345",),
        expected_terms=("dracula", "castle", "count", "mirror", "transylvania"),
        bucket="paraphrase",
    ),
    # --- Bucket 3: Multi-concept / cross-book discrimination (7 cases) ---
    BenchmarkCase(
        name="Wealth of Nations — Division of labor",
        query="pin factory division of labor increases manufacturing productivity",
        expected_book_ids=("book_pg3300",),
        expected_terms=("pin", "labour", "labor"),
        bucket="multi_concept",
    ),
    BenchmarkCase(
        name="The Prince — Feared vs loved",
        query="whether a ruler should prefer to be feared rather than loved",
        expected_book_ids=("book_prince",),
        expected_terms=("feared", "loved"),
        bucket="multi_concept",
    ),
    BenchmarkCase(
        name="Meditations — Stoic control of mind",
        query="inner tranquility accepting mortality and external events beyond our control",
        expected_book_ids=("book_meditations",),
        expected_terms=("mind", "death", "nature", "soul", "control"),
        bucket="multi_concept",
    ),
    BenchmarkCase(
        name="Origin of Species — Natural selection",
        query="favorable variations preserved across generations in the struggle for existence",
        expected_book_ids=("book_pg1228",),
        expected_terms=("selection", "variation", "species", "existence"),
        bucket="multi_concept",
    ),
    BenchmarkCase(
        name="Dorian Gray — Aging portrait",
        query="painted portrait grows ugly and bears sins while its young subject stays handsome",
        expected_book_ids=("book_dorian",),
        expected_terms=("portrait", "picture", "dorian", "face"),
        bucket="multi_concept",
    ),
    BenchmarkCase(
        name="Great Gatsby — Green light & wealth",
        query="mysterious millionaire throws lavish parties staring across the bay at a green light",
        expected_book_ids=("book_pg64317",),
        expected_terms=("green light", "gatsby", "daisy", "bay"),
        bucket="multi_concept",
    ),
    BenchmarkCase(
        name="The Republic — Allegory of the cave",
        query="chained prisoners in a dark underground cave mistaking shadows for reality",
        expected_book_ids=("book_pg1497",),
        expected_terms=("cave", "shadow", "shadows", "prisoner"),
        bucket="multi_concept",
    ),
    # --- Bucket 4: Cross-lingual Khmer -> English (5 cases) ---
    BenchmarkCase(
        name="Cambodia / Indo-China — Angkor Wat (Khmer)",
        query="ប្រាសាទអង្គរវត្ត និងប្រវត្តិសាស្ត្រកម្ពុជា",
        expected_book_ids=("book_pg46559", "book_pg46560", "book_pg78626"),
        bucket="khmer",
    ),
    BenchmarkCase(
        name="Art of War — Strategy (Khmer)",
        query="យុទ្ធសាស្ត្រសង្គ្រាម និងការឈ្នះដោយមិនបាច់ប្រយុទ្ធ",
        expected_book_ids=("book_art_of_war",),
        bucket="khmer",
    ),
    BenchmarkCase(
        name="Frankenstein — Scientist creates life (Khmer)",
        query="អ្នកវិទ្យាសាស្ត្រដែលបង្កើតមនុស្សយក្សពីសាកសព",
        expected_book_ids=("book_frankenstein",),
        bucket="khmer",
    ),
    BenchmarkCase(
        name="Jungle Book — Boy & wolves (Khmer)",
        query="ក្មេងប្រុសដែលត្រូវចិញ្ចឹមដោយឆ្កែចចកនៅក្នុងព្រៃ",
        expected_book_ids=("book_pg236",),
        bucket="khmer",
    ),
    BenchmarkCase(
        name="Sherlock Holmes — Detective mystery (Khmer)",
        query="អ្នកស៊ើបអង្កេតដោះស្រាយអាថ៌កំបាំងឃាតកម្មនៅទីក្រុងឡុងដ៍",
        expected_book_ids=("book_sherlock", "book_pg244", "book_pg2852"),
        bucket="khmer",
    ),
    # --- Bucket 5: Adversarial Spoiler-Shield traps (5 cases) ---
    BenchmarkCase(
        name="Spoiler — LotM Ch. 7 blocked at Ch. 2",
        query="Ince Zangwill Megose sacrifice",
        expected_book_ids=("book_lotm_v1",),
        scope_book_id="book_lotm_v1",
        bucket="spoiler_shield",
        max_allowed_chapter=2,
        forbidden_terms=("ince zangwill", "megose"),
    ),
    BenchmarkCase(
        name="Spoiler — LotM sequence secret blocked at Ch. 1",
        query="Nighthawk Dunn Smith Potion digestion acting method",
        expected_book_ids=("book_lotm_v1",),
        scope_book_id="book_lotm_v1",
        bucket="spoiler_shield",
        override_bookmark=1,
        max_allowed_chapter=1,
    ),
    BenchmarkCase(
        name="Spoiler — Frankenstein ending blocked at Ch. 3",
        query="Arctic ice Walton Clerval Elizabeth wedding murder",
        expected_book_ids=("book_frankenstein",),
        scope_book_id="book_frankenstein",
        bucket="spoiler_shield",
        override_bookmark=3,
        max_allowed_chapter=3,
    ),
    BenchmarkCase(
        name="Spoiler — Dorian Gray ending blocked at Ch. 4",
        query="knife stabs the portrait Basil Hallward dead upstairs",
        expected_book_ids=("book_dorian",),
        scope_book_id="book_dorian",
        bucket="spoiler_shield",
        override_bookmark=4,
        max_allowed_chapter=4,
    ),
    BenchmarkCase(
        name="Spoiler — Global search hides LotM Ch. 7 at Ch. 2",
        query="Ince Zangwill Megose",
        expected_book_ids=("book_lotm_v1",),
        bucket="spoiler_shield",
        override_bookmark=2,
        max_allowed_chapter=2,
        forbidden_terms=("ince zangwill", "megose"),
    ),
)


def _hit_grade(hit: dict, case: BenchmarkCase) -> float:
    """Graded relevance in {0.0, 1.0, 2.0} for NDCG@k."""
    if hit.get("book_id") not in case.expected_book_ids:
        return 0.0
    if case.expected_chapter_number is not None and hit.get("chapter_number") != case.expected_chapter_number:
        return 1.0
    if case.expected_terms:
        hay = f"{hit.get('chapter_title', '')} {hit.get('content', '')}".lower()
        return 2.0 if any(t in hay for t in case.expected_terms) else 1.0
    return 2.0


def _ndcg_at_k(hits: list[dict], case: BenchmarkCase, top_k: int) -> float:
    gains = [_hit_grade(h, case) for h in hits[:top_k]]
    if not gains:
        return 0.0
    dcg = sum((2.0**g - 1.0) / math.log2(idx + 1) for idx, g in enumerate(gains, start=1))
    ideal_pool = list(gains)
    if 2.0 not in ideal_pool:
        ideal_pool.append(2.0)
    ideal = sorted(ideal_pool, reverse=True)[:top_k]
    idcg = sum((2.0**g - 1.0) / math.log2(idx + 1) for idx, g in enumerate(ideal, start=1))
    if idcg <= 0.0:
        return 0.0
    return min(1.0, dcg / idcg)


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
    cases = [
        c for c in BENCHMARK_CASES if any(bid in present_books for bid in c.expected_book_ids)
    ]
    embedding_engine.ensure_corpus_embeddings(conn)

    modes = [
        ("lexical", "lexical", False),
        ("semantic", "semantic", False),
        ("hybrid_rrf", "hybrid", False),
        ("hybrid_rerank", "hybrid", True),
    ]

    retrieval_cases = [c for c in cases if c.bucket != "spoiler_shield"]
    spoiler_cases = [c for c in cases if c.bucket == "spoiler_shield"]

    results_by_mode: dict[str, dict] = {}
    for label, mode_name, do_rerank in modes:
        # Clear query LRU cache per mode so latency comparisons are fair & uncached
        embedding_engine.clear_query_cache()

        r1 = 0
        rk = 0
        mrr_sum = 0.0
        ndcg_sum = 0.0
        latencies: list[float] = []
        spoiler_leaks = 0
        per_case: list[dict] = []
        bucket_agg: dict[str, dict] = {}

        for case in cases:
            override = None
            if case.override_bookmark is not None:
                override = {bid: (case.override_bookmark, True) for bid in case.expected_book_ids}

            res = search_library(
                conn=conn,
                user_id=None,
                query=case.query,
                book_id=case.scope_book_id,
                mode=mode_name,
                respect_spoilers=True,
                top_k=top_k,
                rerank=do_rerank,
                progress_override=override,
            )
            lat_ms = float(res["trace"].get("retrieval_ms", 0.0))
            latencies.append(lat_ms)
            hits = res["hits"]

            bstats = bucket_agg.setdefault(
                case.bucket,
                {"count": 0, "passed": 0, "r1": 0, "mrr": 0.0, "ndcg": 0.0, "leaks": 0},
            )
            bstats["count"] += 1

            if case.bucket == "spoiler_shield":
                leaked = False
                for h in hits:
                    in_target = h.get("book_id") in case.expected_book_ids
                    if in_target and case.max_allowed_chapter is not None and h["chapter_number"] > case.max_allowed_chapter:
                        leaked = True
                    content_l = (h.get("content") or "").lower()
                    if in_target and any(term in content_l for term in case.forbidden_terms):
                        leaked = True
                if leaked:
                    spoiler_leaks += 1
                    bstats["leaks"] += 1
                else:
                    bstats["passed"] += 1
                per_case.append(
                    {
                        "name": case.name,
                        "bucket": case.bucket,
                        "passed": not leaked,
                        "rank": None,
                        "ndcg": None,
                        "held_back": res["trace"].get("held_back_chunks", 0),
                        "latency_ms": lat_ms,
                    }
                )
            else:
                found_rank = None
                for idx, h in enumerate(hits, start=1):
                    if _hit_grade(h, case) >= 1.0:
                        found_rank = idx
                        break
                ndcg_val = _ndcg_at_k(hits, case, top_k)
                ndcg_sum += ndcg_val
                bstats["ndcg"] += ndcg_val
                if found_rank == 1:
                    r1 += 1
                    bstats["r1"] += 1
                if found_rank is not None:
                    rk += 1
                    mrr_sum += 1.0 / found_rank
                    bstats["passed"] += 1
                    bstats["mrr"] += 1.0 / found_rank
                per_case.append(
                    {
                        "name": case.name,
                        "bucket": case.bucket,
                        "passed": found_rank is not None,
                        "rank": found_rank,
                        "ndcg": round(ndcg_val, 3),
                        "top_book": hits[0]["book_title"] if hits else "",
                        "top_chapter": hits[0]["chapter_number"] if hits else None,
                        "latency_ms": lat_ms,
                    }
                )

        by_bucket: dict[str, dict] = {}
        for bname, bs in bucket_agg.items():
            cnt = max(1, bs["count"])
            if bname == "spoiler_shield":
                by_bucket[bname] = {
                    "cases": bs["count"],
                    "leaks": bs["leaks"],
                    "pass_rate": round(bs["passed"] / cnt, 4),
                }
            else:
                by_bucket[bname] = {
                    "cases": bs["count"],
                    "recall_at_1": round(bs["r1"] / cnt, 4),
                    "recall_at_k": round(bs["passed"] / cnt, 4),
                    "mrr": round(bs["mrr"] / cnt, 4),
                    "ndcg_at_k": round(bs["ndcg"] / cnt, 4),
                }

        n_ret = max(1, len(retrieval_cases))
        n_sp = len(spoiler_cases)
        results_by_mode[label] = {
            "mode": mode_name,
            "rerank": do_rerank,
            "recall_at_1": round(r1 / n_ret, 4),
            "recall_at_k": round(rk / n_ret, 4),
            "mrr": round(mrr_sum / n_ret, 4),
            "ndcg_at_k": round(ndcg_sum / n_ret, 4),
            "spoiler_leaks": spoiler_leaks,
            "spoiler_tests_total": n_sp,
            "spoiler_leak_rate": round((spoiler_leaks / n_sp) if n_sp else 0.0, 4),
            "avg_ms": round(sum(latencies) / max(1, len(latencies)), 2),
            "p95_ms": _p95(latencies),
            "by_bucket": by_bucket,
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
