# Failure Analysis — Prompt v1 (run #1)

- Engine mode: **deterministic_fallback**
- Dataset: `v1` with 36 labelled synthetic cases
- Failure count: **0**

> Deterministic fallback evaluation: this measures the rule-based fallback engine, NOT a live LLM. Prompt v1 and v2 produce identical outputs in fallback mode because the fallback extractor does not read prompt text.

No failures were recorded by the automatic checks on this run.

This does not prove the system is perfect. In fallback mode the same deterministic rules created the labels and the extractor, so the dataset can confirm rule consistency but cannot measure true language-model generalisation. Real-world coverage, ambiguous phrasing and unseen languages remain risks.