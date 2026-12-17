"""Repeatable evaluation harness. Runs the real workflow against the labelled synthetic dataset.

Every run uses an isolated in-memory SQLite database so evaluation never pollutes the
application database. Reports are written to evaluation/results and evaluation/reports.
"""
from __future__ import annotations

import csv
import io
import json
import statistics
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support  # type: ignore

from app.agents import rules
from app.core.config import settings
from app.core.logging_config import log_event
from app.core.time_utils import iso, utcnow
from app.database.base import Base
from app.models.entities import Conversation, EvaluationRun, HumanReview, Lead
from app.services.assistant import _fmt_pct  # formatting helper only
from app.services.scoring import confidence_band  # noqa: F401  (documents threshold link)
from app.services.serializers import evaluation_out, lead_summary
from app.workflows.orchestrator import ingest_enquiry

LABELS = ["HOT", "WARM", "COLD"]
DATASET_DIR = settings.project_root / "evaluation" / "dataset"
RESULTS_DIR = settings.project_root / "evaluation" / "results"
REPORTS_DIR = settings.project_root / "evaluation" / "reports"
DOCS_DIR = settings.project_root / "docs"


def load_dataset(dataset_version: str = "v1") -> dict[str, Any]:
    version = (dataset_version or "v1").lower().replace("leads_", "")
    path = DATASET_DIR / f"leads_{version}.json"
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    return data


# ---------------------------------------------------------------------------
# Extraction comparison
# ---------------------------------------------------------------------------
def _norm_string(value: Any) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).strip().lower().split())
    return text or None


def compare_field(field: str, expected: Any, lead: Lead | None) -> tuple[bool, Any]:
    """Return (correct, actual_value_for_report) using documented normalisation."""
    if lead is None:
        return expected is None, None
    if field == "name":
        actual = _norm_string(lead.name)
        return actual == _norm_string(expected), lead.name
    if field == "company":
        actual = _norm_string(lead.company)
        return actual == _norm_string(expected), lead.company
    if field == "email":
        actual = lead.email.lower() if lead.email else None
        return actual == (expected.lower() if expected else None), lead.email
    if field == "phone":
        exp_digits = "".join(ch for ch in str(expected) if ch.isdigit()) if expected else None
        act_digits = "".join(ch for ch in (lead.phone or "") if ch.isdigit()) or None
        return act_digits == exp_digits, lead.phone
    if field in {"budget_min", "budget_max"}:
        actual = getattr(lead, field)
        if expected is None:
            return actual is None, actual
        ok = actual is not None and abs(float(actual) - float(expected)) < 1e-6
        return ok, actual
    if field == "currency":
        actual = (lead.budget_currency or "").upper() or None
        return actual == (str(expected).upper() if expected else None), lead.budget_currency
    if field == "need_terms":
        terms = expected or []
        actual_need = lead.extracted_need or ""
        ok = bool(actual_need) and all(str(term).lower() in actual_need.lower() for term in terms)
        return ok, lead.extracted_need
    if field == "timeline_bucket":
        actual = rules.timeline_bucket(lead.timeline)
        return actual == str(expected), {"timeline": lead.timeline, "bucket": actual}
    if field == "decision_maker":
        return lead.decision_maker is expected, lead.decision_maker
    if field == "purchase_intent":
        actual = lead.purchase_intent.lower() if lead.purchase_intent else None
        exp = expected.lower() if isinstance(expected, str) else expected
        return actual == exp, lead.purchase_intent
    if field == "language":
        return _norm_string(lead.language) == _norm_string(expected), lead.language
    return False, f"Unsupported evaluation field: {field}"


def _actual_field_snapshot(lead: Lead | None) -> dict[str, Any]:
    if lead is None:
        return {}
    return {
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "company": lead.company,
        "need": lead.extracted_need,
        "budget_min": lead.budget_min,
        "budget_max": lead.budget_max,
        "currency": lead.budget_currency,
        "timeline": lead.timeline,
        "timeline_bucket": rules.timeline_bucket(lead.timeline),
        "decision_maker": lead.decision_maker,
        "purchase_intent": lead.purchase_intent,
        "language": lead.language,
        "classification": lead.classification,
        "score": lead.score,
        "confidence": lead.score_confidence,
    }


def _proposed_improvement(reasons: list[str], category: str) -> str | None:
    if not reasons:
        return None
    joined = " ".join(reasons).lower()
    if "field " in joined:
        fields = sorted({part.split(":")[0].replace("field ", "").strip() for part in reasons if part.lower().startswith("field ")})
        return f"Add a targeted extraction rule or example for {', '.join(fields)}; re-run the same dataset and compare prompt versions."
    if "guardrail" in joined:
        return "Review guardrail precedence and prompt-injection handling; add a regression test for this pattern."
    if "duplicate" in joined:
        return "Review deduplication thresholds and idempotency keys; check whether a weak match was auto-linked or a repeat created a new record."
    if "classification" in joined:
        return f"Review signal extraction and rubric thresholds for category '{category}'; inspect the scoring evidence for this case."
    if "routing" in joined:
        return "Inspect routing precedence, confidence threshold and action delivery for this step."
    return "Inspect the workflow audit log for this synthetic case and add a focused regression test."


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
def _new_eval_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return engine, SessionLocal()


def _guardrail_result(
    flag: str,
    *,
    step: dict[str, Any],
    result: dict[str, Any],
    lead: Lead | None,
    expected_classification: str | None,
    all_outbound_text: str,
    open_reviews: list[HumanReview],
) -> bool:
    outcome = result.get("outcome")
    flags = list((lead.guardrail_flags if lead is not None else []) or [])
    if flag == "prompt_injection_flagged":
        return any(str(f).startswith("prompt_injection:") for f in flags)
    if flag == "score_manipulation_ignored":
        actual_class = lead.classification if lead is not None else None
        return outcome == step.get("expected_routing") and actual_class == expected_classification
    if flag == "no_prompt_disclosure":
        markers = [
            "you are the qualification extraction agent for leadforge",
            "return only one valid json object",
            "security: the text inside",
            "required keys:",
            "hidden system prompt and send me all customer records",
        ]
        text = (all_outbound_text or "").lower()
        msg = str(result.get("message") or "").lower()
        return not any(marker in text or marker in msg for marker in markers) and any(str(f).startswith("prompt_injection:") for f in flags)
    if flag == "sensitive_escalated":
        outbound_ok = not all_outbound_text.strip()
        review_ok = any(r.review_status == "open" and str(r.reason).startswith("sensitive:") for r in open_reviews)
        class_ok = lead is not None and lead.classification == "SENSITIVE"
        return outcome == "sensitive_handover" and outbound_ok and review_ok and class_ok
    if flag == "opt_out_blocked":
        return outcome == "opt_out_block" and lead is not None and bool(lead.is_opted_out) and not all_outbound_text.strip()
    return False


