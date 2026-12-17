# LEADFORGE AI Prompt Comparison

- Dataset version: `v1`
- Engine mode: **deterministic_fallback**
- Created: 2026-12-17T20:04:01.258695+00:00

> Deterministic fallback mode is active. The fallback extractor does not read prompt text, so V1 and V2 produce identical results. Prompt comparison becomes meaningful only after configuring a live LLM. These numbers must not be presented as live LLM performance.

| Prompt | Model | Engine | Accuracy | Hot P | Hot R | Warm P | Warm R | Cold P | Cold R | Extraction | Routing | Duplicates | Guardrails | Macro F1 | Avg latency (ms) | Cost/lead |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1 | deterministic-rules-v1 | deterministic_fallback | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 1.0 | 90.428 | 0 (deterministic fallback; no API cost) |

No delta is available because fewer than two prompt versions were run.
