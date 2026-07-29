"""Local filesystem source store with purge support."""

from __future__ import annotations

import json
from pathlib import Path

from groundedvn.domain.errors import NotFoundError, ValidationError
from groundedvn.domain.models import SourceRevision


class LocalFileSourceStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "objects").mkdir(exist_ok=True)
        (self.root / "meta").mkdir(exist_ok=True)

    def _object_path(self, revision_id: str) -> Path:
        return self.root / "objects" / f"{revision_id}.bin"

    def _meta_path(self, revision_id: str) -> Path:
        return self.root / "meta" / f"{revision_id}.json"

    async def put_quarantined(self, revision: SourceRevision, content: bytes) -> str:
        if ".." in revision.revision_id or "/" in revision.revision_id:
            raise ValidationError("invalid revision_id path component")
        obj = self._object_path(revision.revision_id)
        meta = self._meta_path(revision.revision_id)
        obj.write_bytes(content)
        meta.write_text(revision.model_dump_json(), encoding="utf-8")
        return revision.revision_id

    async def read(self, revision_id: str) -> bytes:
        path = self._object_path(revision_id)
        if not path.exists():
            raise NotFoundError(f"source revision not found: {revision_id}")
        return path.read_bytes()

    async def delete(self, revision_id: str) -> None:
        obj = self._object_path(revision_id)
        meta = self._meta_path(revision_id)
        if obj.exists():
            obj.unlink()
        if meta.exists():
            meta.unlink()

    async def exists(self, revision_id: str) -> bool:
        return self._object_path(revision_id).exists()

    def list_revision_ids(self) -> list[str]:
        return sorted(p.stem for p in (self.root / "objects").glob("*.bin"))

    def read_meta(self, revision_id: str) -> dict[str, object]:
        path = self._meta_path(revision_id)
        if not path.exists():
            raise NotFoundError(f"source meta not found: {revision_id}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValidationError("source meta must be a JSON object")
        return payload