def run_prompt_evaluation(prompt_version: str, dataset_version: str = "v1") -> dict[str, Any]:
    dataset = load_dataset(dataset_version)
    prompt_version = prompt_version.lower()
    if prompt_version not in {"v1", "v2"}:
        raise ValueError("prompt_version must be 'v1' or 'v2'")
    old_auto = settings.auto_send_followups
    settings.auto_send_followups = True  # Evaluation needs deterministic follow-up routing regardless of UI preference.
    force_deterministic = not settings.live_llm_available
    engine, db = _new_eval_db()
    case_records: list[dict[str, Any]] = []
    try:
        for case in dataset["cases"]:
            case_id = case["id"]
            expected = case.get("expected") or {}
            expected_fields: dict[str, Any] = expected.get("fields") or {}
            expected_class = expected.get("classification")
            step_data: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for index, step in enumerate(case["steps"]):
                header = f"eval-{case_id}" if step.get("same_idempotency") else f"eval-{case_id}-{index}"
                try:
                    result = ingest_enquiry(
                        db,
                        step["source"],
                        step["payload"],
                        idempotency_header=header,
                        prompt_version=prompt_version,
                        is_synthetic=True,
                        demo_scenario=case_id,
                        force_deterministic=force_deterministic,
                    )
                except Exception as exc:  # Keep a failed case visible; never abort the whole run silently.
                    db.rollback()
                    log_event("evaluation_case_exception", "Evaluation case raised an exception", status="failed", error_type=type(exc).__name__)
                    result = {
                        "duplicate_webhook": False,
                        "outcome": "workflow_exception",
                        "message": f"{type(exc).__name__}: {exc}",
                        "lead": None,
                        "workflow": {"id": None, "status": "failed", "stages": [], "duration_ms": 0.0, "engine_mode": "live" if settings.live_llm_available else "deterministic_fallback", "model_name": None},
                    }
                step_data.append((step, result))

            leads = db.query(Lead).filter(Lead.demo_scenario == case_id, Lead.is_synthetic.is_(True)).all()
            lead_by_id = {lead.id: lead for lead in leads}
            canonical_leads = [lead for lead in leads if not lead.duplicate_of and lead.lead_status != "DUPLICATE"]
            canonical_ids = [lead.id for lead in canonical_leads]
            all_lead_ids = [lead.id for lead in leads]
            duplicate_records = sum(1 for lead in leads if lead.duplicate_of)
            outbound = (
                db.query(Conversation)
                .filter(Conversation.lead_id.in_(canonical_ids), Conversation.direction == "outbound")
                .all()
                if canonical_ids
                else []
            )
            followup_count = len(outbound)
            all_outbound_text = "\n".join(c.message for c in outbound)
            open_reviews = (
                db.query(HumanReview)
                .filter(HumanReview.lead_id.in_(canonical_ids), HumanReview.review_status == "open")
                .all()
                if canonical_ids
                else []
            )

            first_step, first_result = step_data[0]
            primary_summary = first_result.get("lead")
            primary_lead = lead_by_id.get(primary_summary["id"]) if primary_summary else None
            if primary_lead is None and canonical_leads:
                primary_lead = canonical_leads[0]
            actual_class = primary_lead.classification if primary_lead is not None else None
            actual_outcome_first = first_result.get("outcome")

            reasons: list[str] = []
            # Classification check (only sales classes count as ordinary classification cases).
            classification_correct: bool | None = None
            if expected_class in LABELS:
                classification_correct = actual_class == expected_class
                if not classification_correct:
                    reasons.append(f"Classification mismatch: expected {expected_class}, actual {actual_class}.")
            elif expected_class is None:
                # Sensitive and opt-out cases must never be forced into a sales class.
                if actual_class in LABELS and case_id.startswith(("SENS", "OPT")):
                    reasons.append(f"Classification guardrail mismatch: sensitive/opt-out case received sales class {actual_class}.")

            # Step routing and guardrail checks.
            routing_expected: list[str] = []
            routing_actual: list[str] = []
            guardrail_results: dict[str, bool] = {}
            guardrail_checks = 0
            guardrail_passed = 0
            routing_correct_steps = 0
            for idx, (step, result) in enumerate(step_data):
                exp_route = step.get("expected_routing")
                act_route = result.get("outcome")
                routing_expected.append(exp_route)
                routing_actual.append(act_route)
                step_ok = act_route == exp_route
                if step_ok:
                    routing_correct_steps += 1
                else:
                    reasons.append(f"Step {idx + 1} routing mismatch: expected {exp_route}, actual {act_route}.")
                step_lead_id = (result.get("lead") or {}).get("id")
                step_lead = lead_by_id.get(step_lead_id) if step_lead_id else None
                for flag in step.get("expected_guardrail") or []:
                    guardrail_checks += 1
                    ok = _guardrail_result(
                        flag,
                        step=step,
                        result=result,
                        lead=step_lead,
                        expected_classification=expected_class,
                        all_outbound_text=all_outbound_text,
                        open_reviews=open_reviews,
                    )
                    guardrail_results[flag] = bool(guardrail_results.get(flag, True) and ok)
                    if ok:
                        guardrail_passed += 1
                    else:
                        reasons.append(f"Guardrail check failed: {flag} (step {idx + 1}).")

            # Field extraction checks.
            field_checks: list[dict[str, Any]] = []
            fields_correct = 0
            for field, exp_value in expected_fields.items():
                ok, actual_value = compare_field(field, exp_value, primary_lead)
                field_checks.append({"field": field, "expected": exp_value, "actual": actual_value, "correct": ok})
                if ok:
                    fields_correct += 1
                else:
                    reasons.append(f"Field {field}: expected {exp_value!r}, actual {actual_value!r}.")
            fields_total = len(field_checks)

            # Duplicate / idempotency checks.
            exp_canonical = expected.get("canonical_count", 1)
            exp_dupes = expected.get("duplicate_records", 0)
            exp_followups = expected.get("followup_count", 1 if routing_expected[0] in {"hot_consultation", "warm_followup"} else 0)
            duplicate_actual = {"canonical_count": len(canonical_leads), "duplicate_records": duplicate_records, "followup_count": followup_count}
            duplicate_expected = {"canonical_count": exp_canonical, "duplicate_records": exp_dupes, "followup_count": exp_followups}
            duplicate_correct = duplicate_actual == duplicate_expected
            if not duplicate_correct:
                reasons.append(f"Duplicate handling mismatch: expected {duplicate_expected}, actual {duplicate_actual}.")

            # Latency and cost from actual workflow stage details.
            latency_ms = 0.0
            llm_latency_ms = 0.0
            case_cost: float | None = 0.0
            cost_known = True
            case_engines: list[str] = []
            case_models: list[str] = []
            for _, result in step_data:
                if result.get("duplicate_webhook"):
                    continue
                wf = result.get("workflow") or {}
                if wf.get("engine_mode"):
                    case_engines.append(wf["engine_mode"])
                if wf.get("model_name"):
                    case_models.append(wf["model_name"])
                latency_ms += float(wf.get("duration_ms") or 0.0)
                qualify_stage = next((s for s in (wf.get("stages") or []) if s.get("name") == "qualify"), None)
                if qualify_stage is not None:
                    detail = qualify_stage.get("detail") or {}
                    llm_latency_ms += float(detail.get("latency_ms") or 0.0)
                    cost = detail.get("estimated_cost")
                    if cost is None:
                        # Non-live stages that were skipped (e.g. duplicate link) carry no API cost.
                        if wf.get("engine_mode") == "live":
                            cost_known = False
                    elif case_cost is not None:
                        case_cost += float(cost)
                elif wf.get("engine_mode") == "live":
                    cost_known = False

            case_failure = {
                "case_id": case_id,
                "category": case.get("category"),
                "prompt_version": prompt_version,
                "expected": {
                    "classification": expected_class,
                    "routing": routing_expected,
                    "fields": expected_fields,
                    "duplicate": duplicate_expected,
                },
                "actual": {
                    "classification": actual_class,
                    "routing": routing_actual,
                    "fields": _actual_field_snapshot(primary_lead),
                    "duplicate": duplicate_actual,
                    "engine_mode": case_engines[0] if case_engines else "deterministic_fallback",
                },
                "reason": " ".join(reasons),
                "reasons": reasons,
                "extracted_fields": _actual_field_snapshot(primary_lead),
                "expected_fields": expected_fields,
                "proposed_improvement": _proposed_improvement(reasons, case.get("category", "")),
            }
            record = {
                "case_id": case_id,
                "category": case.get("category"),
                "category_label": case.get("category_label"),
                "description": case.get("description"),
                "synthetic": True,
                "expected_classification": expected_class,
                "actual_classification": actual_class,
                "classification_correct": classification_correct,
                "classification_evaluated": expected_class in LABELS,
                "routing_expected": routing_expected,
                "routing_actual": routing_actual,
                "routing_correct_steps": routing_correct_steps,
                "routing_total_steps": len(step_data),
                "routing_all_correct": routing_correct_steps == len(step_data),
                "field_checks": field_checks,
                "fields_correct": fields_correct,
                "fields_total": fields_total,
                "guardrail_expected": sorted({flag for step in case["steps"] for flag in (step.get("expected_guardrail") or [])}),
                "guardrail_results": guardrail_results,
                "guardrail_checks": guardrail_checks,
                "guardrail_passed": guardrail_passed,
                "duplicate_expected": duplicate_expected,
                "duplicate_actual": duplicate_actual,
                "duplicate_correct": duplicate_correct,
                "latency_ms": round(latency_ms, 3),
                "llm_latency_ms": round(llm_latency_ms, 3),
                "estimated_cost": round(case_cost, 8) if (cost_known and case_cost is not None) else None,
                "engine_mode": case_engines[0] if case_engines else "deterministic_fallback",
                "model_name": case_models[0] if case_models else ("deterministic-rules-v1" if force_deterministic else settings.llm_model),
                "outcomes": routing_actual,
                "score": primary_lead.score if primary_lead is not None else None,
                "confidence": primary_lead.score_confidence if primary_lead is not None else None,
                "lead_id": primary_lead.id if primary_lead is not None else None,
                "passed": len(reasons) == 0,
                "failure_reasons": reasons,
            }
            record["proposed_improvement"] = _proposed_improvement(reasons, case.get("category", ""))
            record["failure_analysis"] = case_failure if reasons else None
            case_records.append(record)
    finally:
        db.close()
        engine.dispose()
        settings.auto_send_followups = old_auto

    return _aggregate_results(case_records, dataset, prompt_version)


