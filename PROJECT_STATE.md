# Project State

## Current stage

`PORTFOLIO`

## Current milestone

- ID: groundedvn-stage-2a-test-review
- Objective: Human bilingual review/approval of 48 pending test cases, then seal
- Owner: Phạm Hoàng Hải
- Branch: main
- Start date: 2026-07-29
- Blueprint path: `docs/blueprints/groundedvn-blueprint.md`
- Blueprint SHA-256: `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- Source commit (pipeline freeze): `b266c9aa3051d85f896608187b83c064520976b0`
- First test access: `2026-07-29T07:11:44Z`

## Approved scope

- System remains frozen at R0 + A0
- Post-freeze edits: test data, manifests, review records, PROJECT_STATE, evidence/gates only

## Entry evidence

- [x] Pipeline-freeze commit `b266c9aa3051d85f896608187b83c064520976b0`
- [x] 48 pending test drafts in `data/groundedvn_bilingual_v1/cases.test.jsonl`
- [ ] Human approve 48 test cases
- [ ] Seal-test / Stage 2A gate receipt

## Required verification (after human approval)

```bash
export UV_PYTHON=/opt/homebrew/Caskroom/miniforge/base/bin/python
# After flipping pending→approved and refreshing manifests:
uv run python scripts/verify_dataset.py \
  --suite groundedvn-bilingual-v1 \
  --seal-test \
  --pipeline-freeze-commit b266c9aa3051d85f896608187b83c064520976b0
```

Note: current `seal-test` stub still expects a human seal workflow update; do not change frozen code until seal verifier is handled via permitted evidence/review process or an explicitly authorized exception.

## Latest verified results

| Claim | Value | Artifact/ref | Verified date |
|---|---:|---|---|
| Pipeline freeze | `b266c9a…` | freeze pin | 2026-07-29 |
| Test drafts | 48 pending (8×6 types) | cases.test.jsonl | 2026-07-29 |
| First test access | 2026-07-29T07:11:44Z | pack manifest | 2026-07-29 |

## Blockers

- Human must review/approve all 48 test rows (set reviewer_id/notes/approved).
- After approval: refresh hashes and complete Stage 2A seal/gate.

## Handoff

- Test drafts ready for review in `cases.test.jsonl`.
- No system code changed after freeze.
