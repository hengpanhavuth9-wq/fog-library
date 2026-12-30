"""CLI runner for The Fog Library 30-case RAG evaluation benchmark."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db import db_session, init_db
from backend.app.rag.eval_bench import run_rag_benchmark


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Lexical vs Dense vs Hybrid RRF vs Hybrid+Rerank")
    parser.add_argument("--top-k", type=int, default=5, help="Cutoff k for Recall@k, MRR, and NDCG@k")
    parser.add_argument("--json", type=str, default="", help="Optional path to write JSON report")
    args = parser.parse_args()

    init_db()
    with db_session() as conn:
        report = run_rag_benchmark(conn, top_k=args.top_k)

    corp = report["corpus"]
    k = report["top_k"]
    print(f"\nThe Fog Library RAG Benchmark (k={k})")
    print(
        f"Corpus: {corp['books']} books | {corp['chunks']} chunks | "
        f"{corp['embedding_backend']}:{corp['embedding_model']} ({corp['embedding_dim']}d)"
    )
    print(f"Cases:  {report['retrieval_cases']} retrieval + {report['spoiler_cases']} spoiler-shield\n")
    print(f"| Mode | Recall@1 | Recall@{k} | MRR | NDCG@{k} | Spoiler Leak | Avg ms | P95 ms |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for name, m in report["modes"].items():
        print(
            f"| {name} | {m['recall_at_1']*100:.1f}% | {m['recall_at_k']*100:.1f}% | "
            f"{m['mrr']:.3f} | {m['ndcg_at_k']:.3f} | "
            f"{m['spoiler_leak_rate']*100:.1f}% ({m['spoiler_leaks']}/{m['spoiler_tests_total']}) | "
            f"{m['avg_ms']:.1f} | {m['p95_ms']:.1f} |"
        )

    print("\n### Per-Bucket Recall@1 / NDCG@" + str(k))
    buckets = ("exact", "paraphrase", "multi_concept", "khmer")
    header = "| Bucket | Cases | lexical | semantic | hybrid_rrf | hybrid_rerank |"
    print(header)
    print("|---|---:|---:|---:|---:|---:|")
    for b in buckets:
        sample = report["modes"]["lexical"]["by_bucket"].get(b)
        if not sample:
            continue
        cells = []
        for mode_name in ("lexical", "semantic", "hybrid_rrf", "hybrid_rerank"):
            bm = report["modes"][mode_name]["by_bucket"].get(b, {})
            cells.append(f"{bm.get('recall_at_1', 0.0)*100:.0f}% / {bm.get('ndcg_at_k', 0.0):.2f}")
        print(f"| {b} | {sample['cases']} | " + " | ".join(cells) + " |")

    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nSaved JSON report to {out}")


if __name__ == "__main__":
    main()