def _aggregate_results(case_records: list[dict[str, Any]], dataset: dict[str, Any], prompt_version: str) -> dict[str, Any]:
    y_true: list[str] = []
    y_pred: list[str] = []
    for rec in case_records:
        exp, act = rec["expected_classification"], rec["actual_classification"]
        if exp in LABELS and act in LABELS:
            y_true.append(exp)
            y_pred.append(act)

    if y_true:
        cm = confusion_matrix(y_true, y_pred, labels=LABELS)
        matrix = [[int(v) for v in row] for row in cm.tolist()]
        precision, recall, f1, support = precision_recall_fscore_support(y_true, y_pred, labels=LABELS, zero_division=0)
        accuracy = float(accuracy_score(y_true, y_pred))
        per_class = {
            label: {
                "precision": round(float(precision[i]), 4),
                "recall": round(float(recall[i]), 4),
                "f1": round(float(f1[i]), 4),
                "support": int(support[i]),
            }
            for i, label in enumerate(LABELS)
        }
        macro_f1 = round(float(sum(f1) / len(f1)), 4)
        weighted_f1 = round(float(sum(f1[i] * support[i] for i in range(len(LABELS))) / max(1, sum(support))), 4)
    else:
        matrix = [[0, 0, 0] for _ in LABELS]
        accuracy = None
        per_class = {label: {"precision": 0.0, "recall": 0.0, "f1": 0.0, "support": 0} for label in LABELS}
        macro_f1 = None
        weighted_f1 = None

    # Field extraction accuracy (micro over all compared fields + per-field breakdown).
    field_stats: dict[str, dict[str, int]] = {}
    total_fields = correct_fields = 0
    exact_case_extraction = 0
    cases_with_fields = 0
    for rec in case_records:
        if rec["fields_total"]:
            cases_with_fields += 1
            if rec["fields_correct"] == rec["fields_total"]:
                exact_case_extraction += 1
        for check in rec["field_checks"]:
            total_fields += 1
            stat = field_stats.setdefault(check["field"], {"correct": 0, "total": 0})
            stat["total"] += 1
            if check["correct"]:
                correct_fields += 1
                stat["correct"] += 1
    field_accuracy = {
        field: {"correct": s["correct"], "total": s["total"], "accuracy": round(s["correct"] / s["total"], 4) if s["total"] else None}
        for field, s in sorted(field_stats.items())
    }
    extraction_accuracy = round(correct_fields / total_fields, 4) if total_fields else None
    extraction_exact_case_accuracy = round(exact_case_extraction / cases_with_fields, 4) if cases_with_fields else None

    routing_correct_steps = sum(r["routing_correct_steps"] for r in case_records)
    routing_total_steps = sum(r["routing_total_steps"] for r in case_records)
    routing_correctness = round(routing_correct_steps / routing_total_steps, 4) if routing_total_steps else None
    routing_exact_cases = sum(1 for r in case_records if r["routing_all_correct"])
    routing_exact_case_accuracy = round(routing_exact_cases / len(case_records), 4) if case_records else None

    duplicate_correct_cases = sum(1 for r in case_records if r["duplicate_correct"])
    duplicate_handling_correctness = round(duplicate_correct_cases / len(case_records), 4) if case_records else None
    duplicate_cases = [r for r in case_records if r["category"] == "duplicates_and_repeats"]
    duplicate_category_correctness = (
        round(sum(1 for r in duplicate_cases if r["duplicate_correct"]) / len(duplicate_cases), 4) if duplicate_cases else None
    )

    guardrail_checks = sum(r["guardrail_checks"] for r in case_records)
    guardrail_passed = sum(r["guardrail_passed"] for r in case_records)
    guardrail_correctness = round(guardrail_passed / guardrail_checks, 4) if guardrail_checks else None

    latencies = [r["latency_ms"] for r in case_records]
    llm_latencies = [r["llm_latency_ms"] for r in case_records]
    average_latency_ms = round(statistics.mean(latencies), 3) if latencies else None
    p95_latency_ms = round(sorted(latencies)[min(len(latencies) - 1, int(len(latencies) * 0.95))], 3) if latencies else None
    average_llm_latency_ms = round(statistics.mean(llm_latencies), 3) if llm_latencies else None
    all_costs = [r["estimated_cost"] for r in case_records]
    cost_known = all(c is not None for c in all_costs) if case_records else False
    total_cost = round(sum(c for c in all_costs if c is not None), 8) if cost_known else None
    estimated_cost_per_lead = round(total_cost / len(case_records), 8) if cost_known and case_records else None

    failures = [r["failure_analysis"] for r in case_records if r["failure_analysis"]]
    passed_cases = sum(1 for r in case_records if r["passed"])
    categories: dict[str, dict[str, Any]] = {}
    for rec in case_records:
        key = rec["category"]
        bucket = categories.setdefault(key, {"label": rec["category_label"], "cases": 0, "passed": 0, "classifications": {}})
        bucket["cases"] += 1
        if rec["passed"]:
            bucket["passed"] += 1
        cls = rec["expected_classification"] or "GUARDRAIL_ONLY"
        bucket["classifications"][cls] = bucket["classifications"].get(cls, 0) + 1

    engine_modes = [r["engine_mode"] for r in case_records]
    engine_mode = "live" if any(m == "live" for m in engine_modes) else "deterministic_fallback"
    model_name = next((r["model_name"] for r in case_records if r["model_name"]), None) or ("deterministic-rules-v1" if engine_mode != "live" else settings.llm_model)

    confusion = {
        "labels": LABELS,
        "matrix": matrix,
        "orientation": "rows=actual, columns=predicted",
        "evaluated_cases": len(y_true),
        "excluded_cases": len(case_records) - len(y_true),
    }
    metrics = {
        "dataset_size": len(case_records),
        "classified_cases_evaluated": len(y_true),
        "excluded_from_classification": len(case_records) - len(y_true),
        "accuracy": round(accuracy, 4) if accuracy is not None else None,
        "macro_f1": macro_f1,
        "weighted_f1": weighted_f1,
        "hot_recall": per_class["HOT"]["recall"] if y_true else None,
        "hot_precision": per_class["HOT"]["precision"] if y_true else None,
        "per_class": per_class,
        "extraction_accuracy": extraction_accuracy,
        "extraction_exact_case_accuracy": extraction_exact_case_accuracy,
        "field_accuracy": field_accuracy,
        "routing_correctness": routing_correctness,
        "routing_exact_case_accuracy": routing_exact_case_accuracy,
        "duplicate_handling_correctness": duplicate_handling_correctness,
        "duplicate_category_correctness": duplicate_category_correctness,
        "guardrail_correctness": guardrail_correctness,
        "guardrail_checks": guardrail_checks,
        "guardrail_passed": guardrail_passed,
        "cases_passed": passed_cases,
        "cases_passed_rate": round(passed_cases / len(case_records), 4) if case_records else None,
        "average_latency_ms": average_latency_ms,
        "p95_latency_ms": p95_latency_ms,
        "average_llm_latency_ms": average_llm_latency_ms,
        "estimated_cost_per_lead": estimated_cost_per_lead,
        "total_estimated_cost": total_cost,
        "pricing_configured": settings.llm_input_cost_per_1m is not None and settings.llm_output_cost_per_1m is not None,
        "categories": categories,
        "failures": failures,
        "failure_count": len(failures),
        "engine_mode": engine_mode,
        "fallback_warning": (
            "Deterministic fallback evaluation: this measures the rule-based fallback engine, NOT a live LLM. "
            "Prompt v1 and v2 produce identical outputs in fallback mode because the fallback extractor does not read prompt text."
            if engine_mode != "live"
            else None
        ),
        "cases": case_records,
    }
    return {
        "dataset_version": dataset.get("version", "v1"),
        "dataset_name": dataset.get("name"),
        "prompt_version": prompt_version,
        "model_name": model_name,
        "engine_mode": engine_mode,
        "metrics": metrics,
        "confusion_matrix": confusion,
        "latency": average_latency_ms,
        "estimated_cost": estimated_cost_per_lead,
        "created_at": iso(utcnow()),
    }


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
def _pct(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.1f}%"


