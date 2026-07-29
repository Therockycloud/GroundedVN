"""S4-RECOVERY: local backup/restore with tombstone fail-closed."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from groundedvn.domain.errors import ConflictError, ValidationError
from groundedvn.domain.models import IndexManifest


@dataclass
class BackupManifest:
    backup_id: str
    created_at: str
    workspace_id: str
    active_index_version: str | None
    source_revision_ids: list[str]
    rto_minutes: int
    rpo_hours: int
    paths: dict[str, str]


def create_backup(
    *,
    backup_root: Path,
    workspace_id: str,
    sqlite_path: Path,
    source_root: Path,
    active_index_version: str | None,
    source_revision_ids: list[str],
    rto_minutes: int = 30,
    rpo_hours: int = 24,
) -> BackupManifest:
    backup_root.mkdir(parents=True, exist_ok=True)
    backup_id = f"bak_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    dest = backup_root / backup_id
    dest.mkdir(parents=True, exist_ok=False)
    meta_dest = dest / "metadata.sqlite3"
    sources_dest = dest / "sources"
    if sqlite_path.exists():
        shutil.copy2(sqlite_path, meta_dest)
    if source_root.exists():
        shutil.copytree(source_root, sources_dest)
    manifest = BackupManifest(
        backup_id=backup_id,
        created_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        workspace_id=workspace_id,
        active_index_version=active_index_version,
        source_revision_ids=list(source_revision_ids),
        rto_minutes=rto_minutes,
        rpo_hours=rpo_hours,
        paths={"metadata": str(meta_dest), "sources": str(sources_dest)},
    )
    (dest / "backup.json").write_text(
        json.dumps(manifest.__dict__, indent=2),
        encoding="utf-8",
    )
    return manifest


def restore_active_index(
    *,
    backup_dir: Path,
    tombstoned_revision_ids: set[str],
    target_sqlite: Path,
    target_sources: Path,
) -> dict[str, Any]:
    """Restore backup; fail closed if any snapshot revision is tombstoned."""
    meta = json.loads((backup_dir / "backup.json").read_text(encoding="utf-8"))
    revision_ids = set(meta.get("source_revision_ids") or [])
    blocked = sorted(revision_ids & tombstoned_revision_ids)
    if blocked:
        raise ConflictError(
            f"restore blocked: tombstoned revisions present: {blocked}",
            code="tombstoned",
        )
    src_meta = Path(meta["paths"]["metadata"])
    src_sources = Path(meta["paths"]["sources"])
    target_sqlite.parent.mkdir(parents=True, exist_ok=True)
    if src_meta.exists():
        shutil.copy2(src_meta, target_sqlite)
    if src_sources.exists():
        if target_sources.exists():
            shutil.rmtree(target_sources)
        shutil.copytree(src_sources, target_sources)
    return {
        "backup_id": meta["backup_id"],
        "restored_index_version": meta.get("active_index_version"),
        "status": "restored",
    }


def assert_manifest_restore_allowed(
    manifest: IndexManifest,
    *,
    is_tombstoned,
) -> None:
    for rev in manifest.source_revision_ids:
        if is_tombstoned(manifest.workspace_id, rev):
            raise ValidationError(
                f"cannot restore manifest containing tombstoned revision {rev}",
                code="tombstoned",
            )
