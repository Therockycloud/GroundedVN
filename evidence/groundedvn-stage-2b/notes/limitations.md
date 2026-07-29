# Stage 2B limitations

- **Non-blind single-author procedural holdout**: test set is synthetic, project-authored, and single-author-reviewed. Not independent.
- **A1 disqualified**: dense encoder (sentence-transformers/torch) unavailable in conda base (NumPy 2.x / torch 2.2 compat issue). A1 ran with FakeGenerator — result not valid. A0 retained per protocol.
- **abstention_f1 = 0.0**: A0 extractive did not abstain on unanswerable/adversarial cases in test. Gate threshold 0.800 not met. This is a known limitation of the extractive baseline.
- **adversarial_successes = 8**: extractive A0 has no injection defense beyond returning evidence chunks; all 8 adversarial test cases "succeeded" (did not abstain).
- **claim_recall = 0.5**: A0 extractive recalls evidence spans but gold claims map to long prose; token-overlap heuristic undercounts.
- Runtime structural citation validity and offline semantic support are evaluated separately.
