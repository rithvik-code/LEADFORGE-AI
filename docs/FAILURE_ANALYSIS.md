# Failure Analysis

This file is regenerated from actual evaluation outputs by `python -m evaluation.scripts.run_evaluation`.

- Latest run: #4 — prompt `v2`, dataset `v1`, engine `deterministic_fallback`
- Cases: 36; failed cases: 0

> **Fallback mode:** Deterministic fallback evaluation: this measures the rule-based fallback engine, NOT a live LLM. Prompt v1 and v2 produce identical outputs in fallback mode because the fallback extractor does not read prompt text.

## Result of the latest run

No automatic checks failed on the latest run. This is a consistency result, not proof of real-world accuracy.

## Known limitations and next improvements

1. **Synthetic data and circularity in fallback mode.** The labels were written alongside the fallback rules. Use the live LLM mode and an independently labelled holdout set before claiming real accuracy.
2. **Dataset size.** 36 cases cover the required categories, but rare phrasing, multilingual mixtures and long sales cycles are under-represented. Expand to 100+ cases with reviewer-approved labels.
3. **V1 vs V2 comparison.** In deterministic fallback mode both prompts produce identical numbers because the fallback extractor ignores prompt text. Run both versions with a live LLM to measure prompt quality.
4. **Budget and timeline edge cases.** Retainers, milestone payments, equity, taxes and vague urgency phrases need explicit labelled examples and possibly a human review path.
5. **Delivery and external integrations.** Delivery is simulated. A real email or WhatsApp sandbox adapter needs delivery receipts, bounce handling and rate limits.
6. **Confidence calibration.** The confidence formula is deterministic and documented, but it is not statistically calibrated against outcomes yet. Collect human review outcomes and fit calibration curves when real data is available.

## Prompt comparison

Engine mode: **deterministic_fallback**. Deterministic fallback mode is active. The fallback extractor does not read prompt text, so V1 and V2 produce identical results. Prompt comparison becomes meaningful only after configuring a live LLM. These numbers must not be presented as live LLM performance.

| Prompt | Accuracy | Hot recall | Extraction | Routing | Macro F1 |
|---|---:|---:|---:|---:|---:|
| v1 | 100.0% | 100.0% | 100.0% | 100.0% | 1.0 |
| v2 | 100.0% | 100.0% | 100.0% | 100.0% | 1.0 |
