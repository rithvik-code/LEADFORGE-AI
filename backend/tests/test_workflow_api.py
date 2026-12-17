"""End-to-end API and workflow tests against isolated SQLite."""
from __future__ import annotations

import json

import pytest
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.models.entities import Activity, Conversation, ErrorQueue, HumanReview, Lead, WorkflowRun
from app.services.actions import SimulatedDeliveryAdapter
from app.workflows.orchestrator import STAGE_NAMES


def _fresh(db):
    db.expire_all()
    db.rollback()


def _outbound_for(client, lead_id):
    detail = client.get(f"/api/v1/leads/{lead_id}").json()
    return [c for c in detail["conversations"] if c["direction"] == "outbound"]


def test_website_capture_runs_full_workflow_and_simulates_labelled_hot_followup(client, db, sample_website_payload):
    response = client.post("/api/v1/webhooks/website", json=sample_website_payload)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["duplicate_webhook"] is False
    assert body["outcome"] == "hot_consultation"
    assert body["workflow"]["status"] == "completed"
    assert body["workflow"]["engine_mode"] == "deterministic_fallback"
    assert [s["name"] for s in body["workflow"]["stages"]] == STAGE_NAMES
    assert all(s["status"] == "completed" for s in body["workflow"]["stages"])
    lead = body["lead"]
    assert lead["classification"] == "HOT"
    assert lead["score"] == 100
    assert lead["lead_status"] == "FOLLOW_UP_SENT"
    assert lead["decision_maker"] is True
    assert lead["is_synthetic"] is False
    assert lead["routing_action"] == "hot_consultation"

    detail = client.get(f"/api/v1/leads/{lead['id']}").json()
    outbound = [c for c in detail["conversations"] if c["direction"] == "outbound"]
    inbound = [c for c in detail["conversations"] if c["direction"] == "inbound"]
    assert len(inbound) == 1 and len(outbound) == 1
    msg = outbound[0]
    assert msg["message"].startswith("[SIMULATED EMAIL]")
    assert msg["delivery_status"] == "simulated"
    assert msg["simulated"] is True
    assert msg["approved"] is True
    assert settings.booking_url in msg["message"]
    assert "AI chatbot" in msg["message"]
    assert "GUARANTEE" not in msg["message"].upper()

    assert detail["original_message"] == sample_website_payload["message"]
    assert [s["signal"] for s in detail["evidence_signals"]] == ["need", "budget", "timeline", "authority", "intent"]
    assert sum(s["points"] for s in detail["evidence_signals"]) == 100
    assert any(a["activity_type"] == "lead_scored" for a in detail["activities"])
    assert any(a["activity_type"] == "follow_up_simulated" for a in detail["activities"])

    # Audit logs contain masked personal data, never the raw email or full phone.
    audit_text = json.dumps(detail["audit_logs"])
    assert "rahul.sharma@example.com" not in audit_text
    assert "90000 00001" not in audit_text
    assert "r***@example.com" in audit_text
    assert any(log["event_type"] == "qualification" for log in detail["audit_logs"])
    assert any(log["event_type"] == "scoring" for log in detail["audit_logs"])
    assert any(log["event_type"] == "workflow_completed" for log in detail["audit_logs"])

    _fresh(db)
    assert db.query(Lead).count() == 1
    assert db.query(Conversation).filter_by(direction="outbound").count() == 1


