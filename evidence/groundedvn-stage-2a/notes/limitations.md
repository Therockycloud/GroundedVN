# Stage 2A limitations

- **Non-blind single-author procedural holdout** — same author reviewed dev and test.
- Test rows were AI-drafted then human-approved; not independent or secret.
- `verify_dataset.py --seal-test` is default-deny; procedural seal pins manifest hashes.
- No test predictions or metrics in Stage 2A.
- R3/A1 measured on dev only, not promoted (ADR 0003/0004).
