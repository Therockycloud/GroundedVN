# GroundedVN Bilingual Evaluation Pack v1 — Stage 2A Dev

## Summary
Wholly project-authored fictional Harbor Robotics corpus for Vietnamese/English
retrieval and grounded-answer evaluation.

## Contents
- 40 documents (mixed vi/en); Stage 2A expanded distractors + fixtures
- 72 development cases (12 per case_type), all `review_status=approved`
- No test rows in this agent pass (test authoring waits for pipeline freeze)
- Stage 0 pilot snapshot retained under `data/groundedvn_bilingual_v1_pilot/`

## License
CC BY 4.0 for project-authored text.

## Limitations
- Synthetic, single-author-reviewed; not independent bilingual adjudication
- Not real company policy; no private employer material
- Not a substitute for official MIRACL or production Vietnamese coverage

## Intended use
Stage 2A reranker/RAG selection and citation/abstention evaluation on 72
approved development cases only.
