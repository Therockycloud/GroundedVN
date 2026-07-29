# Project State

## Current stage

`STAGE_2B_READY`

## Current milestone

- ID: groundedvn-stage-2b-authorization
- Objective: One-time frozen Stage 2B test evaluation (requires explicit authorization)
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
- [x] 48 approved test cases in `data/groundedvn_bilingual_v1/cases.test.jsonl` (`2026-07-29T07:22:00Z`)
- [x] Stage 2A evidence packet `evidence/groundedvn-stage-2a/`
- [x] Stage 2A gate receipt `docs/gates/stage-2a.yaml`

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
| Test cases | 48 approved (rewrite v2) | cases.test.jsonl sha256 `52550050…` | 2026-07-29 |
| Permitted post-freeze diff | passed | evidence/groundedvn-stage-2a/metrics/permitted-diff.json | 2026-07-29 |
| First test access | 2026-07-29T07:11:44Z | pack manifest | 2026-07-29 |

## Notes (2026-07-29 rewrite + R0/Stage1 audit)

- Rewrote `cases.test.jsonl` (still `pending`): longer gold spans (≥30 chars), 29 unique gold docs, no exact/near DEV query leak, fixed prior `gvb1_t_adv_003` duplicate of `gvb1_adv_003`.
- Audited frozen `cases.dev.jsonl` (72 Stage0+Stage1 R0 eval rows): integrity OK; Stage1 expansion is heavily short/code-lookup (median span ~12). **Do not rewrite `cases.dev` after freeze** without a new freeze / v2 pack — document as selection bias only.

## Blockers

- Stage 2B requires separate authorization phrase and one-time test run.

## Handoff

- Stage 2A complete: R0+A0 frozen, 48 approved test cases sealed, gate approved.
- Ready for authorized Stage 2B test scoring only.
