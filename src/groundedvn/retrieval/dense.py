"""Dense embedding encoders for Stage 1 retrieval."""

from __future__ import annotations

import hashlib
import struct
from typing import Protocol

import numpy as np


class EmbeddingEncoder(Protocol):
    model_id: str
    model_revision: str
    dimension: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class HashingEmbedder:
    """Deterministic local embedder for tests and offline preflight fallbacks.

    Not a Stage 1 promotion candidate; used only when explicitly configured or
    in unit tests so vendor model downloads are not required for CI.
    """

    def __init__(
        self,
        *,
        dimension: int = 384,
        model_id: str = "groundedvn/hashing-embedder-v1",
        model_revision: str = "1.0.0",
    ) -> None:
        if dimension < 8:
            raise ValueError("dimension must be >= 8")
        self.dimension = dimension
        self.model_id = model_id
        self.model_revision = model_revision

    def _embed_one(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        values: list[float] = []
        seed = digest
        while len(values) < self.dimension:
            seed = hashlib.sha256(seed).digest()
            for i in range(0, len(seed), 4):
                if len(values) >= self.dimension:
                    break
                (raw,) = struct.unpack(">I", seed[i : i + 4])
                values.append((raw / 0xFFFFFFFF) * 2.0 - 1.0)
        arr = np.asarray(values, dtype=np.float32)
        norm = float(np.linalg.norm(arr))
        if norm > 0:
            arr = arr / norm
        return arr.astype(float).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)


class SentenceTransformerEmbedder:
    """sentence-transformers adapter kept outside domain/application imports."""

    def __init__(
        self,
        *,
        model_id: str,
        model_revision: str,
        dimension: int,
        query_format: str = "{query}",
        document_format: str = "{document}",
    ) -> None:
        from sentence_transformers import SentenceTransformer

        self.model_id = model_id
        self.model_revision = model_revision
        self.dimension = dimension
        self.query_format = query_format
        self.document_format = document_format
        self._model = SentenceTransformer(model_id, revision=model_revision)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        formatted = [self.document_format.format(document=t) for t in texts]
        vectors = self._model.encode(formatted, normalize_embeddings=True)
        return [v.astype(float).tolist() for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        formatted = self.query_format.format(query=text)
        vector = self._model.encode([formatted], normalize_embeddings=True)[0]
        return [float(x) for x in vector.tolist()]


def cosine_search(
    query_vector: list[float],
    *,
    chunk_ids: list[str],
    vectors: list[list[float]],
    limit: int,
) -> list[tuple[str, float, int]]:
    """Return (chunk_id, score, rank) by cosine similarity descending."""

    if not vectors:
        return []
    q = np.asarray(query_vector, dtype=np.float32)
    mat = np.asarray(vectors, dtype=np.float32)
    q_norm = float(np.linalg.norm(q))
    if q_norm == 0:
        return []
    doc_norms = np.linalg.norm(mat, axis=1)
    doc_norms = np.where(doc_norms == 0, 1.0, doc_norms)
    scores = (mat @ q) / (doc_norms * q_norm)
    order = np.argsort(-scores)
    out: list[tuple[str, float, int]] = []
    for rank, idx in enumerate(order[:limit], start=1):
        out.append((chunk_ids[int(idx)], float(scores[int(idx)]), rank))
    return out