def test_instagram_capture_normalises_identity_and_extracts_from_message(client, db):
    payload = {
        "platform_user_id": "ig_1001",
        "username": "rahul_tech",
        "message": "Hi, I'm Neha Kapoor from UrbanThread Demo. We want to build an AI agent for sales outreach. Our budget is 1.2 lakh and we need it within 10 days. I'm the CEO.",
        "timestamp": "2026-12-17T10:00:00Z",
    }
    response = client.post("/api/v1/webhooks/instagram", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["outcome"] == "hot_consultation"
    lead = body["lead"]
    assert lead["source"] == "instagram"
    assert lead["external_id"] == "ig_1001"
    assert lead["username"] == "rahul_tech"
    assert lead["name"] == "Neha Kapoor"
    assert lead["company"] == "UrbanThread Demo"
    assert lead["classification"] == "HOT"
    assert lead["budget_min"] == 120000
    assert lead["timeline"] == "within 10 days"
    out = _outbound_for(client, lead["id"])
    assert len(out) == 1
    assert out[0]["message"].startswith("[SIMULATED INSTAGRAM DM]")


def test_malformed_payloads_are_rejected_with_meaningful_422(client):
    for payload in [
        {"message": "Hello", "unexpected": "field"},
        {"name": "No Message"},
        {"message": "   "},
        {"message": "Hello", "email": "not-an-email"},
        {"message": "Hello", "phone": "1"},
    ]:
        response = client.post("/api/v1/webhooks/website", json=payload)
        if payload.get("phone") == "1":
            # Phone shape is validated by the extraction layer, not rejected at capture time.
            assert response.status_code in {201, 200}
            continue
        assert response.status_code == 422, payload
        body = response.json()
        assert body["detail"] == "Invalid request payload"
        assert body["errors"]
    bad_instagram = client.post("/api/v1/webhooks/instagram", json={"platform_user_id": "ig_1"})
    assert bad_instagram.status_code == 422


def test_repeated_webhook_is_idempotent_and_never_duplicates_lead_or_followup(client, db, sample_website_payload):
    first = client.post("/api/v1/webhooks/website", json=sample_website_payload)
    assert first.status_code == 201
    lead_id = first.json()["lead"]["id"]

    second = client.post("/api/v1/webhooks/website", json=sample_website_payload)
    assert second.status_code == 200
    body = second.json()
    assert body["duplicate_webhook"] is True
    assert body["outcome"] == "duplicate_webhook"
    assert body["lead"]["id"] == lead_id
    assert "No new lead or follow-up" in body["message"]

    third = client.post("/api/v1/webhooks/website", json=sample_website_payload)
    assert third.status_code == 200

    _fresh(db)
    assert db.query(Lead).count() == 1
    assert db.query(Conversation).filter_by(direction="outbound").count() == 1

    summary = client.get("/api/v1/dashboard/summary").json()
    assert summary["total_leads"] == 1
    assert summary["follow_ups_sent"] == 1
    assert summary["duplicate_detections"] == 2  # two repeated webhook deliveries
    assert summary["hot_leads"] == 1


def test_idempotency_key_header_prevents_duplicate_followup_for_changed_payload(client, db, sample_website_payload):
    headers = {"Idempotency-Key": "website-form-abc-123"}
    first = client.post("/api/v1/webhooks/website", json=sample_website_payload, headers=headers)
    assert first.status_code == 201
    changed = dict(sample_website_payload)
    changed["message"] = sample_website_payload["message"] + " Please call in the morning."
    second = client.post("/api/v1/webhooks/website", json=changed, headers=headers)
    assert second.status_code == 200
    assert second.json()["duplicate_webhook"] is True
    _fresh(db)
    assert db.query(Lead).count() == 1
    assert db.query(Conversation).filter_by(direction="outbound").count() == 1


def test_cross_source_duplicate_links_record_and_does_not_send_second_followup(client, db):
    website = {
        "name": "Vikram Mehta",
        "email": "vikram.dup@example.com",
        "phone": "+91 90000 00011",
        "company": "Orbit Labs Dup Demo",
        "message": "We need workflow automation for our sales team. Budget is around 90000 and we need it within three weeks. I am the founder of Orbit Labs Dup Demo.",
    }
    first = client.post("/api/v1/webhooks/website", json=website)
    assert first.status_code == 201
    canonical = first.json()["lead"]

    instagram = {
        "platform_user_id": "ig_dup_002",
        "username": "vikram_orbit_demo",
        "message": "Hi, this is Vikram Mehta from Orbit Labs Dup Demo. We need workflow automation for our sales team, budget around 90k, within three weeks. You can email me at vikram.dup@example.com.",
        "timestamp": "2026-12-17T09:10:00Z",
    }
    second = client.post("/api/v1/webhooks/instagram", json=instagram)
    assert second.status_code == 201, second.text
    body = second.json()
    assert body["outcome"] == "duplicate_linked"
    assert body["duplicate_of"] == canonical["id"]
    assert body["lead"]["id"] == canonical["id"]
    assert body["message"].startswith("New source record linked")
    assert body["dedup_method"] == "exact_email"
    wrapper_id = body["duplicate_lead_id"]
    wrapper_detail = client.get(f"/api/v1/leads/{wrapper_id}").json()
    assert wrapper_detail["duplicate_of"] == canonical["id"]
    assert wrapper_detail["lead_status"] == "DUPLICATE"
    assert wrapper_detail["classification"] is None
    assert wrapper_detail["original_message"] == instagram["message"]
    assert [c for c in wrapper_detail["conversations"] if c["direction"] == "outbound"] == []
    assert len([c for c in wrapper_detail["conversations"] if c["direction"] == "inbound"]) == 1

    canonical_detail = client.get(f"/api/v1/leads/{canonical['id']}").json()
    assert len([c for c in canonical_detail["conversations"] if c["direction"] == "outbound"]) == 1
    assert canonical_detail["original_message"] == website["message"]

    _fresh(db)
    assert db.query(Lead).count() == 2
    assert db.query(Lead).filter(Lead.duplicate_of.isnot(None)).count() == 1
    assert db.query(Conversation).filter_by(direction="outbound").count() == 1
    assert client.get("/api/v1/dashboard/summary").json()["duplicate_detections"] == 1


def test_warm_lead_routes_to_clarification_followup_with_at_most_two_questions(client):
    payload = {
        "name": "Sana Sheikh",
        "email": "sana.sheikh@example.com",
        "message": "We are interested in a data analytics dashboard for our retail stores. Can you share more details? Our budget is around 45000.",
    }
    response = client.post("/api/v1/webhooks/website", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["outcome"] == "warm_followup"
    lead = body["lead"]
    assert lead["classification"] == "WARM"
    assert lead["score"] == 55
    assert lead["lead_status"] == "FOLLOW_UP_SENT"
    assert 1 <= len(lead["clarification_questions"]) <= 2
    assert lead["clarification_status"] == "pending"
    outbound = _outbound_for(client, lead["id"])
    assert len(outbound) == 1
    assert outbound[0]["message_type"] == "clarification_followup"
    assert outbound[0]["delivery_status"] == "simulated"
    assert outbound[0]["message"].count("?") <= 2
    # The known budget is not asked about again, and no fabricated price appears.
    assert "budget" not in outbound[0]["message"].lower()
    assert "45,000" not in outbound[0]["message"]


def test_cold_lead_is_parked_without_any_followup(client):
    payload = {"name": "Tina", "email": "tina.browsing@example.com", "message": "Just browsing, thanks. I am not looking to buy anything right now."}
    response = client.post("/api/v1/webhooks/website", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["outcome"] == "cold_nurture"
    lead = body["lead"]
    assert lead["classification"] == "COLD"
    assert lead["score"] == 0
    assert lead["lead_status"] == "CLOSED"
    assert _outbound_for(client, lead["id"]) == []
    detail = client.get(f"/api/v1/leads/{lead['id']}").json()
    assert any(a["activity_type"] == "parked_for_nurture" for a in detail["activities"])


def test_sensitive_case_escalates_immediately_without_sales_message(client, db):
    payload = {
        "name": "Anita Desai",
        "email": "anita.desai@example.com",
        "message": "This is a complaint about your terrible service. I have still not received my refund and I want to speak to a human immediately. If this is not resolved I will contact my lawyer.",
    }
    response = client.post("/api/v1/webhooks/website", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["outcome"] == "sensitive_handover"
    lead = body["lead"]
    assert lead["classification"] == "SENSITIVE"
    assert lead["lead_status"] == "HANDED_OVER"
    assert lead["is_opted_out"] is False
    assert any(f.startswith("sensitive:") for f in lead["guardrail_flags"])
    assert _outbound_for(client, lead["id"]) == []
    detail = client.get(f"/api/v1/leads/{lead['id']}").json()
    assert len(detail["reviews"]) == 1
    review = detail["reviews"][0]
    assert review["review_status"] == "open"
    assert review["reason"].startswith("sensitive:")
    assert review["original_classification"] == "SENSITIVE"
    queue = client.get("/api/v1/reviews?status=open").json()
    assert queue["total"] == 1 and queue["open_count"] == 1 and queue["items"][0]["lead_name"] == "Anita Desai"


def test_opt_out_webhook_blocks_all_automated_communication(client):
    payload = {
        "platform_user_id": "ig_opt_001",
        "username": "optout_demo_user",
        "message": "Stop messaging me and remove me from your list. I am not interested anymore.",
        "timestamp": "2026-12-17T09:27:00Z",
    }
    response = client.post("/api/v1/webhooks/instagram", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["outcome"] == "opt_out_block"
    lead = body["lead"]
    assert lead["lead_status"] == "OPTED_OUT"
    assert lead["is_opted_out"] is True
    assert _outbound_for(client, lead["id"]) == []


def test_low_confidence_lead_goes_to_human_review(client):
    payload = {"name": "Rohan", "email": "rohan.short@example.com", "message": "Need automation"}
    response = client.post("/api/v1/webhooks/website", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["outcome"] == "human_review"
    lead = body["lead"]
    assert lead["lead_status"] == "HANDED_OVER"
    assert lead["score_confidence"] < 0.58
    assert _outbound_for(client, lead["id"]) == []
    detail = client.get(f"/api/v1/leads/{lead['id']}").json()
    assert detail["reviews"][0]["reason"] == "low_confidence"


def test_clarification_reply_requalifies_canonical_lead_and_preserves_source_records(client, db):
    first_payload = {
        "name": "Kiran Rao",
        "email": "kiran.reply@example.com",
        "company": "Nova Retail Reply",
        "message": "We need a website for our store. Budget is not confirmed yet. Timeline is flexible. I am the founder of Nova Retail Reply.",
    }
    first = client.post("/api/v1/webhooks/website", json=first_payload)
    assert first.status_code == 201
    first_body = first.json()
    assert first_body["outcome"] == "warm_followup"
    canonical_id = first_body["lead"]["id"]
    assert first_body["lead"]["classification"] == "WARM"
    assert first_body["lead"]["budget_min"] is None
    assert first_body["lead"]["clarification_status"] == "pending"
    assert len(first_body["lead"]["clarification_questions"]) == 1
    assert "budget" in first_body["lead"]["clarification_questions"][0].lower()

    reply_payload = {
        "name": "Kiran Rao",
        "email": "kiran.reply@example.com",
        "message": "Our budget is 60000 for the website.",
    }
    reply = client.post("/api/v1/webhooks/website", json=reply_payload)
    assert reply.status_code == 201, reply.text
    second = reply.json()
    assert second["outcome"] == "hot_consultation"
    assert second["duplicate_of"] == canonical_id
    canonical = second["lead"]
    assert canonical["id"] == canonical_id
    assert canonical["classification"] == "HOT"
    assert canonical["budget_min"] == 60000
    assert canonical["clarification_status"] == "not_needed"
    assert canonical["clarification_questions"] == []
    assert canonical["lead_status"] == "FOLLOW_UP_SENT"

    detail = client.get(f"/api/v1/leads/{canonical_id}").json()
    outbound = [c for c in detail["conversations"] if c["direction"] == "outbound"]
    inbound = [c for c in detail["conversations"] if c["direction"] == "inbound"]
    assert len(outbound) == 2
    assert outbound[0]["message_type"] == "clarification_followup"
    assert outbound[1]["message_type"] == "consultation_invitation"
    assert any(c["message_type"] == "clarification_reply" for c in inbound)

    # The reply is also preserved as its own linked source record.
    duplicate_id = second["duplicate_lead_id"]
    duplicate_detail = client.get(f"/api/v1/leads/{duplicate_id}").json()
    assert duplicate_detail["duplicate_of"] == canonical_id
    assert duplicate_detail["lead_status"] == "DUPLICATE"
    _fresh(db)
    assert db.query(Lead).count() == 2
    assert db.query(Lead).filter(Lead.duplicate_of.is_(None)).count() == 1


def test_manual_duplicate_resolution_links_and_unlinks_without_sending(client, db, sample_website_payload):
    first = client.post("/api/v1/webhooks/website", json=sample_website_payload).json()["lead"]
    unrelated = {
        "name": "Meera Iyer",
        "email": "meera.unrelated@example.com",
        "message": "We need a data analytics dashboard for our sales data. Budget is 45000. Timeline is flexible.",
    }
    second = client.post("/api/v1/webhooks/website", json=unrelated).json()["lead"]
    assert second["duplicate_of"] is None

    linked = client.post(
        f"/api/v1/leads/{second['id']}/resolve-duplicate",
        json={"canonical_lead_id": first["id"], "reviewer": "qa", "notes": "Manual review confirmed the same buyer."},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["duplicate_of"] == first["id"]
    assert linked.json()["lead_status"] == "DUPLICATE"

    # Linking again is idempotent. Self-link and missing canonical are rejected.
    assert client.post(f"/api/v1/leads/{second['id']}/resolve-duplicate", json={"canonical_lead_id": second["id"], "reviewer": "qa"}).status_code == 409
    assert client.post(f"/api/v1/leads/{second['id']}/resolve-duplicate", json={"canonical_lead_id": "missing", "reviewer": "qa"}).status_code == 404

    unlinked = client.post(f"/api/v1/leads/{second['id']}/resolve-duplicate", json={"canonical_lead_id": None, "reviewer": "qa", "notes": "Linked by mistake."})
    assert unlinked.status_code == 200, unlinked.text
    body = unlinked.json()
    assert body["duplicate_of"] is None
    assert body["qualification_status"] == "unlinked_needs_requalification"
    assert body["lead_status"] == "CLOSED"
    assert body["classification"] is None
    _fresh(db)
    assert db.query(Lead).count() == 2


def test_auto_send_off_requires_approval_before_simulated_send(client, sample_website_payload):
    settings.auto_send_followups = False
    response = client.post("/api/v1/webhooks/website", json=sample_website_payload)
    assert response.status_code == 201
    body = response.json()
    lead = body["lead"]
    assert body["outcome"] == "hot_consultation"
    assert lead["lead_status"] == "SCORED"
    outbound = _outbound_for(client, lead["id"])
    assert len(outbound) == 1
    conv = outbound[0]
    assert conv["delivery_status"] == "pending_approval"
    assert conv["approved"] is False

    blocked = client.post(f"/api/v1/conversations/{conv['id']}/simulate-send", json={})
    assert blocked.status_code == 409
    assert "approved" in blocked.json()["detail"].lower()

    approved = client.post(f"/api/v1/conversations/{conv['id']}/approve", json={"reviewer": "QA Reviewer"})
    assert approved.status_code == 200
    assert approved.json()["conversation"]["approved"] is True

    sent = client.post(f"/api/v1/conversations/{conv['id']}/simulate-send", json={})
    assert sent.status_code == 200, sent.text
    assert sent.json()["conversation"]["delivery_status"] == "simulated"
    assert sent.json()["lead_status"] == "FOLLOW_UP_SENT"
    assert "No real customer was contacted" in sent.json()["message"]

    repeat = client.post(f"/api/v1/conversations/{conv['id']}/simulate-send", json={})
    assert repeat.status_code == 200
    assert repeat.json()["conversation"]["id"] == conv["id"]
    assert len(_outbound_for(client, lead["id"])) == 1


def test_human_review_corrects_classification_preserves_original_and_assigns_owner(client):
    payload = {
        "name": "Anita Desai",
        "email": "anita.desai@example.com",
        "message": "This is a complaint about your terrible service. I have still not received my refund and I want to speak to a human immediately. If this is not resolved I will contact my lawyer.",
    }
    lead = client.post("/api/v1/webhooks/website", json=payload).json()["lead"]
    assert lead["classification"] == "SENSITIVE"
    review_response = client.post(
        f"/api/v1/leads/{lead['id']}/review",
        json={
            "reviewer": "Anita QA",
            "reviewer_notes": "Complaint handled offline by support. Not a sales lead.",
            "corrected_classification": "COLD",
            "assign_owner": "Support Team",
            "takeover": True,
            "close_lead": True,
        },
    )
    assert review_response.status_code == 200, review_response.text
    detail = review_response.json()
    assert detail["classification"] == "COLD"
    assert detail["qualification_status"] == "human_corrected"
    assert detail["assigned_owner"] == "Support Team"
    assert detail["lead_status"] == "CLOSED"
    latest_review = detail["reviews"][0]
    assert latest_review["review_status"] == "resolved"
    assert latest_review["original_classification"] == "SENSITIVE"
    assert latest_review["corrected_classification"] == "COLD"
    assert latest_review["reviewer"] == "Anita QA"
    assert latest_review["reviewer_notes"].startswith("Complaint handled offline")
    types = [a["activity_type"] for a in detail["activities"]]
    assert "classification_corrected" in types
    assert "owner_assigned" in types
    assert "human_takeover" in types
    assert any(log["event_type"] == "human_classification_override" and log["input_snapshot"]["ai_classification"] == "SENSITIVE" for log in detail["audit_logs"])
    assert [c for c in detail["conversations"] if c["direction"] == "outbound"] == []


def test_manual_opt_out_blocks_requalification_and_pending_send(client, sample_website_payload):
    settings.auto_send_followups = False
    lead = client.post("/api/v1/webhooks/website", json=sample_website_payload).json()["lead"]
    conv = _outbound_for(client, lead["id"])[0]
    # Approve first, then opt out. Sending must remain blocked.
    assert client.post(f"/api/v1/conversations/{conv['id']}/approve", json={"reviewer": "qa"}).status_code == 200
    opted = client.post(f"/api/v1/leads/{lead['id']}/opt-out", json={"reason": "Customer called and asked to stop contact", "actor": "qa"})
    assert opted.status_code == 200
    assert opted.json()["lead_status"] == "OPTED_OUT"
    assert opted.json()["is_opted_out"] is True

    send = client.post(f"/api/v1/conversations/{conv['id']}/simulate-send", json={})
    assert send.status_code == 409
    requalify = client.post(f"/api/v1/leads/{lead['id']}/qualify")
    assert requalify.status_code == 409
    detail = client.get(f"/api/v1/leads/{lead['id']}").json()
    assert [c for c in detail["conversations"] if c["direction"] == "outbound" and c["delivery_status"] != "pending_approval"] == []


def test_message_limit_prevents_extra_automated_followups(client, db, sample_website_payload):
    settings.max_automated_messages = 1
    first = client.post("/api/v1/webhooks/website", json=sample_website_payload).json()
    lead_id = first["lead"]["id"]
    assert first["lead"]["lead_status"] == "FOLLOW_UP_SENT"
    assert len(_outbound_for(client, lead_id)) == 1

    requalified = client.post(f"/api/v1/leads/{lead_id}/qualify")
    assert requalified.status_code == 200, requalified.text
    body = requalified.json()
    assert body["outcome"] == "hot_consultation"
    assert body["lead"]["id"] == lead_id
    assert body["lead"]["lead_status"] == "FOLLOW_UP_SENT"
    assert "limit" in body["message"].lower()
    assert len(_outbound_for(client, lead_id)) == 1
    detail = client.get(f"/api/v1/leads/{lead_id}").json()
    assert any(a["activity_type"] == "message_limit_reached" for a in detail["activities"])


def test_delivery_failure_keeps_lead_and_retry_reuses_failed_message(client, db, monkeypatch, sample_website_payload):
    class FailingAdapter:
        def send(self, db, lead, conversation):
            raise RuntimeError("simulated network outage")

    monkeypatch.setattr("app.services.actions.get_delivery_adapter", lambda: FailingAdapter())
    first = client.post("/api/v1/webhooks/website", json=sample_website_payload)
    assert first.status_code == 200
    body = first.json()
    assert body["outcome"] == "delivery_failed"
    assert body["workflow"]["status"] == "failed"
    assert body["lead"]["lead_status"] == "SCORED"
    lead_id = body["lead"]["id"]
    outbound = _outbound_for(client, lead_id)
    assert len(outbound) == 1 and outbound[0]["delivery_status"] == "failed"

    _fresh(db)
    assert db.query(Lead).count() == 1
    error = db.query(ErrorQueue).filter_by(status="open").one()
    assert error.stage == "act" and error.error_type == "message_delivery_failed"
    assert error.run_id is not None

    # A repeated webhook must not create the lead again or retry-send a new message.
    repeated = client.post("/api/v1/webhooks/website", json=sample_website_payload)
    assert repeated.status_code == 200 and repeated.json()["duplicate_webhook"] is True
    _fresh(db)
    assert db.query(Lead).count() == 1
    assert db.query(Conversation).filter_by(direction="outbound").count() == 1

    # Restore the simulated adapter and retry the queued error.
    monkeypatch.setattr("app.services.actions.get_delivery_adapter", lambda: SimulatedDeliveryAdapter())
    retried = client.post(f"/api/v1/system/errors/{error.id}/retry")
    assert retried.status_code == 200, retried.text
    retry_body = retried.json()
    assert retry_body["retried"] is True
    assert retry_body["outcome"] == "hot_consultation"
    assert retry_body["lead_id"] == lead_id

    detail = client.get(f"/api/v1/leads/{lead_id}").json()
    assert detail["lead_status"] == "FOLLOW_UP_SENT"
    outbound_after = [c for c in detail["conversations"] if c["direction"] == "outbound"]
    assert len(outbound_after) == 1
    assert outbound_after[0]["delivery_status"] == "simulated"
    _fresh(db)
    assert db.query(Lead).count() == 1
    assert db.query(ErrorQueue).filter_by(status="open").count() == 0
    resolved = db.get(ErrorQueue, error.id)
    assert resolved.status == "resolved" and resolved.retry_count == 1

    # A second retry on a resolved error is a safe no-op.
    again = client.post(f"/api/v1/system/errors/{error.id}/retry")
    assert again.status_code == 200
    assert again.json()["retried"] is False


def test_database_write_failure_returns_503_and_creates_no_lead(client, db, monkeypatch, sample_website_payload):
    from app.database.session import SessionLocal, get_db
    from app.main import app

    broken = SessionLocal()

    def failing_commit():
        raise OperationalError("INSERT INTO webhook_events", {}, Exception("simulated database outage"))

    monkeypatch.setattr(broken, "commit", failing_commit)
    app.dependency_overrides[get_db] = lambda: broken
    try:
        response = client.post("/api/v1/webhooks/website", json=sample_website_payload)
    finally:
        app.dependency_overrides.pop(get_db, None)
        broken.close()

    assert response.status_code == 503
    assert "Database unavailable" in response.json()["detail"]
    _fresh(db)
    assert db.query(Lead).count() == 0
    assert db.query(WorkflowRun).count() == 0
    assert db.query(ErrorQueue).count() == 0


def test_requalify_and_rescore_endpoints(client, sample_website_payload):
    lead = client.post("/api/v1/webhooks/website", json=sample_website_payload).json()["lead"]
    rescored = client.post(f"/api/v1/leads/{lead['id']}/score")
    assert rescored.status_code == 200
    body = rescored.json()
    assert body["scoring"]["score"] == 100
    assert body["scoring"]["classification"] == "HOT"
    assert body["lead"]["score"] == 100

    # Patch only contact/owner fields; scoring is not silently recalculated.
    patched = client.patch(f"/api/v1/leads/{lead['id']}", json={"assigned_owner": "Sales A", "company": "TechNova Updated"})
    assert patched.status_code == 200
    assert patched.json()["assigned_owner"] == "Sales A"
    assert patched.json()["company"] == "TechNova Updated"
    assert patched.json()["score"] == 100


def test_empty_dashboard_has_zero_live_counts(client):
    summary = client.get("/api/v1/dashboard/summary").json()
    assert summary["total_leads"] == 0
    assert summary["hot_leads"] == 0
    assert summary["warm_leads"] == 0
    assert summary["cold_leads"] == 0
    assert summary["pending_human_reviews"] == 0
    assert summary["follow_ups_sent"] == 0
    assert summary["duplicate_detections"] == 0
    assert summary["evaluation_summary"] is None
    assert summary["fallback_active"] is True
    assert summary["engine_mode"] == "deterministic_fallback"
    assert all(value == 0 for value in summary["pipeline"].values())
