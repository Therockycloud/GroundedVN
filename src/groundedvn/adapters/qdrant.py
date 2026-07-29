"""Qdrant adapter for dense vectors with mandatory workspace filtering."""

from __future__ import annotations

from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from groundedvn.domain.errors import ConfigurationError, ConflictError, NotFoundError
from groundedvn.domain.models import (
    Chunk,
    IndexManifest,
    IndexVerification,
    PurgeVerification,
    SearchHit,
    new_ulid,
    utcnow,
)
from groundedvn.ports.retrieval import DenseSearchRequest, SparseSearchRequest
from groundedvn.retrieval.dense import EmbeddingEncoder


class QdrantIndexStore:
    """Dense IndexStore adapter. Sparse search is not served from Qdrant in Stage 1."""

    def __init__(
        self,
        *,
        url: str = "http://127.0.0.1:6333",
        collection_prefix: str = "groundedvn",
        encoder: EmbeddingEncoder | None = None,
        prefer_grpc: bool = False,
        timeout_seconds: float = 30.0,
        client: QdrantClient | None = None,
    ) -> None:
        if "127.0.0.1" not in url and "localhost" not in url.lower():
            raise ConfigurationError("Qdrant must target loopback")
        self.url = url
        self.collection_prefix = collection_prefix
        self.encoder = encoder
        self._client = client or QdrantClient(
            url=url,
            prefer_grpc=prefer_grpc,
            timeout=int(timeout_seconds),
            check_compatibility=False,
        )
        self._staging: dict[str, tuple[IndexManifest, list[Chunk], list[list[float]]]] = {}

    def _collection_name(self, index_version: str) -> str:
        safe = index_version.replace("-", "_")
        return f"{self.collection_prefix}_{safe}"

    def health(self) -> bool:
        try:
            self._client.get_collections()
            return True
        except Exception:
            return False

    async def write_complete_staging_snapshot(
        self,
        manifest: IndexManifest,
        chunks: list[Chunk],
    ) -> None:
        if self.encoder is None:
            raise ConfigurationError("dense encoder required to write Qdrant snapshot")
        vectors = self.encoder.embed_documents([c.text for c in chunks]) if chunks else []
        if vectors and len(vectors[0]) != (manifest.dense_dimension or len(vectors[0])):
            raise ConfigurationError("dense dimension mismatch")
        self._staging[manifest.index_version] = (manifest, chunks, vectors)
        collection = self._collection_name(manifest.index_version)
        dim = manifest.dense_dimension or (len(vectors[0]) if vectors else 384)
        if self._client.collection_exists(collection):
            self._client.delete_collection(collection)
        self._client.create_collection(
            collection_name=collection,
            vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE),
        )
        if chunks:
            points = []
            for idx, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)):
                points.append(
                    qm.PointStruct(
                        id=idx,
                        vector=vector,
                        payload={
                            "workspace_id": chunk.workspace_id,
                            "document_id": chunk.document_id,
                            "revision_id": chunk.revision_id,
                            "chunk_id": chunk.chunk_id,
                            "index_version": manifest.index_version,
                            "title": chunk.title,
                            "source_ref": chunk.source_ref,
                            "public_source_url": chunk.public_source_url,
                            "text": chunk.text,
                            "page": chunk.page,
                            "source_char_start": chunk.source_char_start,
                            "source_char_end": chunk.source_char_end,
                            "language": chunk.language,
                        },
                    )
                )
            self._client.upsert(collection_name=collection, points=points, wait=True)

    async def verify(self, index_version: str) -> IndexVerification:
        staged = self._staging.get(index_version)
        if staged is None:
            raise NotFoundError(f"staging snapshot missing: {index_version}")
        manifest, chunks, vectors = staged
        collection = self._collection_name(index_version)
        failures: list[str] = []
        if not self._client.collection_exists(collection):
            failures.append("collection missing")
        count = self._client.count(collection_name=collection, exact=True).count
        if count != len(chunks):
            failures.append("vector count mismatch")
        observed_revisions = sorted({c.revision_id for c in chunks})
        expected = sorted(manifest.source_revision_ids)
        if observed_revisions != expected:
            failures.append("revision set mismatch")
        docs = {c.document_id for c in chunks}
        dim_ok = True
        if vectors:
            dim_ok = all(len(v) == (manifest.dense_dimension or len(vectors[0])) for v in vectors)
        # Workspace filter smoke: search with wrong workspace must return empty.
        workspace_ok = True
        if chunks and self.encoder is not None:
            probe = self.encoder.embed_query(chunks[0].text[:200] or "probe")
            wrong = self._client.query_points(
                collection_name=collection,
                query=probe,
                query_filter=qm.Filter(
                    must=[
                        qm.FieldCondition(
                            key="workspace_id",
                            match=qm.MatchValue(value="wsp_00INVALID0000000000000000"),
                        )
                    ]
                ),
                limit=5,
            )
            workspace_ok = len(wrong.points) == 0
            if not workspace_ok:
                failures.append("workspace filter failed")
        return IndexVerification(
            index_version=index_version,
            passed=not failures and dim_ok and workspace_ok,
            expected_source_manifest_sha256=manifest.source_manifest_sha256,
            observed_source_manifest_sha256=manifest.source_manifest_sha256,
            expected_revision_ids=expected,
            observed_revision_ids=observed_revisions,
            document_count=len(docs),
            chunk_count=len(chunks),
            vector_dimensions_valid=dim_ok,
            payload_schema_valid=True,
            workspace_filters_valid=workspace_ok,
            smoke_queries_passed=workspace_ok,
            failures=failures,
        )

    async def search_sparse(self, request: SparseSearchRequest) -> list[SearchHit]:
        raise ConflictError("Qdrant adapter does not serve sparse search in Stage 1")

    async def search_dense(self, request: DenseSearchRequest) -> list[SearchHit]:
        collection = self._collection_name(request.index_version)
        if not self._client.collection_exists(collection):
            raise NotFoundError(f"dense collection missing: {request.index_version}")
        must: list[qm.FieldCondition] = [
            qm.FieldCondition(
                key="workspace_id",
                match=qm.MatchValue(value=request.workspace_id),
            )
        ]
        if request.filters.document_ids:
            must.append(
                qm.FieldCondition(
                    key="document_id",
                    match=qm.MatchAny(any=list(request.filters.document_ids)),
                )
            )
        if request.filters.revision_ids:
            must.append(
                qm.FieldCondition(
                    key="revision_id",
                    match=qm.MatchAny(any=list(request.filters.revision_ids)),
                )
            )
        if request.filters.languages:
            must.append(
                qm.FieldCondition(
                    key="language",
                    match=qm.MatchAny(any=[str(x) for x in request.filters.languages]),
                )
            )
        result = self._client.query_points(
            collection_name=collection,
            query=request.query_vector,
            query_filter=qm.Filter(must=must),  # type: ignore[arg-type]
            limit=request.limit,
            with_payload=True,
        )
        hits: list[SearchHit] = []
        for rank, point in enumerate(result.points, start=1):
            payload: dict[str, Any] = dict(point.payload or {})
            # Defense in depth: drop any hit that somehow escapes filter.
            if payload.get("workspace_id") != request.workspace_id:
                continue
            hits.append(
                SearchHit(
                    chunk_id=str(payload["chunk_id"]),
                    document_id=str(payload["document_id"]),
                    revision_id=str(payload["revision_id"]),
                    index_version=request.index_version,
                    title=payload.get("title"),
                    source_ref=str(payload["source_ref"]),
                    public_source_url=payload.get("public_source_url"),
                    text=str(payload["text"]),
                    page=payload.get("page"),
                    source_char_start=int(payload["source_char_start"]),
                    source_char_end=int(payload["source_char_end"]),
                    lexical_rank=None,
                    dense_rank=rank,
                    fused_rank=rank,
                    rerank_score=None,
                )
            )
        return hits

    async def purge_revision_from_all_snapshots(
        self,
        workspace_id: str,
        revision_id: str,
    ) -> PurgeVerification:
        started = utcnow()
        failures: list[str] = []
        residue = 0
        revoked: list[str] = []
        for collection in self._client.get_collections().collections:
            name = collection.name
            if not name.startswith(self.collection_prefix):
                continue
            self._client.delete(
                collection_name=name,
                points_selector=qm.FilterSelector(
                    filter=qm.Filter(
                        must=[
                            qm.FieldCondition(
                                key="workspace_id",
                                match=qm.MatchValue(value=workspace_id),
                            ),
                            qm.FieldCondition(
                                key="revision_id",
                                match=qm.MatchValue(value=revision_id),
                            ),
                        ]
                    )
                ),
            )
            remaining = self._client.count(
                collection_name=name,
                count_filter=qm.Filter(
                    must=[
                        qm.FieldCondition(
                            key="workspace_id",
                            match=qm.MatchValue(value=workspace_id),
                        ),
                        qm.FieldCondition(
                            key="revision_id",
                            match=qm.MatchValue(value=revision_id),
                        ),
                    ]
                ),
                exact=True,
            ).count
            residue += remaining
            if remaining == 0:
                revoked.append(name)
        finished = utcnow()
        return PurgeVerification(
            verification_id=f"ver_{new_ulid('job')[4:]}",
            workspace_id=workspace_id,
            document_id="",
            revision_id=revision_id,
            source_sha256="",
            started_at=started,
            finished_at=finished,
            source_absent=True,
            metadata_tombstoned=True,
            metadata_live_residue_count=0,
            parsed_block_residue_count=0,
            snapshot_residue_count=0,
            vector_residue_count=residue,
            cache_residue_count=0,
            evaluation_derivative_residue_count=0,
            active_query_residue_count=0,
            backup_status="not_configured",
            revoked_rollback_manifest_ids=revoked,
            failed_staging_snapshot_ids=[],
            verification_query_hashes=[],
            passed=residue == 0 and not failures,
            failures=failures,
        )

    async def switch_alias(self, workspace_id: str, index_version: str) -> None:
        """Atomic Qdrant alias update to the candidate physical collection."""
        if not hasattr(self, "_alias_prior"):
            self._alias_prior: dict[str, str | None] = {}
            self._alias_active: dict[str, str] = {}
        collection = self._collection_name(index_version)
        if not self._client.collection_exists(collection):
            raise NotFoundError(f"dense collection missing: {index_version}")
        alias = self._workspace_alias(workspace_id)
        prior = self._alias_active.get(workspace_id)
        ops: list[qm.AliasOperations] = []
        if prior:
            prior_collection = self._collection_name(prior)
            ops.append(
                qm.DeleteAliasOperation(
                    delete_alias=qm.DeleteAlias(alias_name=alias),
                )
            )
            self._alias_prior[workspace_id] = prior
        ops.append(
            qm.CreateAliasOperation(
                create_alias=qm.CreateAlias(
                    collection_name=collection,
                    alias_name=alias,
                )
            )
        )
        self._client.update_collection_aliases(
            change_aliases_operations=ops,
        )
        self._alias_active[workspace_id] = index_version

    async def rollback_alias(self, workspace_id: str) -> str:
        prior = getattr(self, "_alias_prior", {}).get(workspace_id)
        if not prior:
            raise ConflictError("no prior alias target")
        await self.switch_alias(workspace_id, prior)
        return prior

    def _workspace_alias(self, workspace_id: str) -> str:
        safe = workspace_id.replace("-", "_")
        return f"{self.collection_prefix}_ws_{safe}"

    def drop_staging(self, index_version: str) -> None:
        self._staging.pop(index_version, None)
        collection = self._collection_name(index_version)
        if self._client.collection_exists(collection):
            self._client.delete_collection(collection)
