# Evaluation methodology (Stage 0)

## Suites

- **Primary:** `groundedvn-bilingual-v1-pilot` — 12 project-authored documents and 36 draft
  cases. Only rows with `review_status=approved` and reviewer metadata are scored.
- **Diagnostic (non-blocking):** `miracl-en-pooled-rerank-v1` — optional English pooled-rerank
  diagnostic. Default Stage 0 path records `diagnostic_unavailable` without downloading the
  full MIRACL corpus. Metrics are limited to nDCG@10 and MRR@10. Recall@100 is forbidden.

## Metrics

- Macro nDCG@10 over directional types (`vi_to_vi`, `en_to_en`, `vi_to_en`, `en_to_vi`)
- MRR@10, evidence/document Recall@10, Hit Rate@10 (diagnostic)
- Unanswerable and adversarial slices are reported separately and never mixed into ranking averages

## Caveats

- AI-drafted cases remain `pending` until a human bilingual reviewer approves them.
- Pending/rejected rows are excluded from manifests used for gates, hashes of scored sets, and metrics.
- MIRACL has no Vietnamese configuration; do not claim official MIRACL-vi results.
- Test-split access is denied by default until Stage 2B authorization.
