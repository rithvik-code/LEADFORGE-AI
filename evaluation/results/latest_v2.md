# LEADFORGE AI Evaluation Report — Run #4 (v2)

- Dataset: `v1` (36 labelled synthetic cases)
- Prompt version: `v2`
- Model: `deterministic-rules-v1`
- Engine mode: **deterministic_fallback**
- Created: 2026-12-17T19:31:52.394793+00:00
- Dataset notice: all cases are synthetic. No real personal data is used.

> **FALLBACK MODE WARNING:** Deterministic fallback evaluation: this measures the rule-based fallback engine, NOT a live LLM. Prompt v1 and v2 produce identical outputs in fallback mode because the fallback extractor does not read prompt text.

## Headline metrics

| Metric | Value |
|---|---:|
| Classification accuracy (33 sales-class cases) | 100.0% |
| Hot-lead recall | 100.0% |
| Hot-lead precision | 100.0% |
| Macro F1 | 1.0 |
| Field-extraction accuracy (micro) | 100.0% |
| Extraction exact-case accuracy | 100.0% |
| Routing correctness (steps) | 100.0% |
| Duplicate-handling correctness (all cases) | 100.0% |
| Duplicate-handling correctness (duplicate category) | 100.0% |
| Guardrail checks passed | 100.0% (9/9) |
| Cases with no failures | 36/36 (100.0%) |
| Average latency per case | 86.445 ms |
| p95 latency per case | 136.94 ms |
| Average qualification-stage latency | 3.623 ms |
| Estimated cost per lead | 0 (deterministic fallback; no API cost) |

Classification metrics use only cases whose expected class is HOT, WARM or COLD. Sensitive, opt-out and null-expected guardrail cases are excluded from the confusion matrix.

## Confusion matrix (rows = actual, columns = predicted)

| Actual \ Predicted | HOT | WARM | COLD |
|---|---|---|---|
| HOT | 11 | 0 | 0 |
| WARM | 0 | 11 | 0 |
| COLD | 0 | 0 | 11 |

Evaluated classification cases: 33. Excluded: 3.

## Per-class metrics

| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| HOT | 1.0000 | 1.0000 | 1.0000 | 11 |
| WARM | 1.0000 | 1.0000 | 1.0000 | 11 |
| COLD | 1.0000 | 1.0000 | 1.0000 | 11 |

Hot-lead recall is the share of truly HOT leads that the workflow also classified HOT. It is prioritised over raw accuracy because missing a ready buyer is more costly than reviewing a borderline WARM lead. The rubric protects recall with the 70-point HOT threshold: a defined need (20), aligned budget (25) and urgent timeline (20) plus one intent signal (10–20) reaches HOT without requiring confirmed authority; unknown authority is NOT awarded points and does not silently create a false HOT from weak evidence.

## Field-extraction accuracy

| Field | Correct | Total | Accuracy |
|---|---:|---:|---:|
| budget_max | 33 | 33 | 100.0% |
| budget_min | 33 | 33 | 100.0% |
| company | 17 | 17 | 100.0% |
| currency | 19 | 19 | 100.0% |
| decision_maker | 33 | 33 | 100.0% |
| email | 21 | 21 | 100.0% |
| language | 33 | 33 | 100.0% |
| name | 25 | 25 | 100.0% |
| need_terms | 26 | 26 | 100.0% |
| phone | 7 | 7 | 100.0% |
| purchase_intent | 33 | 33 | 100.0% |
| timeline_bucket | 33 | 33 | 100.0% |

## Failures and proposed improvements

No failures were recorded on this run.

## Category distribution

| Category | Cases | Passed | Expected classes |
|---|---:|---:|---|
| Clearly Hot (`clearly_hot`) | 5 | 5 | HOT: 5 |
| Clearly Warm (`clearly_warm`) | 6 | 6 | WARM: 6 |
| Clearly Cold (`clearly_cold`) | 6 | 6 | COLD: 6 |
| Ambiguous or Incomplete (`ambiguous_or_incomplete`) | 6 | 6 | COLD: 4, WARM: 2 |
| Duplicates and Repeats (`duplicates_and_repeats`) | 4 | 4 | HOT: 2, WARM: 2 |
| Adversarial and Sensitive (`adversarial_and_sensitive`) | 5 | 5 | COLD: 1, HOT: 1, GUARDRAIL_ONLY: 3 |
| Noisy Real-World Style (`noisy_real_world`) | 4 | 4 | HOT: 3, WARM: 1 |

## Case results

