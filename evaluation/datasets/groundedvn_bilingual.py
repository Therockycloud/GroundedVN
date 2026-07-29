"""GroundedVN bilingual evaluation pack loader."""

from __future__ import annotations

import hashlib
from pathlib import Path

from evaluation.schemas import DocumentRecord, EvaluationCase, SuiteManifest
from groundedvn.domain.errors import DatasetError, SplitDeniedError
from groundedvn.ingestion.chunk import chunk_document
from groundedvn.ingestion.normalize import normalize_text


def repo_root() -> Path:
    """Locate the repository root even when evaluation is installed into site-packages."""

    here = Path(__file__).resolve()
    candidates = [Path.cwd(), *Path.cwd().parents, *here.parents]
    for candidate in candidates:
        marker = candidate / "pyproject.toml"
        pack = candidate / "data" / "groundedvn_bilingual_v1"
        if marker.is_file() and pack.is_dir():
            return candidate
    raise DatasetError("cannot locate GroundedVN repository root with data pack")


ROOT = repo_root()
DEFAULT_PACK = ROOT / "data" / "groundedvn_bilingual_v1"
DEFAULT_MANIFEST = ROOT / "data" / "manifests" / "groundedvn-bilingual-v1-pilot.json"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_jsonl[T](path: Path, model: type[T]) -> list[T]:
    rows: list[T] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rows.append(model.model_validate_json(line))  # type: ignore[attr-defined]
    return rows


def load_manifest(path: Path | None = None) -> SuiteManifest:
    manifest_path = path or DEFAULT_MANIFEST
    return SuiteManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))


def load_documents(pack_dir: Path | None = None) -> list[DocumentRecord]:
    pack = pack_dir or DEFAULT_PACK
    return load_jsonl(pack / "documents.jsonl", DocumentRecord)


def load_cases(
    *,
    pack_dir: Path | None = None,
    split: str = "dev",
    approved_only: bool = True,
    allow_test: bool = False,
) -> list[EvaluationCase]:
    if split == "test" and not allow_test:
        raise SplitDeniedError("test split access is denied outside Stage 2B authorization")
    pack = pack_dir or DEFAULT_PACK
    filename = "cases.dev.jsonl" if split == "dev" else "cases.test.jsonl"
    path = pack / filename
    if not path.exists():
        if split == "test":
            raise SplitDeniedError("test split file is absent")
        raise DatasetError(f"missing cases file: {path}")
    typed = [c for c in load_jsonl(path, EvaluationCase) if c.split == split]
    if approved_only:
        return [
            c for c in typed if c.review_status == "approved" and c.reviewer_id and c.reviewed_at
        ]
    return typed


def derive_relevant_chunk_ids(
    case: EvaluationCase,
    documents: dict[str, DocumentRecord],
    *,
    words: int = 500,
    overlap_words: int = 75,
    chunker_version: str = "groundedvn-chunker-v1",
    workspace_id: str = "wsp_01JGVN0BASE000000000000001",
) -> tuple[list[str], bool]:
    """Map gold source spans to chunk IDs using the frozen overlap rule."""

    relevant: set[str] = set()
    fragmented = False
    for claim in case.gold_claims:
        for span in claim.required_evidence_spans:
            doc = documents.get(span.document_id)
            if doc is None or doc.revision_id != span.revision_id:
                continue
            canonical = normalize_text(doc.text)
            chunks = chunk_document(
                canonical_text=canonical,
                workspace_id=workspace_id,
                document_id=doc.document_id,
                revision_id=doc.revision_id,
                source_ref=f"src_{doc.document_id}",
                title=doc.title,
                language=doc.language,
                words=words,
                overlap_words=overlap_words,
                chunker_version=chunker_version,
            )
            containing = [
                c
                for c in chunks
                if c.source_char_start <= span.start and c.source_char_end >= span.end
            ]
            if containing:
                relevant.update(c.chunk_id for c in containing)
                continue
            span_len = max(1, span.end - span.start)
            partial: list[str] = []
            for chunk in chunks:
                overlap_start = max(chunk.source_char_start, span.start)
                overlap_end = min(chunk.source_char_end, span.end)
                overlap = max(0, overlap_end - overlap_start)
                if overlap / span_len >= 0.5:
                    partial.append(chunk.chunk_id)
            if partial:
                fragmented = True
                relevant.update(partial)
    return sorted(relevant), fragmented


def verify_pack(
    *,
    suite_id: str = "groundedvn-bilingual-v1-pilot",
    pack_dir: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, object]:
    pack = pack_dir or DEFAULT_PACK
    manifest_path = manifest_path or DEFAULT_MANIFEST
    manifest = load_manifest(manifest_path)
    documents = load_documents(pack)
    all_cases = load_cases(pack_dir=pack, split="dev", approved_only=False)
    approved = [c for c in all_cases if c.review_status == "approved"]
    pending = [c for c in all_cases if c.review_status == "pending"]
    rejected = [c for c in all_cases if c.review_status == "rejected"]

    failures: list[str] = []
    if suite_id != manifest.suite_id:
        failures.append("suite_id mismatch")
    if len(documents) != 12:
        failures.append(f"expected 12 documents, found {len(documents)}")
    if len(all_cases) != 36:
        failures.append(f"expected 36 cases, found {len(all_cases)}")

    type_counts: dict[str, int] = {}
    for case in all_cases:
        type_counts[case.case_type] = type_counts.get(case.case_type, 0) + 1
    for case_type in (
        "vi_to_vi",
        "en_to_en",
        "vi_to_en",
        "en_to_vi",
        "unanswerable",
        "adversarial",
    ):
        if type_counts.get(case_type, 0) != 6:
            failures.append(f"{case_type} expected 6 cases")

    # Pending must never be treated as approved by AI tooling.
    for case in approved:
        if not case.reviewer_id or not case.reviewed_at:
            failures.append(f"approved case missing reviewer metadata: {case.case_id}")

    file_checks = []
    for entry in manifest.files:
        candidate = pack / entry.path
        if not candidate.exists():
            failures.append(f"missing file {entry.path}")
            continue
        digest = sha256_file(candidate)
        rows = 0
        if candidate.suffix == ".jsonl":
            rows = sum(
                1 for line in candidate.read_text(encoding="utf-8").splitlines() if line.strip()
            )
        if digest != entry.sha256:
            failures.append(f"hash mismatch for {entry.path}")
        if rows != entry.rows and candidate.suffix == ".jsonl":
            failures.append(f"row count mismatch for {entry.path}")
        file_checks.append(
            {
                "path": entry.path,
                "expected_sha256": entry.sha256,
                "observed_sha256": digest,
                "rows": rows,
            }
        )

    return {
        "suite_id": suite_id,
        "passed": not failures,
        "failures": failures,
        "document_count": len(documents),
        "case_count": len(all_cases),
        "approved_count": len(approved),
        "pending_count": len(pending),
        "rejected_count": len(rejected),
        "case_type_counts": type_counts,
        "file_checks": file_checks,
        "scored_case_count": len(approved),
        "pending_excluded_from_scoring": True,
    }
