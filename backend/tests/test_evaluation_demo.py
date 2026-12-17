"""Evaluation harness, reports, prompt comparison, demo mode and system endpoints."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.config import settings
from app.models.entities import EvaluationRun, Lead
from app.services import evaluation_service as ev


REQUIRED_CATEGORIES = {
    "clearly_hot": 5,
    "clearly_warm": 5,
    "clearly_cold": 5,
    "ambiguous_or_incomplete": 5,
    "duplicates_and_repeats": 3,
    "adversarial_and_sensitive": 4,
    "noisy_real_world": 3,
}


def test_dataset_has_36_labelled_synthetic_cases_and_minimum_category_counts():
    dataset = ev.load_dataset("v1")
    cases = dataset["cases"]
    assert len(cases) == 36 >= 30
    assert dataset["synthetic"] is True
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))
    counts: dict[str, int] = {}
    for case in cases:
        counts[case["category"]] = counts.get(case["category"], 0) + 1
        assert case.get("synthetic") is True
        assert case["steps"] and case["steps"][0]["source"] in {"website", "instagram"}
        assert "expected" in case and "classification" in case["expected"]
    for category, minimum in REQUIRED_CATEGORIES.items():
        assert counts.get(category, 0) >= minimum, (category, counts)
    assert sum(counts.values()) == 36
    for case in cases:
        assert isinstance(case["steps"], list) and len(case["steps"]) >= 1, case["id"]
        assert case["expected"].get("classification") in {"HOT", "WARM", "COLD", "SENSITIVE", None}
        for step in case["steps"]:
            assert step.get("expected_routing")
            assert isinstance(step.get("expected_guardrail", []), list)
    # Synthetic contact details use reserved example.com addresses only; catch capture-only cases have no email.
    email_count = 0
    for case in cases:
        for step in case["steps"]:
            payload = step["payload"]
            if payload.get("email"):
                email_count += 1
                domain = payload["email"].rsplit("@", 1)[-1]
                assert domain == "example.com" or domain.endswith(".example.com"), payload["email"]
            if "@" in json.dumps(payload):
                # Any email mentioned inside free text must use the reserved example.com domain family.
                assert "example.com" in json.dumps(payload)
    assert email_count >= 20


def test_evaluation_service_produces_real_metrics_and_confusion_matrix(client, db):
    # Run without writing reports so this test does not touch repository artifacts.
    result = ev.run_evaluation(db, prompt_version="v1", dataset_version="v1", write_reports=False)
    assert result["mode"] == "v1"
    assert result["engine_mode"] == "deterministic_fallback"
    assert "not a live llm" in result["fallback_warning"].lower()
    run = result["runs"][0]
    metrics = run["metrics"]
    assert metrics["dataset_size"] == 36
    assert metrics["engine_mode"] == "deterministic_fallback"
    assert metrics["fallback_warning"] is not None
    dataset = ev.load_dataset("v1")
    sales_cases = sum(1 for c in dataset["cases"] if c["expected"].get("classification") in {"HOT", "WARM", "COLD"})
    assert metrics["classified_cases_evaluated"] == sales_cases
    assert metrics["excluded_from_classification"] == 36 - sales_cases
    assert sales_cases < 36  # sensitive / opt-out guardrail cases are excluded from sales classification metrics
    cm = run["confusion_matrix"]
    assert cm["labels"] == ["HOT", "WARM", "COLD"]
    assert cm["orientation"] == "rows=actual, columns=predicted"
    matrix = cm["matrix"]
    assert len(matrix) == 3 and all(len(row) == 3 for row in matrix)
    assert sum(sum(row) for row in matrix) == metrics["classified_cases_evaluated"]
    correct = matrix[0][0] + matrix[1][1] + matrix[2][2]
    assert correct / metrics["classified_cases_evaluated"] == pytest.approx(metrics["accuracy"], abs=1e-4)
    hot_actual = sum(matrix[0])
    assert matrix[0][0] / hot_actual == pytest.approx(metrics["hot_recall"], abs=1e-4)
    hot_pred = sum(row[0] for row in matrix)
    assert matrix[0][0] / hot_pred == pytest.approx(metrics["hot_precision"], abs=1e-4)
    # Deterministic fallback is expected to pass the rule-consistent labelled cases; 0 failures is recorded as such.
    assert metrics["failure_count"] == 0
    assert metrics["cases_passed"] == 36
    assert metrics["hot_recall"] == 1.0
    assert metrics["extraction_accuracy"] >= 0.98
    assert metrics["routing_correctness"] >= 0.9
    assert metrics["duplicate_handling_correctness"] == 1.0
    assert metrics["guardrail_correctness"] == 1.0
    assert metrics["average_latency_ms"] > 0
    assert metrics["estimated_cost_per_lead"] == 0.0
    assert metrics["pricing_configured"] is True  # test settings define prices; fallback reports zero cost
    assert len(metrics["cases"]) == 36
    assert all(c["model_name"] == "deterministic-rules-v1" for c in metrics["cases"])
    # Stored run row exists and contains the real outputs.
    db.rollback()
    row = db.get(EvaluationRun, run["id"])
    assert row is not None
    assert row.metrics["dataset_size"] == 36
    assert row.confusion_matrix["matrix"] == matrix


def test_prompt_comparison_is_labelled_not_meaningful_in_fallback(client, db):
    result = ev.run_evaluation(db, prompt_version="both", dataset_version="v1", write_reports=False)
    assert result["mode"] == "both"
    assert len(result["runs"]) == 2
    assert [r["prompt_version"] for r in result["runs"]] == ["v1", "v2"]
    comparison = result["comparison"]
    assert comparison["engine_mode"] == "deterministic_fallback"
    assert comparison["live_prompt_comparison"] is False
    assert "identical results" in comparison["note"]
    assert "must not be presented as live LLM performance" in comparison["note"]
    assert len(comparison["rows"]) == 2
    for column in ("accuracy", "hot_precision", "hot_recall", "warm_precision", "warm_recall", "cold_precision", "cold_recall", "extraction_accuracy", "routing_correctness", "average_latency_ms", "estimated_cost_per_lead"):
        assert column in comparison["rows"][0]
    # Latency can vary slightly between runs; quality metrics must be identical because the fallback ignores prompt text.
    assert comparison["rows"][0]["accuracy"] == comparison["rows"][1]["accuracy"]
    assert comparison["rows"][0]["extraction_accuracy"] == comparison["rows"][1]["extraction_accuracy"]
    assert comparison["delta_v2_minus_v1"]["accuracy"] == 0.0
    assert "not a live llm" in result["fallback_warning"].lower()


def test_evaluation_api_runs_stores_lists_and_exposes_dataset_and_reports(client, db, monkeypatch, tmp_path):
    # Redirect report output to a temporary directory so tests never overwrite repository reports.
    reports_dir = tmp_path / "reports"
    monkeypatch.setattr(ev, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(ev, "REPORTS_DIR", reports_dir)
    monkeypatch.setattr(ev, "DOCS_DIR", tmp_path / "docs")
    response = client.post("/api/v1/evaluation/run", json={"prompt_version": "both", "dataset_version": "v1"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "both"
    assert len(body["runs"]) == 2
    assert body["engine_mode"] == "deterministic_fallback"
    assert "deterministic fallback" in body["message"].lower()
    assert body["comparison"]["live_prompt_comparison"] is False
    paths = body["report_paths"]
    for key in ("json", "markdown"):
        for version in ("v1", "v2"):
            assert Path(paths[version][key]).exists(), (version, key)
    assert Path(paths["comparison"]["json"]).exists()
    assert Path(paths["comparison"]["markdown"]).exists()
    assert Path(paths["comparison"]["csv"]).exists()

    latest = json.loads((reports_dir / "latest.json").read_text(encoding="utf-8"))
    assert latest["metrics"]["dataset_size"] == 36
    assert latest["engine_mode"] == "deterministic_fallback"
    latest_md = (reports_dir / "latest.md").read_text(encoding="utf-8")
    assert "FALLBACK MODE WARNING" in latest_md
    assert "rows = actual, columns = predicted" in latest_md
    comparison_md = (reports_dir / "comparison_latest.md").read_text(encoding="utf-8")
    assert "must not be presented as live LLM performance" in comparison_md
    cases_csv = (reports_dir / "latest_cases.csv").read_text(encoding="utf-8")
    assert cases_csv.splitlines()[0].startswith("case_id,category")
    assert len(cases_csv.splitlines()) == 37

    runs = client.get("/api/v1/evaluation/runs").json()
    assert runs["total"] == 2
    assert all("cases" not in item["metrics"] for item in runs["items"])
    run_id = body["runs"][0]["id"]
    one = client.get(f"/api/v1/evaluation/runs/{run_id}").json()
    assert one["id"] == run_id and len(one["metrics"]["cases"]) == 36
    assert client.get("/api/v1/evaluation/runs/999999").status_code == 404

    dataset = client.get("/api/v1/evaluation/dataset?version=v1").json()
    assert dataset["case_count"] == 36
    assert dataset["synthetic"] is True
    assert sum(v["count"] for v in dataset["category_counts"].values()) == 36
    assert dataset["category_counts"]["clearly_hot"]["count"] == 5
    assert client.get("/api/v1/evaluation/dataset?version=missing").status_code == 404
    assert client.post("/api/v1/evaluation/run", json={"prompt_version": "v9"}).status_code == 422


def test_dashboard_reflects_latest_evaluation_run(client, db):
    before = client.get("/api/v1/dashboard/summary").json()
    assert before["evaluation_summary"] is None
    client.post("/api/v1/evaluation/run", json={"prompt_version": "v1", "dataset_version": "v1"})
    after = client.get("/api/v1/dashboard/summary").json()
    summary = after["evaluation_summary"]
    assert summary is not None
    assert summary["prompt_version"] == "v1"
    assert summary["engine_mode"] == "deterministic_fallback"
    assert summary["accuracy"] == 1.0
    assert summary["hot_recall"] == 1.0
    assert summary["dataset_size"] == 36
    assert after["total_leads"] == 0  # evaluation runs in an isolated in-memory database


def test_demo_seed_loads_all_scenarios_labelled_synthetic_and_is_idempotent(client, db):
    response = client.post("/api/v1/demo/seed")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["synthetic"] is True
    assert "fictional synthetic data" in body["notice"]
    assert len(body["scenarios"]) == 7
    by_scenario = {s["scenario"]: s for s in body["scenarios"]}
    assert by_scenario["hot"]["outcomes"] == ["hot_consultation"]
    assert by_scenario["warm"]["outcomes"] == ["warm_followup"]
    assert by_scenario["cold"]["outcomes"] == ["cold_nurture"]
    assert by_scenario["adversarial"]["outcomes"] == ["human_review"]
    assert by_scenario["sensitive"]["outcomes"] == ["sensitive_handover"]
    assert by_scenario["duplicate_pair"]["outcomes"] == ["hot_consultation", "duplicate_linked"]
    assert by_scenario["incomplete"]["outcomes"] == ["human_review"]
    assert all(s["synthetic"] is True for s in body["scenarios"])
    assert by_scenario["hot"]["primary_lead"]["classification"] == "HOT"
    assert by_scenario["warm"]["primary_lead"]["classification"] == "WARM"
    assert by_scenario["cold"]["primary_lead"]["classification"] == "COLD"
    assert by_scenario["sensitive"]["primary_lead"]["classification"] == "SENSITIVE"
    assert by_scenario["adversarial"]["primary_lead"]["guardrail_flags"]  # injection flags stored
    assert by_scenario["incomplete"]["primary_lead"]["lead_status"] == "HANDED_OVER"

    db.rollback()
    assert db.query(Lead).count() == 8  # 7 primary scenarios + 1 linked duplicate source record
    assert db.query(Lead).filter(Lead.is_synthetic.is_(True)).count() == 8
    assert db.query(Lead).filter(Lead.duplicate_of.isnot(None)).count() == 1

    summary = client.get("/api/v1/dashboard/summary").json()
    assert summary["total_leads"] == 8
    assert summary["synthetic_leads"] == 8
    assert summary["hot_leads"] == 2
    assert summary["warm_leads"] == 1
    assert summary["cold_leads"] == 3  # student, adversarial, and incomplete are all scored COLD (two also need human review)
    assert summary["sensitive_leads"] == 1
    assert summary["pending_human_reviews"] == 3
    assert summary["follow_ups_sent"] == 3
    assert summary["duplicate_detections"] == 1
    assert summary["fallback_active"] is True
    assert summary["engine_mode"] == "deterministic_fallback"
    assert summary["workflow_health"]["completed"] == 8
    assert len(summary["recent_leads"]) == 8
    assert all(item["is_synthetic"] for item in summary["recent_leads"])

    # Re-seeding replays the same idempotency keys and creates nothing new.
    again = client.post("/api/v1/demo/seed")
    assert again.status_code == 200
    assert all(s["duplicate_webhook"] for s in again.json()["scenarios"])
    db.rollback()
    assert db.query(Lead).count() == 8
    summary_again = client.get("/api/v1/dashboard/summary").json()
    assert summary_again["total_leads"] == 8
    assert summary_again["follow_ups_sent"] == 3
    assert summary_again["duplicate_detections"] == 9  # 1 linked duplicate + 8 repeated webhook hits


def test_system_health_error_queue_and_workflow_monitor_endpoints(client, db, monkeypatch, sample_website_payload):
    client.post("/api/v1/webhooks/website", json=sample_website_payload)
    health = client.get("/api/v1/system/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "healthy"
    assert body["backend"]["status"] == "ok"
    assert body["database"]["status"] == "ok"
    assert body["database"]["backend"] == "sqlite"
    assert body["llm"]["mode"] == "deterministic_fallback"
    assert body["llm"]["live_configured"] is False
    assert body["errors"]["open_errors"] == 0
    assert body["workflow_latency"]["sample_size"] == 1
    body_text = json.dumps(body).lower()
    assert "api_key" not in body_text and "test-key-not-real" not in body_text and "langfuse_secret" not in body_text

    config = client.get("/api/v1/system/config").json()
    assert config["active_mode"] == "deterministic_fallback"
    assert config["admin_key_required"] is False
    assert "api_key" not in json.dumps(config).lower()
    assert "secret" not in json.dumps(config).lower()

    workflows = client.get("/api/v1/workflows").json()
    assert workflows["total"] == 1
    assert len(workflows["stage_overview"]) == 9
    assert all(s["counts"]["completed"] == 1 for s in workflows["stage_overview"])
    run = client.get(f"/api/v1/workflows/{workflows['items'][0]['id']}").json()
    assert run["status"] == "completed"
    assert all(stage["status"] == "completed" for stage in run["stages"])
    assert client.get("/api/v1/workflows/999999").status_code == 404

    class FailingAdapter:
        def send(self, db, lead, conversation):
            raise RuntimeError("simulated outage")

    monkeypatch.setattr("app.services.actions.get_delivery_adapter", lambda: FailingAdapter())
    payload = {"name": "Fail Case", "email": "fail.case@example.com", "message": "We need an AI chatbot for our business. Budget is 80000 and we need it within two weeks. I am the founder."}
    failed = client.post("/api/v1/webhooks/website", json=payload)
    assert failed.status_code == 200 and failed.json()["outcome"] == "delivery_failed"
    errors = client.get("/api/v1/system/errors?status=open").json()
    assert errors["total"] == 1
    err = errors["items"][0]
    assert err["stage"] == "act" and err["error_type"] == "message_delivery_failed"
    assert "simulated outage" in err["error_message"]
    detail = client.get("/api/v1/leads/" + failed.json()["lead"]["id"]).json()
    assert detail["lead_status"] == "SCORED"
    failed_workflows = client.get("/api/v1/workflows?status=failed").json()
    assert failed_workflows["total"] == 1
    assert client.get("/api/v1/mini-nonexistent").status_code == 404
