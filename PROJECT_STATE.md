# Project State

## Current stage

`PORTFOLIO`

## Current milestone

- ID: groundedvn-stage-2a-pipeline-freeze
- Objective: Freeze Stage 2A selected stack (R0 + A0) before any test authoring
- Owner: Phạm Hoàng Hải
- Branch: main
- Start date: 2026-07-29
- Blueprint path: `docs/blueprints/groundedvn-blueprint.md`
- Blueprint SHA-256: `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- Source commit: pending this pipeline-freeze commit
- Worktree clean: no (pre-freeze)

## Approved scope

- Selected retriever: `R0`
- Selected answer path: `A0`
- R3/A1 measured and not promoted (see ADR 0003/0004)
- 40 documents / 72 approved dev cases; zero test rows

## Entry evidence

- [x] Stage 1 gate approved
- [x] Stage 2A dev selection complete (R0+A0)
- [x] Test split default-deny verified
- [ ] Pipeline-freeze commit recorded
- [ ] 48 test cases sealed (human-only after freeze)

## Required verification (post-freeze human test seal)

```bash
uv run python scripts/verify_dataset.py \
  --suite groundedvn-bilingual-v1 \
  --seal-test \
  --pipeline-freeze-commit <CLEAN_PIPELINE_FREEZE_SHA>
```

## Latest verified results

| Claim | Value | Artifact/ref | Verified date |
|---|---:|---|---|
| Documents | 40 | pack manifest | 2026-07-29 |
| Approved dev cases | 72 | cases.dev.jsonl | 2026-07-29 |
| Selected stack | R0 + A0 | ADR 0003/0004 | 2026-07-29 |
| Pytest | 46 passed | stage-2a/tests.txt | 2026-07-29 |

## Blockers

- After this freeze: human authors/reviews/seals 48 test cases with permitted-diff only.
- Do not run Stage 2B until Stage 2A gate is approved with the exact 2B authorization phrase.

## Handoff

- Creating clean pipeline-freeze commit now.
- No test file present.
