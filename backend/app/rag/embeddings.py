"""Embedding engine with multilingual fastembed ONNX and deterministic TF-IDF+SVD fallback."""

from __future__ import annotations

import importlib.util
import logging
import sqlite3
import threading
from typing import Sequence

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.preprocessing import normalize

from ..config import settings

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
        self._backend_kind: str | None = None  # "fastembed" | "tfidf_svd"
        self._model_name: str = "uninitialized"
        self._dimension: int = 384
        self._fe_model = None
        self._tfidf: FeatureUnion | None = None
        self._svd: TruncatedSVD | None = None

        # In-memory normalized matrix cache
        self._cache_valid: bool = False
        self._chunk_ids: list[str] = []
        self._id_to_row: dict[str, int] = {}
        self._matrix: np.ndarray | None = None

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def backend_kind(self) -> str:
        return self._backend_kind or "uninitialized"

    def initialize(self, corpus_texts: Sequence[str] | None = None) -> None:
        with self._lock:
            if self._backend_kind is not None:
                return
            if not settings.disable_fastembed:
                if importlib.util.find_spec("fastembed") is None:
                    logger.info(
                        "fastembed not installed; using built-in local TF-IDF + SVD dense vector engine."
                    )
                else:
                    candidates = [
                        settings.embedding_model,
                        "intfloat/multilingual-e5-small",
                        settings.fallback_embedding_model,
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

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self._dimension), dtype=np.float32)
        with self._lock:
            if self._backend_kind is None:
                self.initialize(texts)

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
        if self._backend_kind == "fastembed" and "e5" in self._model_name.lower():
            text = f"query: {text}"
        return self.embed_texts([text])[0]

    def invalidate_cache(self) -> None:
        with self._lock:
            self._cache_valid = False
            self._chunk_ids = []
            self._id_to_row = {}
            self._matrix = None

    # --- persistence of the fitted TF-IDF+SVD model (so restarts don't refit on a huge corpus) ---
    _signature: str | None = None
    FIT_SAMPLE = 6000
    EMBED_BATCH = 2000

    @staticmethod
    def _model_path(conn: sqlite3.Connection):
        from pathlib import Path

        row = conn.execute("PRAGMA database_list").fetchone()
        db_file = Path(row["file"] if row and row["file"] else str(settings.db_path))
        return db_file.with_name(db_file.stem + ".embedder.pkl")

    @staticmethod
    def _meta_sig(conn: sqlite3.Connection) -> str | None:
        try:
            r = conn.execute("SELECT value FROM meta WHERE key = 'embed_signature'").fetchone()
            return r["value"] if r else None
        except sqlite3.OperationalError:
            return None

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

    def ensure_corpus_embeddings(self, conn: sqlite3.Connection, force_reembed: bool = False, progress=None) -> None:
        with self._lock:
            total = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            if not total:
                self.initialize([])
                self.invalidate_cache()
                return

            # Another process (e.g. the import script) refit the model -> reload it
            if self._backend_kind == "tfidf_svd" and not force_reembed:
                sig = self._meta_sig(conn)
                if sig and sig != self._signature:
                    if not self._try_load_persisted(conn):
                        force_reembed = True

            if self._backend_kind is None:
                if settings.disable_fastembed or importlib.util.find_spec("fastembed") is None:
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

            expected_bytes = self._dimension * 4
            if force_reembed:
                ids = [r[0] for r in conn.execute("SELECT id FROM chunks ORDER BY id").fetchall()]
            else:
                ids = [
                    r[0]
                    for r in conn.execute(
                        "SELECT id FROM chunks WHERE embedding IS NULL OR length(embedding) != ?",
                        (expected_bytes,),
                    ).fetchall()
                ]
            if not ids:
                return
            for start in range(0, len(ids), self.EMBED_BATCH):
                batch = ids[start : start + self.EMBED_BATCH]
                marks = ",".join("?" * len(batch))
                rows = conn.execute(f"SELECT id, content FROM chunks WHERE id IN ({marks})", batch).fetchall()
                vecs = self.embed_texts([r["content"] for r in rows])
                conn.executemany(
                    "UPDATE chunks SET embedding = ? WHERE id = ?",
                    [(vecs[i].tobytes(), rows[i]["id"]) for i in range(len(rows))],
                )
                if progress:
                    progress(min(start + len(batch), len(ids)), len(ids))
            self.invalidate_cache()

    def _load_cache(self, conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            "SELECT id, embedding FROM chunks WHERE embedding IS NOT NULL ORDER BY book_id, chapter_number, chunk_index"
        ).fetchall()
        if not rows:
            self._chunk_ids = []
            self._id_to_row = {}
            self._matrix = np.zeros((0, self._dimension), dtype=np.float32)
            self._cache_valid = True
            return

        expected_bytes = self._dimension * 4
        valid_ids: list[str] = []
        vecs: list[np.ndarray] = []
        for r in rows:
            blob = r["embedding"]
            if blob and len(blob) == expected_bytes:
                valid_ids.append(r["id"])
                vecs.append(np.frombuffer(blob, dtype=np.float32))

        if not vecs:
            self._chunk_ids = []
            self._id_to_row = {}
            self._matrix = np.zeros((0, self._dimension), dtype=np.float32)
        else:
            self._chunk_ids = valid_ids
            self._id_to_row = {cid: idx for idx, cid in enumerate(valid_ids)}
            self._matrix = _l2_normalize(np.vstack(vecs))
        self._cache_valid = True

    def score_subset(
        self,
        conn: sqlite3.Connection,
        query: str,
        eligible_chunk_ids: Sequence[str],
    ) -> dict[str, float]:
        if not eligible_chunk_ids:
            return {}
        with self._lock:
            if not self._cache_valid:
                self._load_cache(conn)
            if self._matrix is None or self._matrix.shape[0] == 0:
                return {}

            q_vec = self.embed_query(query)
            row_indices: list[int] = []
            matched_ids: list[str] = []
            for cid in eligible_chunk_ids:
                idx = self._id_to_row.get(cid)
                if idx is not None:
                    row_indices.append(idx)
                    matched_ids.append(cid)

            if not row_indices:
                return {}

            sub_mat = self._matrix[row_indices]
            sims = sub_mat @ q_vec
            return {matched_ids[i]: float(max(0.0, sims[i])) for i in range(len(matched_ids))}


embedding_engine = EmbeddingEngine()
