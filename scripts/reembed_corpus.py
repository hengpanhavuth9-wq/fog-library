"""Re-embed all library chunks in SQLite using the active embedding engine (EmbeddingGemma via Ollama).

Usage (from the project root):
    .\\.venv\\Scripts\\python.exe scripts\\reembed_corpus.py
    .\\.venv\\Scripts\\python.exe scripts\\reembed_corpus.py --force
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.db import db_session, init_db  # noqa: E402
from backend.app.rag.embeddings import embedding_engine  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="Force re-embedding even if model matches")
    ap.add_argument("--commit-every", type=int, default=512, help="Commit to SQLite every N chunks")
    args = ap.parse_args()

    init_db()
    t0 = time.time()
    last_print = [0.0]

    with db_session() as conn:
        embedding_engine.initialize()
        total_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        print(
            f"Active embedder: {embedding_engine.backend_kind} / {embedding_engine.model_name} "
            f"(dim={embedding_engine.dimension}) across {total_chunks:,} chunks",
            flush=True,
        )

        def _on_progress(done: int, total: int) -> None:
            now = time.time()
            if done == total or (now - last_print[0] >= 3.0):
                elapsed = max(0.01, now - t0)
                rate = done / elapsed
                eta = (total - done) / max(0.1, rate)
                print(
                    f"  embedded {done:,}/{total:,} ({done * 100 / max(1, total):.1f}%) "
                    f"| {rate:.1f} chunks/s | ETA {eta:.0f}s",
                    flush=True,
                )
                last_print[0] = now

        embedding_engine.ensure_corpus_embeddings(
            conn,
            force_reembed=args.force,
            progress=_on_progress,
            commit_every=args.commit_every,
        )
        stored_meta = conn.execute("SELECT value FROM meta WHERE key = 'embed_model'").fetchone()
        expected_bytes = embedding_engine.dimension * 4
        verified = conn.execute(
            "SELECT COUNT(*) FROM chunks WHERE embedding IS NOT NULL AND length(embedding) = ?",
            (expected_bytes,),
        ).fetchone()[0]

    print(
        f"Done in {time.time() - t0:.1f}s: meta.embed_model={stored_meta['value'] if stored_meta else 'none'}, "
        f"verified {verified:,}/{total_chunks:,} chunks @ {embedding_engine.dimension}d.",
        flush=True,
    )


if __name__ == "__main__":
    main()
