"""Embedding engine supporting local Ollama EmbeddingGemma, fastembed ONNX, and TF-IDF+SVD fallback."""

from __future__ import annotations

import importlib.util
import logging
import sqlite3
import threading
import time
from collections import OrderedDict
from typing import Sequence

import httpx
import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.preprocessing import normalize

from .. import config

logger = logging.getLogger("fog_library.embeddings")


def _l2_normalize(mat: np.ndarray) -> np.ndarray:
    if mat.size == 0:
        return mat.astype(np.float32)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return (mat / norms).astype(np.float32)


class EmbeddingEngine:
    """Produces normalized dense embeddings and manages an in-memory chunk matrix cache."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._backend_kind: str | None = None  # "ollama" | "fastembed" | "tfidf_svd"
        self._model_name: str = "uninitialized"
        self._dimension: int = 768
        self._ollama_url: str = config.settings.ollama_base_url.rstrip("/")
        self._fe_model = None
        self._tfidf: FeatureUnion | None = None
        self._svd: TruncatedSVD | None = None

        # In-memory normalized matrix cache + vectorized metadata arrays
        self._http_client: httpx.Client | None = None
        self._cache_valid: bool = False
        self._cache_db_path: str | None = None
        self._chunk_ids: list[str] = []
        self._book_ids_arr: list[str] = []
        self._chapter_ids_arr: list[str] = []
        self._chapter_nums_arr: np.ndarray = np.zeros(0, dtype=np.int32)
        self._book_to_int: dict[str, int] = {}
        self._book_idx_arr: np.ndarray = np.zeros(0, dtype=np.int32)
        self._id_to_row: dict[str, int] = {}
        self._matrix: np.ndarray | None = None
        self._query_cache: OrderedDict[tuple, np.ndarray] = OrderedDict()

    QUERY_CACHE_SIZE = 256

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def backend_kind(self) -> str:
        return self._backend_kind or "uninitialized"

    OLLAMA_BATCH_SIZE = 64
    OLLAMA_MAX_CHARS = 6000

    @staticmethod
    def _match_ollama_embed_model(installed: list[str], preferred: str) -> str | None:
        pref = (preferred or "").strip().lower()
        candidates = [c for c in (pref, "embeddinggemma-2", "embeddinggemma") if c]
        for cand in candidates:
            for name in installed:
                nl = name.lower()
                if nl == cand or nl == f"{cand}:latest" or nl.startswith(f"{cand}:"):
                    return name
        for cand in candidates:
            for name in installed:
                if cand in name.lower():
                    return name
        return None

    def _try_init_ollama(self) -> bool:
        cfg = config.settings
        if cfg.disable_ollama_embed:
            return False
        base_url = (cfg.ollama_base_url or "http://127.0.0.1:11434").rstrip("/")
        try:
            with httpx.Client(timeout=httpx.Timeout(2.0, connect=0.5)) as client:
                tags_resp = client.get(f"{base_url}/api/tags")
                if tags_resp.status_code != 200:
                    return False
                models = [m.get("name", "") for m in tags_resp.json().get("models", []) if m.get("name")]
        except Exception:
            return False

        matched = self._match_ollama_embed_model(models, cfg.ollama_embedding_model)
        if not matched:
            return False

        probe_input = (
            "title: none | text: The Fog Library initialization probe."
            if "gemma" in matched.lower()
            else "The Fog Library initialization probe."
        )
        try:
            with httpx.Client(timeout=httpx.Timeout(30.0, connect=2.0)) as client:
                resp = client.post(
                    f"{base_url}/api/embed",
                    json={"model": matched, "input": [probe_input]},
                )
                if resp.status_code != 200:
                    logger.warning("Ollama embed probe failed for %s: HTTP %s", matched, resp.status_code)
                    return False
                embs = resp.json().get("embeddings") or []
                if not embs or not embs[0]:
                    return False
                raw_dim = len(embs[0])
        except Exception as exc:
            logger.warning("Could not initialize Ollama embed model %s: %s", matched, exc)
            return False

        req_dim = int(getattr(cfg, "embedding_dim", 768) or 0)
        target_dim = raw_dim if req_dim <= 0 else min(raw_dim, req_dim)
        self._ollama_url = base_url
        self._backend_kind = "ollama"
        self._model_name = matched
        self._dimension = target_dim
        logger.info("Loaded Ollama embedding model %s (dim=%d, raw=%d)", matched, target_dim, raw_dim)
        return True

    def _get_ollama_client(self) -> httpx.Client:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.Client(timeout=httpx.Timeout(120.0, connect=5.0))
        return self._http_client

    def _reset_ollama_client(self) -> None:
        if self._http_client is not None:
            try:
                self._http_client.close()
            except Exception:
                pass
            self._http_client = None

    @staticmethod
    def _conn_db_key(conn: sqlite3.Connection) -> str:
        try:
            row = conn.execute("PRAGMA database_list").fetchone()
            return str(row["file"] or "") if row else ""
        except sqlite3.OperationalError:
            return ""

    def _ollama_embed_batch(self, texts: list[str]) -> np.ndarray:
        """Embed texts in sub-batches via Ollama /api/embed with MRL truncation & L2 norm."""
        out_chunks: list[np.ndarray] = []
        base_url = self._ollama_url
        model = self._model_name
        for start in range(0, len(texts), self.OLLAMA_BATCH_SIZE):
            sub = [t[: self.OLLAMA_MAX_CHARS] for t in texts[start : start + self.OLLAMA_BATCH_SIZE]]
            last_exc: Exception | None = None
            for attempt in range(2):
                try:
                    client = self._get_ollama_client()
                    resp = client.post(
                        f"{base_url}/api/embed",
                        json={"model": model, "input": sub},
                    )
                    resp.raise_for_status()
                    embs = resp.json().get("embeddings") or []
                    if len(embs) != len(sub):
                        raise RuntimeError(
                            f"Ollama /api/embed returned {len(embs)} embeddings for {len(sub)} inputs."
                        )
                    arr = np.asarray(embs, dtype=np.float32)
                    if arr.shape[1] > self._dimension:
                        arr = arr[:, : self._dimension]
                    out_chunks.append(_l2_normalize(arr))
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    self._reset_ollama_client()
                    if attempt == 0:
                        time.sleep(0.3)
            if last_exc is not None:
                raise last_exc
        if not out_chunks:
            return np.zeros((0, self._dimension), dtype=np.float32)
        return np.vstack(out_chunks).astype(np.float32)

    def initialize(self, corpus_texts: Sequence[str] | None = None) -> None:
        with self._lock:
            if self._backend_kind is not None:
                return
            if self._try_init_ollama():
                return

            cfg = config.settings
            if not cfg.disable_fastembed:
                if importlib.util.find_spec("fastembed") is None:
                    logger.info(
                        "Ollama embed & fastembed unavailable; using built-in local TF-IDF + SVD dense vector engine."
                    )
                else:
                    candidates = [
                        cfg.embedding_model,
                        "intfloat/multilingual-e5-small",
                        cfg.fallback_embedding_model,
                    ]
                    for candidate in candidates:
                        try:
                            from fastembed import TextEmbedding

                            model = TextEmbedding(model_name=candidate)
                            probe = list(model.embed(["The Fog Library initialization probe."]))
                            vec = np.asarray(probe[0], dtype=np.float32)
                            self._fe_model = model
                            self._backend_kind = "fastembed"
                            self._model_name = candidate
                            self._dimension = int(vec.shape[0])
                            logger.info(
                                "Loaded fastembed model %s (dim=%d)",
                                self._model_name,
                                self._dimension,
                            )
                            return
                        except Exception as exc:
                            logger.warning("Could not load fastembed model %s: %s", candidate, exc)

            self._init_tfidf_svd(corpus_texts or ["The Fog Library corpus placeholder."])

    def _init_tfidf_svd(self, corpus_texts: Sequence[str]) -> None:
        texts = [t for t in corpus_texts if t and t.strip()] or [
            "The Fog Library spoiler-safe retrieval corpus."
        ]
        self._tfidf = FeatureUnion(
            [
                ("word", TfidfVectorizer(ngram_range=(1, 2), max_features=6000, sublinear_tf=True)),
                (
                    "char",
                    TfidfVectorizer(
                        analyzer="char_wb",
                        ngram_range=(3, 5),
                        max_features=6000,
                        sublinear_tf=True,
                    ),
                ),
            ]
        )
        sparse_mat = self._tfidf.fit_transform(texts)
        n_samples, n_features = sparse_mat.shape
        target_dim = min(128, max(2, min(n_samples - 1, n_features - 1)))
        if n_samples >= 4 and n_features >= 4 and target_dim >= 2:
            self._svd = TruncatedSVD(n_components=target_dim, random_state=42)
            self._svd.fit(sparse_mat)
            self._dimension = target_dim
        else:
            self._svd = None
            self._dimension = min(128, max(1, n_features))
        self._backend_kind = "tfidf_svd"
        self._model_name = f"local-tfidf-svd-{self._dimension}d"
        logger.info("Initialized fallback embedding engine %s", self._model_name)

    def refit_if_fallback(self, corpus_texts: Sequence[str]) -> bool:
        with self._lock:
            if self._backend_kind != "tfidf_svd":
                return False
            self._init_tfidf_svd(corpus_texts)
            self.invalidate_cache()
            return True

    def clear_query_cache(self) -> None:
        with self._lock:
            self._query_cache.clear()

    def embed_texts(self, texts: Sequence[str], titles: Sequence[str | None] | None = None) -> np.ndarray:
        if not texts:
            return np.zeros((0, self._dimension), dtype=np.float32)
        with self._lock:
            if self._backend_kind is None:
                self.initialize(texts)

            if self._backend_kind == "ollama":
                is_gemma = "gemma" in self._model_name.lower()
                if is_gemma and titles is not None and len(titles) == len(texts):
                    prepared = [
                        t if t.startswith(("task:", "title:")) else f"title: {(titles[i] or 'none').strip() or 'none'} | text: {t}"
                        for i, t in enumerate(texts)
                    ]
                else:
                    prepared = [
                        t if (not is_gemma or t.startswith(("task:", "title:"))) else f"title: none | text: {t}"
                        for t in texts
                    ]
                return self._ollama_embed_batch(prepared)

            if self._backend_kind == "fastembed" and self._fe_model is not None:
                vecs = list(self._fe_model.embed(list(texts)))
                return _l2_normalize(np.asarray(vecs, dtype=np.float32))

            assert self._tfidf is not None
            sparse_mat = self._tfidf.transform(list(texts))
            if self._svd is not None:
                dense = self._svd.transform(sparse_mat)
            else:
                dense = sparse_mat.toarray()[:, : self._dimension]
                if dense.shape[1] < self._dimension:
                    pad = np.zeros((dense.shape[0], self._dimension - dense.shape[1]), dtype=np.float32)
                    dense = np.hstack([dense, pad])
            dense = normalize(dense, norm="l2", axis=1)
            return dense.astype(np.float32)

    def embed_query(self, query: str) -> np.ndarray:
        text = query.strip() or "library"
        with self._lock:
            if self._backend_kind is None:
                self.initialize([text])
            if self._backend_kind == "ollama" and "gemma" in self._model_name.lower():
                text = f"task: search result | query: {text}"
            elif self._backend_kind == "fastembed" and "e5" in self._model_name.lower():
                text = f"query: {text}"
            cache_key = (self._backend_kind, self._model_name, self._dimension, text)
            cached = self._query_cache.get(cache_key)
            if cached is not None:
                self._query_cache.move_to_end(cache_key)
                return cached
            vec = self.embed_texts([text])[0]
            self._query_cache[cache_key] = vec
            if len(self._query_cache) > self.QUERY_CACHE_SIZE:
                self._query_cache.popitem(last=False)
            return vec

    def invalidate_cache(self) -> None:
        with self._lock:
            self._cache_valid = False
            self._cache_db_path = None
            self._chunk_ids = []
            self._book_ids_arr = []
            self._chapter_ids_arr = []
            self._chapter_nums_arr = np.zeros(0, dtype=np.int32)
            self._book_to_int = {}
            self._book_idx_arr = np.zeros(0, dtype=np.int32)
            self._id_to_row = {}
            self._matrix = None
            self._query_cache.clear()

    # --- persistence of the fitted TF-IDF+SVD model (so restarts don't refit on a huge corpus) ---
    _signature: str | None = None
    FIT_SAMPLE = 6000
    EMBED_BATCH = 2000

    @staticmethod
    def _model_path(conn: sqlite3.Connection):
        from pathlib import Path

        row = conn.execute("PRAGMA database_list").fetchone()
        db_file = Path(row["file"] if row and row["file"] else str(config.settings.db_path))
        return db_file.with_name(db_file.stem + ".embedder.pkl")

    @staticmethod
    def _meta_val(conn: sqlite3.Connection, key: str) -> str | None:
        try:
            r = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
            return r["value"] if r else None
        except sqlite3.OperationalError:
            return None

    @staticmethod
    def _meta_sig(conn: sqlite3.Connection) -> str | None:
        return EmbeddingEngine._meta_val(conn, "embed_signature")

    def _model_key(self) -> str:
        return f"{self._backend_kind}:{self._model_name}:{self._dimension}"

    def _set_meta(self, conn: sqlite3.Connection, key: str, value: str) -> None:
        try:
            conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
        except sqlite3.OperationalError:
            pass

    def _try_load_persisted(self, conn: sqlite3.Connection) -> bool:
        import pickle

        sig = self._meta_sig(conn)
        path = self._model_path(conn)
        if not sig or not path.exists():
            return False
        try:
            with open(path, "rb") as fh:
                data = pickle.load(fh)
            if data.get("signature") != sig:
                return False
            self._tfidf, self._svd, self._dimension = data["tfidf"], data["svd"], data["dimension"]
            self._backend_kind = "tfidf_svd"
            self._model_name = f"local-tfidf-svd-{self._dimension}d"
            self._signature = sig
            self.invalidate_cache()
            return True
        except Exception as exc:  # corrupted / incompatible pickle -> refit
            logger.warning("Could not load persisted embedder: %s", exc)
            return False

    def _persist(self, conn: sqlite3.Connection) -> None:
        import pickle
        import uuid as _uuid

        sig = _uuid.uuid4().hex
        path = self._model_path(conn)
        try:
            with open(path, "wb") as fh:
                pickle.dump({"signature": sig, "tfidf": self._tfidf, "svd": self._svd, "dimension": self._dimension}, fh)
            conn.execute(
                "INSERT INTO meta (key, value) VALUES ('embed_signature', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (sig,),
            )
            self._signature = sig
        except (OSError, sqlite3.OperationalError) as exc:
            logger.warning("Could not persist embedder: %s", exc)

    def _sample_texts(self, conn: sqlite3.Connection, total: int) -> list[str]:
        step = max(1, total // self.FIT_SAMPLE)
        rows = conn.execute(
            "SELECT content FROM (SELECT content, ROW_NUMBER() OVER (ORDER BY id) AS rn FROM chunks) WHERE (rn - 1) % ? = 0",
            (step,),
        ).fetchall()
        return [r["content"] for r in rows]

    def ensure_corpus_embeddings(
        self,
        conn: sqlite3.Connection,
        force_reembed: bool = False,
        progress=None,
        commit_every: int = 0,
    ) -> None:
        with self._lock:
            db_key = self._conn_db_key(conn)
            if (
                not force_reembed
                and self._cache_valid
                and self._backend_kind is not None
                and progress is None
                and self._cache_db_path == db_key
            ):
                total_fast = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
                sig_ok = (self._backend_kind != "tfidf_svd") or (self._meta_sig(conn) == self._signature)
                if total_fast == len(self._chunk_ids) and sig_ok:
                    return

            total = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            if not total:
                self.initialize([])
                self.invalidate_cache()
                return

            # Another process (e.g. an import script) refit the TF-IDF+SVD model -> reload it
            if self._backend_kind == "tfidf_svd" and not force_reembed:
                sig = self._meta_sig(conn)
                if sig and sig != self._signature:
                    if not self._try_load_persisted(conn):
                        force_reembed = True

            if self._backend_kind is None:
                if not self._try_init_ollama():
                    cfg = config.settings
                    if cfg.disable_fastembed or importlib.util.find_spec("fastembed") is None:
                        if not force_reembed and self._try_load_persisted(conn):
                            pass
                        else:
                            self._init_tfidf_svd(self._sample_texts(conn, total))
                            self._persist(conn)
                            force_reembed = True
                    else:
                        self.initialize(self._sample_texts(conn, total))
            elif force_reembed and self._backend_kind == "tfidf_svd":
                self._init_tfidf_svd(self._sample_texts(conn, total))
                self._persist(conn)

            model_key = self._model_key()
            pending_key = f"pending:{model_key}"
            stored_model = self._meta_val(conn, "embed_model")
            expected_bytes = self._dimension * 4

            if not force_reembed and stored_model not in (model_key, pending_key):
                if stored_model is not None or self._backend_kind != "tfidf_svd":
                    # Cleanly invalidate old-model vectors once so any resume skips completed batches safely
                    conn.execute("UPDATE chunks SET embedding = NULL")
                    self._set_meta(conn, "embed_model", pending_key)
                    if commit_every:
                        conn.commit()
            elif force_reembed:
                conn.execute("UPDATE chunks SET embedding = NULL")
                self._set_meta(conn, "embed_model", pending_key)
                if commit_every:
                    conn.commit()

            ids = [
                r[0]
                for r in conn.execute(
                    "SELECT id FROM chunks WHERE embedding IS NULL OR length(embedding) != ? ORDER BY id",
                    (expected_bytes,),
                ).fetchall()
            ]
            if not ids:
                if stored_model != model_key:
                    self._set_meta(conn, "embed_model", model_key)
                    if commit_every:
                        conn.commit()
                return

            batch_sz = self.OLLAMA_BATCH_SIZE if self._backend_kind == "ollama" else self.EMBED_BATCH
            since_commit = 0
            for start in range(0, len(ids), batch_sz):
                batch = ids[start : start + batch_sz]
                marks = ",".join("?" * len(batch))
                rows = conn.execute(f"SELECT id, content FROM chunks WHERE id IN ({marks})", batch).fetchall()
                vecs = self.embed_texts([r["content"] for r in rows])
                conn.executemany(
                    "UPDATE chunks SET embedding = ? WHERE id = ?",
                    [(vecs[i].tobytes(), rows[i]["id"]) for i in range(len(rows))],
                )
                since_commit += len(rows)
                if commit_every and since_commit >= commit_every:
                    conn.commit()
                    since_commit = 0
                if progress:
                    progress(min(start + len(batch), len(ids)), len(ids))

            self._set_meta(conn, "embed_model", model_key)
            if commit_every:
                conn.commit()
            self.invalidate_cache()

    def _load_cache(self, conn: sqlite3.Connection) -> None:
        db_key = self._conn_db_key(conn)
        rows = conn.execute(
            "SELECT id, book_id, chapter_id, chapter_number, embedding FROM chunks "
            "WHERE embedding IS NOT NULL ORDER BY book_id, chapter_number, chunk_index"
        ).fetchall()
        if not rows:
            self._chunk_ids = []
            self._book_ids_arr = []
            self._chapter_ids_arr = []
            self._chapter_nums_arr = np.zeros(0, dtype=np.int32)
            self._book_to_int = {}
            self._book_idx_arr = np.zeros(0, dtype=np.int32)
            self._id_to_row = {}
            self._matrix = np.zeros((0, self._dimension), dtype=np.float32)
            self._cache_db_path = db_key
            self._cache_valid = True
            return

        expected_bytes = self._dimension * 4
        valid_ids: list[str] = []
        valid_book_ids: list[str] = []
        valid_chap_ids: list[str] = []
        valid_chap_nums: list[int] = []
        valid_book_idxs: list[int] = []
        book_to_int: dict[str, int] = {}
        valid_blobs: list[bytes] = []
        for r in rows:
            blob = r["embedding"]
            if blob and len(blob) == expected_bytes:
                bid = r["book_id"]
                bidx = book_to_int.get(bid)
                if bidx is None:
                    bidx = len(book_to_int)
                    book_to_int[bid] = bidx
                valid_ids.append(r["id"])
                valid_book_ids.append(bid)
                valid_chap_ids.append(r["chapter_id"])
                valid_chap_nums.append(int(r["chapter_number"]))
                valid_book_idxs.append(bidx)
                valid_blobs.append(blob)

        if not valid_blobs:
            self._chunk_ids = []
            self._book_ids_arr = []
            self._chapter_ids_arr = []
            self._chapter_nums_arr = np.zeros(0, dtype=np.int32)
            self._book_to_int = {}
            self._book_idx_arr = np.zeros(0, dtype=np.int32)
            self._id_to_row = {}
            self._matrix = np.zeros((0, self._dimension), dtype=np.float32)
        else:
            n = len(valid_blobs)
            mat = np.empty((n, self._dimension), dtype=np.float32)
            for i, blob in enumerate(valid_blobs):
                mat[i] = np.frombuffer(blob, dtype=np.float32)
            norms = np.linalg.norm(mat, axis=1, keepdims=True)
            norms[norms == 0.0] = 1.0
            mat /= norms
            self._chunk_ids = valid_ids
            self._book_ids_arr = valid_book_ids
            self._chapter_ids_arr = valid_chap_ids
            self._chapter_nums_arr = np.asarray(valid_chap_nums, dtype=np.int32)
            self._book_to_int = book_to_int
            self._book_idx_arr = np.asarray(valid_book_idxs, dtype=np.int32)
            self._id_to_row = {cid: idx for idx, cid in enumerate(valid_ids)}
            self._matrix = mat
        self._cache_db_path = db_key
        self._cache_valid = True

    def build_scope_mask(
        self,
        conn: sqlite3.Connection,
        progress_map: dict[str, tuple[int, bool]],
        effective_book_ids: Sequence[str] | None,
        chapter_id: str | None,
        respect_spoilers: bool,
    ) -> tuple[int, int, int, np.ndarray, list[dict]]:
        """Vectorized scope & Spoiler-Shield filtering in <0.5 ms over 32k+ chunks."""
        with self._lock:
            db_key = self._conn_db_key(conn)
            if not self._cache_valid or self._cache_db_path != db_key:
                self._load_cache(conn)
            n = self._matrix.shape[0] if self._matrix is not None else 0
            if n == 0:
                return 0, 0, 0, np.zeros(0, dtype=bool), []

            if effective_book_ids:
                target_ints = [self._book_to_int[b] for b in effective_book_ids if b in self._book_to_int]
                if not target_ints:
                    return 0, 0, 0, np.zeros(n, dtype=bool), []
                if len(target_ints) == 1:
                    in_scope = self._book_idx_arr == target_ints[0]
                else:
                    in_scope = np.isin(self._book_idx_arr, target_ints)
            else:
                in_scope = np.ones(n, dtype=bool)

            if chapter_id:
                chap_mask = np.fromiter(
                    (cid == chapter_id for cid in self._chapter_ids_arr),
                    dtype=bool,
                    count=n,
                )
                in_scope = in_scope & chap_mask

            open_mask = np.ones(n, dtype=bool)
            if respect_spoilers:
                scoped_books = effective_book_ids if effective_book_ids else list(self._book_to_int.keys())
                for bid in scoped_books:
                    cur_chap, shield_on = progress_map.get(bid, (0, False))
                    if not shield_on:
                        continue
                    bidx = self._book_to_int.get(bid)
                    if bidx is None:
                        continue
                    locked = (self._book_idx_arr == bidx) & (self._chapter_nums_arr > cur_chap)
                    if np.any(locked):
                        open_mask &= ~locked

            eligible_mask = in_scope & open_mask
            total_in_scope = int(np.count_nonzero(in_scope))
            unlocked_count = int(np.count_nonzero(eligible_mask))
            held_back_count = total_in_scope - unlocked_count

            sample_indices = np.flatnonzero(in_scope)[:400]
            chunk_map_sample = [
                {
                    "chunk_id": self._chunk_ids[int(idx)],
                    "book_id": self._book_ids_arr[int(idx)],
                    "chapter_number": int(self._chapter_nums_arr[int(idx)]),
                    "open": bool(open_mask[int(idx)]),
                }
                for idx in sample_indices
            ]
            return total_in_scope, unlocked_count, held_back_count, eligible_mask, chunk_map_sample

    def score_top_k_masked(
        self,
        conn: sqlite3.Connection,
        query: str,
        eligible_mask: np.ndarray,
        top_n: int = 48,
        extra_chunk_ids: Sequence[str] = (),
    ) -> tuple[list[tuple[str, float]], dict[str, float], dict[str, int]]:
        """Fast O(N) top-K cosine similarity using np.argpartition over a boolean eligible mask."""
        if eligible_mask.size == 0 or not np.any(eligible_mask):
            return [], {}, {}
        with self._lock:
            db_key = self._conn_db_key(conn)
            if not self._cache_valid or self._cache_db_path != db_key:
                self._load_cache(conn)
            if self._matrix is None or self._matrix.shape[0] == 0:
                return [], {}, {}

            try:
                q_vec = self.embed_query(query)
            except Exception as exc:
                logger.warning(
                    "Query embedding failed (%s); falling back to lexical search: %s",
                    self._model_name,
                    exc,
                )
                return [], {}, {}

            total_rows = self._matrix.shape[0]
            if eligible_mask.shape[0] != total_rows:
                return [], {}, {}
            elig_count = int(np.count_nonzero(eligible_mask))
            if elig_count == 0:
                return [], {}, {}

            if elig_count > total_rows // 2:
                raw_sims = self._matrix @ q_vec
                masked_sims = np.where(eligible_mask, raw_sims, -2.0)
                k = min(top_n, elig_count)
                if k >= total_rows:
                    top_local = np.argsort(-masked_sims)[:k]
                else:
                    cand_idx = np.argpartition(masked_sims, -k)[-k:]
                    top_local = cand_idx[np.argsort(-masked_sims[cand_idx])]

                vec_ranked: list[tuple[str, float]] = []
                vector_scores: dict[str, float] = {}
                vec_rank_map: dict[str, int] = {}
                for rank, idx in enumerate(top_local, start=1):
                    sc = float(max(0.0, masked_sims[int(idx)]))
                    if sc <= 0.0:
                        continue
                    cid = self._chunk_ids[int(idx)]
                    vec_ranked.append((cid, sc))
                    vector_scores[cid] = sc
                    vec_rank_map[cid] = rank

                if extra_chunk_ids:
                    for cid in extra_chunk_ids:
                        if cid in vector_scores:
                            continue
                        ridx = self._id_to_row.get(cid)
                        if ridx is None or not eligible_mask[ridx]:
                            continue
                        sc = float(max(0.0, raw_sims[ridx]))
                        vector_scores[cid] = sc
                        if sc > 0.0:
                            vec_rank_map[cid] = int(np.count_nonzero(masked_sims > raw_sims[ridx])) + 1
                return vec_ranked, vector_scores, vec_rank_map

            # Scoped small subset: gather only eligible rows
            elig_indices = np.flatnonzero(eligible_mask)
            sub_sims = self._matrix[elig_indices] @ q_vec
            k = min(top_n, elig_count)
            if k >= elig_count:
                order = np.argsort(-sub_sims)[:k]
            else:
                cand = np.argpartition(sub_sims, -k)[-k:]
                order = cand[np.argsort(-sub_sims[cand])]

            vec_ranked = []
            vector_scores = {}
            vec_rank_map = {}
            for rank, local_i in enumerate(order, start=1):
                sc = float(max(0.0, sub_sims[int(local_i)]))
                if sc <= 0.0:
                    continue
                global_i = int(elig_indices[int(local_i)])
                cid = self._chunk_ids[global_i]
                vec_ranked.append((cid, sc))
                vector_scores[cid] = sc
                vec_rank_map[cid] = rank

            if extra_chunk_ids:
                for cid in extra_chunk_ids:
                    if cid in vector_scores:
                        continue
                    ridx = self._id_to_row.get(cid)
                    if ridx is None or not eligible_mask[ridx]:
                        continue
                    raw_sc = float(self._matrix[ridx] @ q_vec)
                    sc = max(0.0, raw_sc)
                    vector_scores[cid] = sc
                    if sc > 0.0:
                        vec_rank_map[cid] = int(np.count_nonzero(sub_sims > raw_sc)) + 1
            return vec_ranked, vector_scores, vec_rank_map

    def score_subset(
        self,
        conn: sqlite3.Connection,
        query: str,
        eligible_chunk_ids: Sequence[str],
    ) -> dict[str, float]:
        if not eligible_chunk_ids:
            return {}
        with self._lock:
            db_key = self._conn_db_key(conn)
            if not self._cache_valid or self._cache_db_path != db_key:
                self._load_cache(conn)
            if self._matrix is None or self._matrix.shape[0] == 0:
                return {}

            try:
                q_vec = self.embed_query(query)
            except Exception as exc:
                logger.warning(
                    "Query embedding failed (%s); falling back to lexical search: %s",
                    self._model_name,
                    exc,
                )
                return {}

            total_rows = self._matrix.shape[0]
            row_indices: list[int] = []
            matched_ids: list[str] = []
            for cid in eligible_chunk_ids:
                idx = self._id_to_row.get(cid)
                if idx is not None:
                    row_indices.append(idx)
                    matched_ids.append(cid)

            if not row_indices:
                return {}

            if len(row_indices) > total_rows // 2:
                # Zero-copy full matmul (avoids copying ~96 MB self._matrix on unscoped/wide queries)
                full_sims = self._matrix @ q_vec
                return {matched_ids[i]: float(max(0.0, full_sims[row_indices[i]])) for i in range(len(matched_ids))}

            sub_mat = self._matrix[row_indices]
            sims = sub_mat @ q_vec
            return {matched_ids[i]: float(max(0.0, sims[i])) for i in range(len(matched_ids))}


embedding_engine = EmbeddingEngine()
