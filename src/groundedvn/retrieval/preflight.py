"""Resource preflight before model downloads or local service start."""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

STAGE_LIMITS = {
    0: {"min_free_disk_gib": 5.0, "min_ram_gib": 4.0, "unapproved_download_gib": 0.5},
    1: {"min_free_disk_gib": 10.0, "min_ram_gib": 8.0, "unapproved_download_gib": 3.0},
}


@dataclass
class PreflightReport:
    stage: int
    free_disk_gib: float
    total_ram_gib: float | None
    expected_download_bytes: int
    expected_extracted_bytes: int
    model_id: str | None
    model_cache_path: str | None
    within_download_budget: bool
    disk_ok: bool
    ram_ok: bool
    human_approval_required: bool
    reasons: list[str]

    @property
    def passed(self) -> bool:
        return self.disk_ok and self.ram_ok and not self.human_approval_required


def _total_ram_gib() -> float | None:
    mem = os.environ.get("GROUNDEDVN_TOTAL_RAM_GIB")
    if mem:
        return float(mem)
    try:
        import subprocess

        out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()
        return int(out) / (1024**3)
    except Exception:
        pass
    try:
        # Linux
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return kb / (1024**2)
    except Exception:
        pass
    return None


def load_registry_entry(
    registry_path: Path,
    *,
    model_id: str,
) -> dict[str, Any]:
    raw = yaml.safe_load(registry_path.read_text(encoding="utf-8")) or {}
    for entry in raw.get("models", []):
        if entry.get("id") == model_id:
            return dict(entry)
    raise KeyError(f"model not in registry: {model_id}")


def run_preflight(
    *,
    stage: int,
    registry_path: Path,
    model_id: str | None,
    output_path: Path,
    approved_download: bool = False,
) -> PreflightReport:
    limits = STAGE_LIMITS[stage]
    usage = shutil.disk_usage(Path.cwd())
    free_disk_gib = usage.free / (1024**3)
    ram_gib = _total_ram_gib()
    expected_download = 0
    expected_extracted = 0
    cache_path: str | None = None
    reasons: list[str] = []
    if model_id:
        entry = load_registry_entry(registry_path, model_id=model_id)
        expected_download = int(entry.get("downloadBytes", 0))
        expected_extracted = expected_download
        cache_path = str(Path.home() / ".cache" / "huggingface" / "hub")
        if entry.get("revision") in {None, "latest"}:
            reasons.append("mutable model revision is invalid")
    download_gib = expected_download / (1024**3)
    within = download_gib <= float(limits["unapproved_download_gib"])
    human = False
    if model_id and expected_download > 1024**3:
        human = True
        reasons.append("single artifact exceeds 1 GiB")
    if model_id and not within and not approved_download:
        human = True
        reasons.append("cumulative download would exceed stage unapproved budget")
    disk_ok = free_disk_gib >= float(limits["min_free_disk_gib"])
    if not disk_ok:
        reasons.append("insufficient free disk")
    ram_ok = True if ram_gib is None else ram_gib >= float(limits["min_ram_gib"])
    if not ram_ok:
        reasons.append("insufficient RAM")
    report = PreflightReport(
        stage=stage,
        free_disk_gib=round(free_disk_gib, 3),
        total_ram_gib=None if ram_gib is None else round(ram_gib, 3),
        expected_download_bytes=expected_download,
        expected_extracted_bytes=expected_extracted,
        model_id=model_id,
        model_cache_path=cache_path,
        within_download_budget=within or approved_download,
        disk_ok=disk_ok,
        ram_ok=ram_ok,
        human_approval_required=human,
        reasons=reasons,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")
    return report
