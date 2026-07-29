#!/usr/bin/env python3
"""S4-RECOVERY CLI — local backup/restore (loopback reference only)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from groundedvn.recovery.backup import create_backup, restore_active_index
from groundedvn.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="GroundedVN local backup/restore")
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--workspace-id", required=True)
    b.add_argument("--sqlite", type=Path, required=True)
    b.add_argument("--sources", type=Path, required=True)
    b.add_argument("--backup-root", type=Path, default=Path("data/local/backups"))
    r = sub.add_parser("restore")
    r.add_argument("--backup-dir", type=Path, required=True)
    r.add_argument("--target-sqlite", type=Path, required=True)
    r.add_argument("--target-sources", type=Path, required=True)
    r.add_argument("--tombstone", action="append", default=[])
    args = parser.parse_args()

    if args.cmd == "backup":
        man = create_backup(
            backup_root=args.backup_root,
            workspace_id=args.workspace_id,
            sqlite_path=args.sqlite,
            source_root=args.sources,
            active_index_version=None,
            source_revision_ids=[],
        )
        print(man.backup_id)
        return 0
    restore_active_index(
        backup_dir=args.backup_dir,
        tombstoned_revision_ids=set(args.tombstone),
        target_sqlite=args.target_sqlite,
        target_sources=args.target_sources,
    )
    print("restored")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