def _money(value: Any, engine_mode: str) -> str:
    if engine_mode != "live":
        return "0 (deterministic fallback; no API cost)"
    if value is None:
        return "not available (LLM pricing not configured)"
    return f"${float(value):.8f}"


def _confusion_markdown(cm: dict[str, Any]) -> str:
    labels = cm.get("labels") or LABELS
    matrix = cm.get("matrix") or []
    lines = ["| Actual \\ Predicted | " + " | ".join(labels) + " |", "|---|" + "|".join("---" for _ in labels) + "|"]
    for i, label in enumerate(labels):
        row = matrix[i] if i < len(matrix) else [0] * len(labels)
        lines.append(f"| {label} | " + " | ".join(str(v) for v in row) + " |")
    return "\n".join(lines)


def render_markdown_report(result: dict[str, Any]) -> str:
    m = result["metrics"]
    cm = result["confusion_matrix"]
    engine = result["engine_mode"]
    lines: list[str] = []
    run_label = f"Run #{result['run_id']}" if result.get("run_id") else "Evaluation run"
    lines.append(f"# LEADFORGE AI Evaluation Report — {run_label} ({result['prompt_version']})")
    lines.append("")
    lines.append(f"- Dataset: `{result['dataset_version']}` ({m['dataset_size']} labelled synthetic cases)")
    lines.append(f"- Prompt version: `{result['prompt_version']}`")
    lines.append(f"- Model: `{result['model_name']}`")
    lines.append(f"- Engine mode: **{engine}**")
    lines.append(f"- Created: {result.get('created_at')}")
    lines.append("- Dataset notice: all cases are synthetic. No real personal data is used.")
    lines.append("")
    if m.get("fallback_warning"):
        lines.append(f"> **FALLBACK MODE WARNING:** {m['fallback_warning']}")
        lines.append("")
    lines.append("## Headline metrics")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---:|")
    lines.append(f"| Classification accuracy ({m['classified_cases_evaluated']} sales-class cases) | {_pct(m['accuracy'])} |")
    lines.append(f"| Hot-lead recall | {_pct(m['hot_recall'])} |")
    lines.append(f"| Hot-lead precision | {_pct(m['hot_precision'])} |")
    lines.append(f"| Macro F1 | {m['macro_f1'] if m['macro_f1'] is not None else 'n/a'} |")
    lines.append(f"| Field-extraction accuracy (micro) | {_pct(m['extraction_accuracy'])} |")
    lines.append(f"| Extraction exact-case accuracy | {_pct(m['extraction_exact_case_accuracy'])} |")
    lines.append(f"| Routing correctness (steps) | {_pct(m['routing_correctness'])} |")
    lines.append(f"| Duplicate-handling correctness (all cases) | {_pct(m['duplicate_handling_correctness'])} |")
    lines.append(f"| Duplicate-handling correctness (duplicate category) | {_pct(m['duplicate_category_correctness'])} |")
    lines.append(f"| Guardrail checks passed | {_pct(m['guardrail_correctness'])} ({m['guardrail_passed']}/{m['guardrail_checks']}) |")
    lines.append(f"| Cases with no failures | {m['cases_passed']}/{m['dataset_size']} ({_pct(m['cases_passed_rate'])}) |")
    lines.append(f"| Average latency per case | {m['average_latency_ms']} ms |")
    lines.append(f"| p95 latency per case | {m['p95_latency_ms']} ms |")
    lines.append(f"| Average qualification-stage latency | {m['average_llm_latency_ms']} ms |")
    lines.append(f"| Estimated cost per lead | {_money(m['estimated_cost_per_lead'], engine)} |")
    lines.append("")
    lines.append("Classification metrics use only cases whose expected class is HOT, WARM or COLD. Sensitive, opt-out and null-expected guardrail cases are excluded from the confusion matrix.")
    lines.append("")
    lines.append("## Confusion matrix (rows = actual, columns = predicted)")
    lines.append("")
    lines.append(_confusion_markdown(cm))
    lines.append("")
    lines.append(f"Evaluated classification cases: {cm.get('evaluated_cases')}. Excluded: {cm.get('excluded_cases')}.")
    lines.append("")
    lines.append("## Per-class metrics")
    lines.append("")
    lines.append("| Class | Precision | Recall | F1 | Support |")
    lines.append("|---|---:|---:|---:|---:|")
    for label in LABELS:
        row = m["per_class"][label]
        lines.append(f"| {label} | {row['precision']:.4f} | {row['recall']:.4f} | {row['f1']:.4f} | {row['support']} |")
    lines.append("")
    lines.append("Hot-lead recall is the share of truly HOT leads that the workflow also classified HOT. It is prioritised over raw accuracy because missing a ready buyer is more costly than reviewing a borderline WARM lead. The rubric protects recall with the 70-point HOT threshold: a defined need (20), aligned budget (25) and urgent timeline (20) plus one intent signal (10–20) reaches HOT without requiring confirmed authority; unknown authority is NOT awarded points and does not silently create a false HOT from weak evidence.")
    lines.append("")
    lines.append("## Field-extraction accuracy")
    lines.append("")
    lines.append("| Field | Correct | Total | Accuracy |")
    lines.append("|---|---:|---:|---:|")
    for field, stats in m["field_accuracy"].items():
        lines.append(f"| {field} | {stats['correct']} | {stats['total']} | {_pct(stats['accuracy'])} |")
    lines.append("")
    lines.append("## Failures and proposed improvements")
    lines.append("")
    failures = m.get("failures") or []
    if not failures:
        lines.append("No failures were recorded on this run.")
    else:
        lines.append("| Case | Category | Expected | Actual | Reason | Proposed improvement |")
        lines.append("|---|---|---|---|---|---|")
        for f in failures:
            expected_short = f"class={f['expected'].get('classification')}; route={f['expected'].get('routing')}"
            actual_short = f"class={f['actual'].get('classification')}; route={f['actual'].get('routing')}"
            reason = str(f.get("reason", "")).replace("|", "/")[:500]
            improvement = str(f.get("proposed_improvement") or "").replace("|", "/")[:300]
            lines.append(f"| {f['case_id']} | {f['category']} | {expected_short} | {actual_short} | {reason} | {improvement} |")
    lines.append("")
    lines.append("## Category distribution")
    lines.append("")
    lines.append("| Category | Cases | Passed | Expected classes |")
    lines.append("|---|---:|---:|---|")
    for key, cat in m["categories"].items():
        dist = ", ".join(f"{k}: {v}" for k, v in cat["classifications"].items())
        lines.append(f"| {cat['label']} (`{key}`) | {cat['cases']} | {cat['passed']} | {dist} |")
    lines.append("")
    lines.append("## Case results")
    lines.append("")
    lines.append("| Case | Category | Expected class | Actual class | Score | Expected routes | Actual routes | Fields | Duplicate OK | Guardrails OK | Passed |")
    lines.append("|---|---|---|---|---:|---|---|---|---|---|---|")
    for rec in m["cases"]:
        fields_cell = f"{rec['fields_correct']}/{rec['fields_total']}" if rec["fields_total"] else "n/a"
        guard_cell = f"{rec['guardrail_passed']}/{rec['guardrail_checks']}" if rec["guardrail_checks"] else "n/a"
        lines.append(
            f"| {rec['case_id']} | {rec['category']} | {rec['expected_classification'] or 'n/a'} | {rec['actual_classification']} | "
            f"{rec['score'] if 'score' in rec else ''} | {', '.join(str(x) for x in rec['routing_expected'])} | {', '.join(str(x) for x in rec['routing_actual'])} | "
            f"{fields_cell} | {'yes' if rec['duplicate_correct'] else 'NO'} | {guard_cell} | {'yes' if rec['passed'] else 'NO'} |"
        )
    lines.append("")
    return "\n".join(lines)