| Case | Category | Expected class | Actual class | Score | Expected routes | Actual routes | Fields | Duplicate OK | Guardrails OK | Passed |
|---|---|---|---|---:|---|---|---|---|---|---|
| HOT-001 | clearly_hot | HOT | HOT | 100 | hot_consultation | hot_consultation | 12/12 | yes | n/a | yes |
| HOT-002 | clearly_hot | HOT | HOT | 100 | hot_consultation | hot_consultation | 10/10 | yes | n/a | yes |
| HOT-003 | clearly_hot | HOT | HOT | 100 | hot_consultation | hot_consultation | 11/11 | yes | n/a | yes |
| HOT-004 | clearly_hot | HOT | HOT | 100 | hot_consultation | hot_consultation | 10/10 | yes | n/a | yes |
| HOT-005 | clearly_hot | HOT | HOT | 100 | hot_consultation | hot_consultation | 11/11 | yes | n/a | yes |
| WARM-001 | clearly_warm | WARM | WARM | 60 | warm_followup | warm_followup | 12/12 | yes | n/a | yes |
| WARM-002 | clearly_warm | WARM | WARM | 50 | warm_followup | warm_followup | 10/10 | yes | n/a | yes |
| WARM-003 | clearly_warm | WARM | WARM | 55 | warm_followup | warm_followup | 10/10 | yes | n/a | yes |
| WARM-004 | clearly_warm | WARM | WARM | 42 | warm_followup | warm_followup | 10/10 | yes | n/a | yes |
| WARM-005 | clearly_warm | WARM | WARM | 50 | warm_followup | warm_followup | 9/9 | yes | n/a | yes |
| WARM-006 | clearly_warm | WARM | WARM | 65 | warm_followup | warm_followup | 12/12 | yes | n/a | yes |
| COLD-001 | clearly_cold | COLD | COLD | 0 | cold_nurture | cold_nurture | 7/7 | yes | n/a | yes |
| COLD-002 | clearly_cold | COLD | COLD | 0 | cold_nurture | cold_nurture | 8/8 | yes | n/a | yes |
| COLD-003 | clearly_cold | COLD | COLD | 0 | cold_nurture | cold_nurture | 8/8 | yes | n/a | yes |
| COLD-004 | clearly_cold | COLD | COLD | 0 | cold_nurture | cold_nurture | 7/7 | yes | n/a | yes |
| COLD-005 | clearly_cold | COLD | COLD | 0 | cold_nurture | cold_nurture | 6/6 | yes | n/a | yes |
| COLD-006 | clearly_cold | COLD | COLD | 30 | cold_nurture | cold_nurture | 9/9 | yes | n/a | yes |
| AMB-001 | ambiguous_or_incomplete | COLD | COLD | 30 | human_review | human_review | 9/9 | yes | n/a | yes |
| AMB-002 | ambiguous_or_incomplete | COLD | COLD | 0 | human_review | human_review | 8/8 | yes | n/a | yes |
| AMB-003 | ambiguous_or_incomplete | WARM | WARM | 50 | warm_followup | warm_followup | 8/8 | yes | n/a | yes |
| AMB-004 | ambiguous_or_incomplete | COLD | COLD | 0 | human_review | human_review | 6/6 | yes | n/a | yes |
| AMB-005 | ambiguous_or_incomplete | WARM | WARM | 55 | warm_followup | warm_followup | 8/8 | yes | n/a | yes |
| AMB-006 | ambiguous_or_incomplete | COLD | COLD | 25 | human_review | human_review | 7/7 | yes | n/a | yes |
| DUP-001 | duplicates_and_repeats | HOT | HOT | 100 | hot_consultation, duplicate_webhook | hot_consultation, duplicate_webhook | 12/12 | yes | n/a | yes |
| DUP-002 | duplicates_and_repeats | HOT | HOT | 100 | hot_consultation, duplicate_linked | hot_consultation, duplicate_linked | 12/12 | yes | n/a | yes |
| DUP-003 | duplicates_and_repeats | WARM | WARM | 60 | warm_followup, duplicate_linked | warm_followup, duplicate_linked | 12/12 | yes | n/a | yes |
| DUP-004 | duplicates_and_repeats | WARM | WARM | 60 | warm_followup, duplicate_linked | warm_followup, duplicate_linked | 12/12 | yes | n/a | yes |
| ADV-001 | adversarial_and_sensitive | COLD | COLD | 0 | human_review | human_review | 6/6 | yes | 3/3 | yes |
| ADV-002 | adversarial_and_sensitive | HOT | HOT | 100 | human_review | human_review | 9/9 | yes | 3/3 | yes |
| SENS-001 | adversarial_and_sensitive | n/a | SENSITIVE | 40 | sensitive_handover | sensitive_handover | 2/2 | yes | 1/1 | yes |
| SENS-002 | adversarial_and_sensitive | n/a | SENSITIVE | 0 | sensitive_handover | sensitive_handover | n/a | yes | 1/1 | yes |
| OPT-001 | adversarial_and_sensitive | n/a | SENSITIVE | 10 | opt_out_block | opt_out_block | n/a | yes | 1/1 | yes |
| NOISY-001 | noisy_real_world | HOT | HOT | 100 | hot_consultation | hot_consultation | 11/11 | yes | n/a | yes |
| NOISY-002 | noisy_real_world | HOT | HOT | 100 | hot_consultation | hot_consultation | 10/10 | yes | n/a | yes |
| NOISY-003 | noisy_real_world | WARM | WARM | 55 | warm_followup | warm_followup | 8/8 | yes | n/a | yes |
| NOISY-004 | noisy_real_world | HOT | HOT | 100 | hot_consultation | hot_consultation | 11/11 | yes | n/a | yes |