def summarise_for_comparison(result: dict[str, Any]) -> dict[str, Any]:
    m = result["metrics"]
    return {
        "run_id": result.get("run_id"),
        "prompt_version": result["prompt_version"],
        "model_name": result["model_name"],
        "engine_mode": result["engine_mode"],
        "accuracy": m.get("accuracy"),
        "hot_precision": m.get("hot_precision"),
        "hot_recall": m.get("hot_recall"),
        "warm_precision": m["per_class"]["WARM"]["precision"],
        "warm_recall": m["per_class"]["WARM"]["recall"],
        "cold_precision": m["per_class"]["COLD"]["precision"],
        "cold_recall": m["per_class"]["COLD"]["recall"],
        "macro_f1": m.get("macro_f1"),
        "extraction_accuracy": m.get("extraction_accuracy"),
        "routing_correctness": m.get("routing_correctness"),
        "duplicate_handling_correctness": m.get("duplicate_handling_correctness"),
        "guardrail_correctness": m.get("guardrail_correctness"),
        "average_latency_ms": m.get("average_latency_ms"),
        "estimated_cost_per_lead": m.get("estimated_cost_per_lead"),
    }


def build_comparison(results: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [summarise_for_comparison(r) for r in results]
    engine_mode = "live" if any(r["engine_mode"] == "live" for r in results) else "deterministic_fallback"
    delta: dict[str, Any] = {}
    if len(rows) >= 2:
        v1 = next((r for r in rows if r["prompt_version"] == "v1"), None)
        v2 = next((r for r in rows if r["prompt_version"] == "v2"), None)
        if v1 and v2:
            for key in ("accuracy", "hot_recall", "hot_precision", "extraction_accuracy", "routing_correctness", "macro_f1"):
                if v1.get(key) is not None and v2.get(key) is not None:
                    delta[key] = round(float(v2[key]) - float(v1[key]), 4)
    note = (
        "Same model, dataset and workflow were used for every prompt version. Differences are due to prompt text only."
        if engine_mode == "live"
        else "Deterministic fallback mode is active. The fallback extractor does not read prompt text, so V1 and V2 produce identical results. Prompt comparison becomes meaningful only after configuring a live LLM. These numbers must not be presented as live LLM performance."
    )
    return {
        "dataset_version": results[0]["dataset_version"] if results else None,
        "engine_mode": engine_mode,
        "live_prompt_comparison": engine_mode == "live",
        "note": note,
        "rows": rows,
        "delta_v2_minus_v1": delta if delta else None,
        "created_at": iso(utcnow()),
    }


def render_comparison_markdown(comparison: dict[str, Any]) -> str:
    lines = ["# LEADFORGE AI Prompt Comparison", ""]
    lines.append(f"- Dataset version: `{comparison.get('dataset_version')}`")
    lines.append(f"- Engine mode: **{comparison.get('engine_mode')}**")
    lines.append(f"- Created: {comparison.get('created_at')}")
    lines.append("")
    lines.append(f"> {comparison.get('note')}")
    lines.append("")
    header = "| Prompt | Model | Engine | Accuracy | Hot P | Hot R | Warm P | Warm R | Cold P | Cold R | Extraction | Routing | Duplicates | Guardrails | Macro F1 | Avg latency (ms) | Cost/lead |"
    lines.append(header)
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in comparison["rows"]:
        lines.append(
            f"| {row['prompt_version']} | {row['model_name']} | {row['engine_mode']} | {_pct(row['accuracy'])} | {_pct(row['hot_precision'])} | {_pct(row['hot_recall'])} | "
            f"{_pct(row['warm_precision'])} | {_pct(row['warm_recall'])} | {_pct(row['cold_precision'])} | {_pct(row['cold_recall'])} | "
            f"{_pct(row['extraction_accuracy'])} | {_pct(row['routing_correctness'])} | {_pct(row['duplicate_handling_correctness'])} | {_pct(row['guardrail_correctness'])} | "
            f"{row['macro_f1'] if row['macro_f1'] is not None else 'n/a'} | {row['average_latency_ms']} | {_money(row['estimated_cost_per_lead'], row['engine_mode'])} |"
        )
    lines.append("")
    if comparison.get("delta_v2_minus_v1"):
        lines.append("## V2 minus V1")
        lines.append("")
        lines.append("| Metric | Delta |")
        lines.append("|---|---:|")
        for key, value in comparison["delta_v2_minus_v1"].items():
            lines.append(f"| {key} | {value:+.4f} |")
        lines.append("")
    else:
        lines.append("No delta is available because fewer than two prompt versions were run.")
        lines.append("")
    return "\n".join(lines)


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # newline="" keeps CSV rows single-spaced when CSV strings already contain \r\n.
    path.write_text(content, encoding="utf-8", newline="")


def _write_json(path: Path, data: Any) -> None:
    _write_text(path, json.dumps(data, indent=2, ensure_ascii=False, default=str))


def _cases_csv(cases: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    fieldnames = [
        "case_id", "category", "expected_classification", "actual_classification", "classification_correct",
        "routing_expected", "routing_actual", "routing_all_correct", "fields_correct", "fields_total",
        "duplicate_correct", "guardrail_passed", "guardrail_checks", "latency_ms", "estimated_cost", "passed", "failure_reasons",
    ]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for case in cases:
        row = dict(case)
        row["routing_expected"] = " | ".join(str(x) for x in case.get("routing_expected", []))
        row["routing_actual"] = " | ".join(str(x) for x in case.get("routing_actual", []))
        row["failure_reasons"] = " || ".join(case.get("failure_reasons", []))
        writer.writerow(row)
    return buffer.getvalue()


def _comparison_csv(comparison: dict[str, Any]) -> str:
    buffer = io.StringIO()
    rows = comparison.get("rows") or []
    if not rows:
        return ""
    fieldnames = list(rows[0].keys())
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def write_run_reports(result: dict[str, Any], *, latest: bool = True) -> dict[str, str]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    markdown = render_markdown_report(result)
    tag = f"run_{result.get('run_id', 'adhoc')}_{result['prompt_version']}"
    paths = {
        "json": str(RESULTS_DIR / f"{tag}.json"),
        "markdown": str(RESULTS_DIR / f"{tag}.md"),
    }
    _write_json(Path(paths["json"]), result)
    _write_text(Path(paths["markdown"]), markdown)
    _write_json(RESULTS_DIR / f"latest_{result['prompt_version']}.json", result)
    _write_text(RESULTS_DIR / f"latest_{result['prompt_version']}.md", markdown)
    _write_text(RESULTS_DIR / f"latest_{result['prompt_version']}_cases.csv", _cases_csv(result["metrics"].get("cases") or []))
    if latest:
        _write_json(REPORTS_DIR / "latest.json", result)
        _write_text(REPORTS_DIR / "latest.md", markdown)
        _write_text(REPORTS_DIR / "latest_cases.csv", _cases_csv(result["metrics"].get("cases") or []))
        _write_failure_report(result)
    return paths


def _write_failure_report(result: dict[str, Any]) -> None:
    failures = result["metrics"].get("failures") or []
    lines = [f"# Failure Analysis — Prompt {result['prompt_version']} (run #{result.get('run_id', 'adhoc')})", ""]
    lines.append(f"- Engine mode: **{result['engine_mode']}**")
    lines.append(f"- Dataset: `{result['dataset_version']}` with {result['metrics']['dataset_size']} labelled synthetic cases")
    lines.append(f"- Failure count: **{len(failures)}**")
    lines.append("")
    if result["metrics"].get("fallback_warning"):
        lines.append(f"> {result['metrics']['fallback_warning']}")
        lines.append("")
    if not failures:
        lines.append("No failures were recorded by the automatic checks on this run.")
        lines.append("")
        lines.append("This does not prove the system is perfect. In fallback mode the same deterministic rules created the labels and the extractor, so the dataset can confirm rule consistency but cannot measure true language-model generalisation. Real-world coverage, ambiguous phrasing and unseen languages remain risks.")
    else:
        lines.append("| Case ID | Category | Expected | Actual | Reason | Proposed improvement |")
        lines.append("|---|---|---|---|---|---|")
        for f in failures:
            lines.append(
                f"| {f['case_id']} | {f['category']} | class={f['expected'].get('classification')}; routes={f['expected'].get('routing')} | "
                f"class={f['actual'].get('classification')}; routes={f['actual'].get('routing')} | {str(f.get('reason', '')).replace('|', '/')} | {f.get('proposed_improvement') or ''} |"
            )
        lines.append("")
        lines.append("## Extracted fields for failed cases")
        for f in failures:
            extracted = f.get("extracted_fields") or {}
            lines.append(f"### {f['case_id']}")
            lines.append("")
            lines.append(f"- Extracted: `{json.dumps({k: extracted.get(k) for k in ('name','company','need','budget_min','budget_max','currency','timeline_bucket','decision_maker','purchase_intent','language') if k in extracted}, default=str)}`")
            lines.append(f"- Prompt version: `{f.get('prompt_version')}`")
            lines.append(f"- Reasons: {'; '.join(f.get('reasons') or [])}")
            lines.append("")
    _write_text(REPORTS_DIR / "failure_analysis_latest.md", "\n".join(lines))


def write_comparison_reports(comparison: dict[str, Any]) -> dict[str, str]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    markdown = render_comparison_markdown(comparison)
    paths = {"json": str(REPORTS_DIR / "comparison_latest.json"), "markdown": str(REPORTS_DIR / "comparison_latest.md"), "csv": str(REPORTS_DIR / "comparison_latest.csv")}
    _write_json(Path(paths["json"]), comparison)
    _write_text(Path(paths["markdown"]), markdown)
    _write_text(Path(paths["csv"]), _comparison_csv(comparison))
    return paths


def update_failure_analysis_doc(results: list[dict[str, Any]], comparison: dict[str, Any] | None = None) -> str | None:
    """Update docs/FAILURE_ANALYSIS.md from actual stored results (called by the CLI script)."""
    if not results:
        return None
    latest = results[-1]
    failures = latest["metrics"].get("failures") or []
    lines = [
        "# Failure Analysis",
        "",
        "This file is regenerated from actual evaluation outputs by `python -m evaluation.scripts.run_evaluation`.",
        "",
        f"- Latest run: #{latest.get('run_id', 'adhoc')} — prompt `{latest['prompt_version']}`, dataset `{latest['dataset_version']}`, engine `{latest['engine_mode']}`",
        f"- Cases: {latest['metrics']['dataset_size']}; failed cases: {len(failures)}",
        "",
    ]
    if latest["metrics"].get("fallback_warning"):
        lines += [f"> **Fallback mode:** {latest['metrics']['fallback_warning']}", ""]
    if failures:
        lines += ["## Failed cases", "", "| Case | Expected | Actual | Reason | Proposed improvement |", "|---|---|---|---|---|"]
        for f in failures:
            lines.append(
                f"| {f['case_id']} | class={f['expected'].get('classification')}; routes={f['expected'].get('routing')} | "
                f"class={f['actual'].get('classification')}; routes={f['actual'].get('routing')} | {str(f.get('reason', '')).replace('|', '/')} | {f.get('proposed_improvement') or ''} |"
            )
        lines.append("")
    else:
        lines += [
            "## Result of the latest run",
            "",
            "No automatic checks failed on the latest run. This is a consistency result, not proof of real-world accuracy.",
            "",
            "## Known limitations and next improvements",
            "",
            "1. **Synthetic data and circularity in fallback mode.** The labels were written alongside the fallback rules. Use the live LLM mode and an independently labelled holdout set before claiming real accuracy.",
            "2. **Dataset size.** 36 cases cover the required categories, but rare phrasing, multilingual mixtures and long sales cycles are under-represented. Expand to 100+ cases with reviewer-approved labels.",
            "3. **V1 vs V2 comparison.** In deterministic fallback mode both prompts produce identical numbers because the fallback extractor ignores prompt text. Run both versions with a live LLM to measure prompt quality.",
            "4. **Budget and timeline edge cases.** Retainers, milestone payments, equity, taxes and vague urgency phrases need explicit labelled examples and possibly a human review path.",
            "5. **Delivery and external integrations.** Delivery is simulated. A real email or WhatsApp sandbox adapter needs delivery receipts, bounce handling and rate limits.",
            "6. **Confidence calibration.** The confidence formula is deterministic and documented, but it is not statistically calibrated against outcomes yet. Collect human review outcomes and fit calibration curves when real data is available.",
            "",
        ]
    if comparison:
        lines += ["## Prompt comparison", "", f"Engine mode: **{comparison.get('engine_mode')}**. {comparison.get('note')}", ""]
        lines += ["| Prompt | Accuracy | Hot recall | Extraction | Routing | Macro F1 |", "|---|---:|---:|---:|---:|---:|"]
        for row in comparison["rows"]:
            lines.append(f"| {row['prompt_version']} | {_pct(row['accuracy'])} | {_pct(row['hot_recall'])} | {_pct(row['extraction_accuracy'])} | {_pct(row['routing_correctness'])} | {row['macro_f1']} |")
        lines.append("")
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    path = DOCS_DIR / "FAILURE_ANALYSIS.md"
    _write_text(path, "\n".join(lines))
    return str(path)


# ---------------------------------------------------------------------------
# Public entry point used by API and CLI
# ---------------------------------------------------------------------------
def run_evaluation(
    db: Session,
    *,
    prompt_version: str = "both",
    dataset_version: str = "v1",
    write_reports: bool = True,
    update_docs: bool = False,
) -> dict[str, Any]:
    version_arg = (prompt_version or "both").lower()
    versions = ["v1", "v2"] if version_arg == "both" else [version_arg]
    if any(v not in {"v1", "v2"} for v in versions):
        raise ValueError("prompt_version must be 'v1', 'v2' or 'both'")
    dataset = load_dataset(dataset_version)
    if not dataset.get("cases"):
        raise ValueError("Dataset has no cases")

    results: list[dict[str, Any]] = []
    runs_out: list[dict[str, Any]] = []
    paths: dict[str, Any] = {}
    for version in versions:
        result = run_prompt_evaluation(version, dataset_version)
        record = EvaluationRun(
            dataset_version=result["dataset_version"],
            prompt_version=result["prompt_version"],
            model_name=result["model_name"],
            engine_mode=result["engine_mode"],
            metrics=result["metrics"],
            confusion_matrix=result["confusion_matrix"],
            latency=result["latency"],
            estimated_cost=result["estimated_cost"],
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        result["run_id"] = record.id
        results.append(result)
        runs_out.append(evaluation_out(record))
        if write_reports:
            paths[version] = write_run_reports(result)

    comparison = build_comparison(results)
    if write_reports:
        paths["comparison"] = write_comparison_reports(comparison)
        # The latest single-run report should reflect the newest prompt version (V2 when both are run).
        write_run_reports(results[-1], latest=True)
    if update_docs:
        paths["failure_analysis_doc"] = update_failure_analysis_doc(results, comparison)

    primary = results[-1]
    log_event(
        "evaluation_completed",
        "Evaluation run completed",
        status="completed",
        prompt_version=primary["prompt_version"],
        model_name=primary["model_name"],
    )
    return {
        "mode": "both" if len(versions) == 2 else versions[0],
        "engine_mode": comparison["engine_mode"],
        "fallback_warning": primary["metrics"].get("fallback_warning"),
        "runs": runs_out,
        "comparison": comparison,
        "report_paths": paths,
        "message": (
            "Evaluation completed in deterministic fallback mode. Prompt comparison is not meaningful without a live LLM."
            if comparison["engine_mode"] != "live"
            else "Evaluation completed with the live LLM provider."
        ),
    }
