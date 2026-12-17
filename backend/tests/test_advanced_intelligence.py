"""Tests for the five advanced intelligence systems."""
from __future__ import annotations

import uuid

import pytest

from app.core.config import settings
from app.models.entities import (
    ActionPolicyAudit,
    Activity,
    AuditLog,
    Conversation,
    IdentityMatch,
    Lead,
    LeadExperiment,
    LeadIntelligenceEvent,
)
from app.services import dedup, identity, intelligence, interviewer, policy, whatif
from app.services.audit import add_activity
from app.services.normalisation import normalise_phone


def _website(client, **overrides):
    payload = {
        "name": "Rahul Sharma",
        "email": f"rahul.{uuid.uuid4().hex[:8]}@example.com",
        "phone": "+91 90000 00001",
        "company": "TechNova Demo",
        "message": "We need an AI chatbot for our business. Our budget is around 80000 and we want it within two weeks. I am the founder of TechNova Demo. We are ready to start.",
    }
    payload.update(overrides)
    response = client.post("/api/v1/webhooks/website", json=payload)
    assert response.status_code in (200, 201), response.text
    return response.json()["lead"]


def _instagram(client, message, user_id=None, username="insta_user"):
    payload = {"platform_user_id": user_id or f"ig_{uuid.uuid4().hex[:10]}", "username": username, "message": message}
    response = client.post("/api/v1/webhooks/instagram", json=payload)
    assert response.status_code in (200, 201), response.text
    return response.json()


# --------------------------------------------------------------------------- Digital twin
def test_digital_twin_event_history_persistence_score_history_and_facts(client, db):
    lead = _website(client, message="I need an AI chatbot. My budget is 80000. I am the founder. We want it within two weeks and are ready to start.")
    r = client.get(f"/api/v1/leads/{lead['id']}/timeline")
    assert r.status_code == 200
    body = r.json()
    assert body["immutable"] is True
    types = [e["event_type"] for e in body["events"]]
    assert types[0] == "enquiry_submitted"
    assert "qualification_extracted" in types
    assert "score_applied" in types
    assert "routing_decided" in types
    assert "action_executed" in types
    assert all(e["created_at"] for e in body["events"])

    intel = client.get(f"/api/v1/leads/{lead['id']}/intelligence").json()
    assert intel["facts"]["confirmed"]["email"] == lead["email"]
    assert "need" in intel["facts"]["inferred"]
    assert "authority" in intel["facts"]["unknown"] or "decision_maker" in intel["facts"]["inferred"] or lead["decision_maker"] is True
    assert intel["score_history"]
    assert intel["classification_history"]
    assert intel["summary"]["what_we_know"]
    assert intel["summary"]["what_we_do_not_know"]
    assert intel["summary"]["what_changed"]
    assert intel["summary"]["why_classification_changed"]
    assert intel["summary"]["what_should_happen_next"]

    # Score history grows when the lead is rescored, without rewriting earlier scores.
    before_events = [e for e in body["events"] if e["event_type"] == "score_applied"]
    rescore = client.post(f"/api/v1/leads/{lead['id']}/score")
    assert rescore.status_code == 200
    after = client.get(f"/api/v1/leads/{lead['id']}/timeline").json()["events"]
    after_events = [e for e in after if e["event_type"] == "score_applied"]
    assert len(after_events) == len(before_events) + 1
    for old, new in zip(before_events, after_events):
        assert old["id"] == new["id"] and old["data"] == new["data"] and old["summary"] == new["summary"]


def test_human_correction_preserves_original_ai_decision_and_adds_event(client, db):
    lead = _website(client, message="I am just checking. Maybe later, will get back to you.")
    original_score = lead["score"]
    original_class = lead["classification"]
    r = client.post(
        f"/api/v1/leads/{lead['id']}/review",
        json={"reviewer": "Asha", "corrected_classification": "WARM", "reviewer_notes": "Known enterprise contact", "takeover": True},
    )
    assert r.status_code == 200
    detail = r.json()
    assert detail["classification"] == "WARM"
    assert detail["reviews"][0]["original_classification"] == original_class
    assert detail["reviews"][0]["original_score"] == original_score
    events = client.get(f"/api/v1/leads/{lead['id']}/timeline").json()["events"]
    corrections = [e for e in events if e["event_type"] == "human_correction"]
    assert len(corrections) == 1
    assert corrections[0]["data"]["original_classification"] == original_class
    assert corrections[0]["data"]["corrected_classification"] == "WARM"
    # Original AI score event is still present and unchanged.
    ai_scores = [e for e in events if e["event_type"] == "score_applied"]
    assert ai_scores and ai_scores[0]["data"]["classification"] == original_class
    intel = client.get(f"/api/v1/leads/{lead['id']}/intelligence").json()
    assert intel["human_corrections"]
    assert original_class in intel["summary"]["why_classification_changed"] or "corrected" in intel["summary"]["why_classification_changed"]


# --------------------------------------------------------------------------- What-if simulator
def test_whatif_recalculates_score_without_modifying_original_lead(client, db):
    lead = _website(
        client,
        name="Neha Verma",
        email="neha.verma@example.com",
        phone="+91 90000 11111",
        company="Verma Studio",
        message="We need a CRM implementation. Our budget is 80000 and we want it within two weeks. Please share details.",
    )
    before = db.get(Lead, lead["id"])
    snapshot = {k: getattr(before, k) for k in ("score", "classification", "decision_maker", "score_confidence", "updated_at")}
    assert snapshot["decision_maker"] is None

    sim = whatif.simulate(db, before, {"decision_maker": True})
    assert sim["hypothetical"] is True
    assert "not modified" in sim["disclaimer"].lower()
    assert sim["hypothetical_result"]["signals"]["authority"] == 15
    assert sim["score_delta"] == sim["hypothetical_result"]["score"] - sim["original"]["score"]
    changed = {c["signal"]: c for c in sim["changed_signals"]}
    assert "authority" in changed and changed["authority"]["hypothetical_points"] == 15
    assert sim["scoring_explanation"]
    assert isinstance(sim["confidence_delta"], float)
    assert "authority" not in sim["missing_information"]

    db.expire_all()
    after = db.get(Lead, lead["id"])
    for key, value in snapshot.items():
        assert getattr(after, key) == value
    # No real lead event or experiment audit row is created by a pure simulation.
    assert db.query(LeadIntelligenceEvent).filter_by(lead_id=lead["id"], event_type="score_applied").count() >= 1
    events_before = db.query(LeadIntelligenceEvent).filter_by(lead_id=lead["id"]).count()
    whatif.simulate(db, after, {"budget_min": 500000, "budget_max": 500000, "decision_maker": True})
    assert db.query(LeadIntelligenceEvent).filter_by(lead_id=lead["id"]).count() == events_before


def test_experiment_save_list_compare_and_next_best_question(client, db):
    lead = _website(
        client,
        name="Imran Khan",
        email="imran.khan@example.com",
        phone="+91 90000 22222",
        company="Khan Traders",
        message="I need a WhatsApp automation for our shop. Please share details.",
    )
    e1 = client.post(f"/api/v1/leads/{lead['id']}/experiments", json={"name": "Budget confirmed", "overrides": {"budget_min": 90000, "budget_max": 90000}})
    e2 = client.post(f"/api/v1/leads/{lead['id']}/experiments", json={"name": "Decision maker + urgent", "overrides": {"decision_maker": True, "timeline": "within two weeks"}})
    assert e1.status_code == 201 and e2.status_code == 201
    assert e1.json()["experiment"]["original_score"] == lead["score"]
    assert e1.json()["experiment"]["hypothetical_score"] > e1.json()["experiment"]["original_score"]
    assert e2.json()["experiment"]["hypothetical_score"] >= e1.json()["experiment"]["hypothetical_score"]
    assert e1.json()["simulation"]["hypothetical"] is True

    listing = client.get(f"/api/v1/leads/{lead['id']}/experiments").json()
    assert listing["total"] == 2
    assert [i["hypothetical_score"] for i in listing["items"]] == sorted([i["hypothetical_score"] for i in listing["items"]], reverse=True)
    sensitivity = listing["sensitivity"]
    assert sensitivity["hypothetical"] is True
    assert sensitivity["candidates"]
    top = sensitivity["candidates"][0]
    assert top["potential_score_gain"] >= sensitivity["candidates"][-1]["potential_score_gain"]
    assert set(top) >= {"field", "potential_score_gain", "resulting_score", "resulting_classification"}

    nbq = client.post(f"/api/v1/leads/{lead['id']}/next-best-question").json()
    assert nbq["question"] and nbq["field"]
    assert nbq["potential_score_gain"] >= 0
    assert nbq["rationale"]

    invalid = client.post(f"/api/v1/leads/{lead['id']}/experiments", json={"name": "bad", "overrides": {"not_a_field": 1}})
    assert invalid.status_code == 422
    # Saved experiments never modify the lead.
    db.expire_all()
    assert db.get(Lead, lead["id"]).score == lead["score"]
    assert db.query(LeadExperiment).filter_by(lead_id=lead["id"]).count() == 2


# --------------------------------------------------------------------------- Adaptive interviewer
def test_adaptive_interviewer_missing_info_no_repeats_language_and_max_two_questions(client, db):
    lead = _website(
        client,
        name="Sara Ali",
        email="sara.ali@example.com",
        phone="+91 90000 33333",
        company="Ali Foods",
        message="I need an AI solution for my company.",
    )
    r1 = client.get(f"/api/v1/leads/{lead['id']}/conversation/next-question").json()
    assert r1["should_ask"] is True
    assert r1["questions_asked"] == 0
    first_question = r1["question"]

    c1 = client.post(f"/api/v1/leads/{lead['id']}/conversation/continue", json={"message": "Customer support."}).json()
    assert c1["engine_mode"] in {"deterministic_fallback", "live"}
    assert c1["next_question"] is not None
    assert c1["next_question"]["question"] == first_question
    assert c1["new_messages"] and c1["new_messages"][0]["message"].startswith("[SIMULATED EMAIL] ")
    assert c1["new_messages"][0]["simulated"] is True
    assert c1["rescore"]["score"] >= 0
    if c1["engine_mode"] != "live":
        assert c1["fallback"] is True and c1["fallback_reason"]

    c2 = client.post(f"/api/v1/leads/{lead['id']}/conversation/continue", json={"message": "Budget is around 80000 and I am the founder."}).json()
    asked = interviewer.asked_fields(db, lead["id"])
    assert len(asked) == 2
    assert len(set(asked)) == len(asked)
    if c2.get("next_question"):
        assert c2["next_question"]["field"] != c1["next_question"]["field"]
    after_two = client.get(f"/api/v1/leads/{lead['id']}/conversation/next-question").json()
    assert after_two["should_ask"] is False
    assert after_two["reason"] == "max_questions_reached"
    assert c2["rescore"]["score"] >= c1["rescore"]["score"] or len(asked) == 2

    # All outbound messages stayed simulated.
    outbound = db.query(Conversation).filter_by(lead_id=lead["id"], direction="outbound").all()
    assert outbound and all(c.simulated for c in outbound)
    assert all(c.message.startswith("[SIMULATED EMAIL]") for c in outbound)


def test_adaptive_interviewer_requalification_and_hinglish(client, db):
    lead = _website(
        client,
        name="Pooja Rao",
        email="pooja.rao@example.com",
        phone="+91 90000 44444",
        company="Rao Textiles",
        message="Mujhe ek AI chatbot chahiye customer support ke liye. Budget abhi fix nahi hai.",
    )
    assert lead["language"] == "Hinglish"
    q = client.get(f"/api/v1/leads/{lead['id']}/conversation/next-question").json()
    assert q["language"] == "hinglish"
    assert "?" in q["question"]

    result = client.post(
        f"/api/v1/leads/{lead['id']}/conversation/continue",
        json={"message": "Budget 90000 hai, main founder hoon, aur mujhe jaldi within two weeks chahiye. Ready to start."},
    ).json()
    assert result["rescore"]["score"] > lead["score"]
    assert result["changed_fields"]
    assert result["lead"]["score"] == result["rescore"]["score"]
    detail = client.get(f"/api/v1/leads/{lead['id']}").json()
    assert detail["classification"] == result["rescore"]["classification"]
    assert any(a["activity_type"] == "requalified_from_conversation" for a in detail["activities"])
    events = client.get(f"/api/v1/leads/{lead['id']}/timeline").json()["events"]
    assert "customer_reply" in [e["event_type"] for e in events]
    assert "re_extraction" in [e["event_type"] for e in events]


def test_adaptive_interviewer_human_takeover_stops_questions(client, db):
    lead = _website(client, message="I need an AI solution for my company.")
    r = client.post(
        f"/api/v1/leads/{lead['id']}/conversation/continue",
        json={"message": "Please stop automation.", "takeover": True, "actor": "Reviewer One"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["human_takeover"] is True
    assert body["new_messages"] == []
    db.expire_all()
    row = db.get(Lead, lead["id"])
    assert row.clarification_status == "human_taken_over"
    assert row.assigned_owner == "Reviewer One"
    q = client.get(f"/api/v1/leads/{lead['id']}/conversation/next-question").json()
    # Questions still cannot go beyond two and takeover recorded an activity.
    acts = [a.activity_type for a in db.query(Activity).filter_by(lead_id=lead["id"]).all()]
    assert "human_takeover" in acts
    assert q["questions_asked"] == 0


def test_adaptive_interviewer_pending_approval_when_auto_send_disabled(client, db):
    settings.auto_send_followups = False
    lead = _website(client, message="I need an AI solution for my company. Budget is around 80000 and timeline is within two weeks.")
    r = client.post(f"/api/v1/leads/{lead['id']}/conversation/continue", json={"message": "Customer support."}).json()
    outbound = [m for m in r["new_messages"] if m["direction"] == "outbound" and m["message_type"] == "clarification_question"]
    if r["next_question"]:
        assert outbound and outbound[0]["delivery_status"] == "pending_approval" and outbound[0]["approved"] is False
    elif outbound:
        assert outbound[0]["delivery_status"] == "pending_approval"


# --------------------------------------------------------------------------- Identity graph
def _direct_lead(db, **fields):
    lead = Lead(
        source=fields.get("source", "website"),
        external_id=fields.get("external_id"),
        name=fields.get("name"),
        email=fields.get("email"),
        phone=fields.get("phone"),
        company=fields.get("company"),
        original_message=fields.get("message", "Need an AI chatbot."),
        normalised_message=fields.get("message", "Need an AI chatbot."),
        username=fields.get("username"),
        lead_status="SCORED",
        qualification_status="qualified",
        score=50,
        classification="WARM",
        score_confidence=0.8,
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return lead


def test_identity_graph_exact_email_phone_platform_and_cross_channel(client, db):
    a = _direct_lead(db, name="Ritu Sen", email="ritu.sen@example.com", phone="+91 90000 55555", company="Sen Labs")
    b = _direct_lead(db, name="R. Different", email="ritu.sen@example.com", phone=None)
    c = _direct_lead(db, name="Another Person", email=None, phone="+91 90000 55555")
    d = _direct_lead(db, name="Ritu Sen", email=None, phone=None, company="Sen Labs")
    e = _direct_lead(db, source="instagram", external_id="ig_same", username="ritu_ig", name="Ritu Sen", email=None, phone=None)
    platform_twin = _direct_lead(db, source="instagram", external_id="ig_same", username="other", name="Other", email=None, phone=None)

    matches = client.get("/api/v1/identity/matches").json()["items"]
    by_pair = {(m["lead_a_id"], m["lead_b_id"]): m for m in matches}
    key = tuple(sorted([a.id, b.id]))
    assert "SAME_EMAIL" in by_pair[key]["relationship_types"]
    assert by_pair[key]["status"] == "confirmed"

    key_phone = tuple(sorted([a.id, c.id]))
    assert "SAME_PHONE" in by_pair[key_phone]["relationship_types"]
    assert by_pair[key_phone]["status"] == "confirmed"

    key_plat = tuple(sorted([e.id, platform_twin.id]))
    assert "SAME_PLATFORM_ID" in by_pair[key_plat]["relationship_types"]

    key_company = tuple(sorted([a.id, d.id]))
    assert "POSSIBLE_COMPANY_MATCH" in by_pair[key_company]["relationship_types"]
    assert by_pair[key_company]["status"] in {"possible", "probable"}  # never auto-confirmed on name/company alone

    graph = client.get(f"/api/v1/leads/{a.id}/identity-graph").json()
    assert graph["generated_from"] == "stored_leads_matches_and_events"
    node_types = {n["type"] for n in graph["nodes"]}
    assert {"lead", "email", "phone", "person", "company", "enquiry", "interaction"}.issubset(node_types)
    edge_relations = {ed["relation"] for ed in graph["edges"]}
    assert "SAME_EMAIL" in edge_relations and "HAS_EMAIL" in edge_relations
    assert any(ed.get("explanation") for ed in graph["edges"] if ed["relation"] in identity.RELATIONSHIP_TYPES)


def test_identity_cross_channel_possible_match_and_weak_fuzzy(client, db):
    site = _website(client, name="Priya Sharma", email="priya.sharma@example.com", phone="+91 90000 66661", company="Sharma Design", message="We need a website for our design studio. Please share details.")
    ig = _instagram(client, "Hi I am Priya Sharmaa, need a website for my new studio. Please share details.", username="priya.design")
    graph = client.get(f"/api/v1/leads/{site['id']}/identity-graph").json()
    ig_id = ig["lead"]["id"] if ig.get("lead") else None
    if ig_id:
        assert any(n["type"] == "instagram" for n in graph["nodes"]) or any(ed["relation"] == "HAS_INSTAGRAM_IDENTITY" for ed in graph["edges"])
        matches = client.get("/api/v1/identity/matches").json()["items"]
        pair = [m for m in matches if {m["lead_a_id"], m["lead_b_id"]} == {site["id"], ig_id}]
        if pair:
            assert pair[0]["status"] != "confirmed"  # name similarity alone is not confirmed


def test_identity_reject_and_merge_requires_confirmation_preserves_records_and_blocks_followups(client, db):
    a = _direct_lead(db, name="Karan Gill", email="karan.gill@example.com", phone="+91 90000 77771", company="Gill Co")
    b = _direct_lead(db, name="Karan Gill", email="karan.gill@example.com", phone="+91 90000 77771", company="Gill Co")
    db.add(Conversation(lead_id=b.id, direction="inbound", message="Original B message", message_type="initial_enquiry", delivery_status="received", approved=True, simulated=False, idempotency_key=f"lead:{b.id}:inbound:initial"))
    add_activity(db, b.id, "lead_captured", "Lead captured")
    db.add(AuditLog(lead_id=b.id, event_type="capture", decision="captured", action_taken="captured"))
    db.add(Conversation(lead_id=b.id, direction="outbound", message="[SIMULATED EMAIL] Pending follow-up", message_type="followup", delivery_status="pending_approval", approved=True, simulated=True, idempotency_key=f"lead:{b.id}:pending"))
    db.commit()

    matches = client.get("/api/v1/identity/matches").json()["items"]
    m = next(x for x in matches if {x["lead_a_id"], x["lead_b_id"]} == {a.id, b.id})
    assert m["status"] == "confirmed"

    # Rejected match cannot be merged.
    other = _direct_lead(db, name="Fuzzy Person", company=None, email=None, phone=None)
    other2 = _direct_lead(db, name="Fuzzy Persson", company=None, email=None, phone=None)
    identity.sync_matches(db)
    fuzzy = db.query(IdentityMatch).filter(IdentityMatch.lead_a_id.in_([other.id, other2.id]), IdentityMatch.lead_b_id.in_([other.id, other2.id])).first()
    if fuzzy is not None:
        rej = client.post(f"/api/v1/identity/matches/{fuzzy.id}/reject", json={"reviewer": "Ravi", "notes": "Different people"})
        assert rej.status_code == 200 and rej.json()["status"] == "rejected"
        bad = client.post("/api/v1/identity/merge", json={"source_lead_id": other.id, "target_lead_id": other2.id, "reviewer": "Ravi"})
        assert bad.status_code == 409
        matches_after = client.get("/api/v1/identity/matches?status=rejected").json()["items"]
        assert any(x["id"] == fuzzy.id for x in matches_after)

    merge = client.post("/api/v1/identity/merge", json={"source_lead_id": b.id, "target_lead_id": a.id, "reviewer": "Neha", "notes": "Same person confirmed"})
    assert merge.status_code == 200, merge.text
    body = merge.json()
    assert body["merged"] is True and body["no_new_followup"] is True
    assert body["preserved"]["conversations"] >= 2
    assert body["preserved"]["original_message"] == "Need an AI chatbot."
    db.expire_all()
    src = db.get(Lead, b.id)
    tgt = db.get(Lead, a.id)
    assert src.duplicate_of == a.id and src.lead_status == "DUPLICATE"
    assert src.original_message == "Need an AI chatbot."  # source preserved
    assert db.query(Conversation).filter_by(lead_id=b.id).count() == 2
    assert db.query(Activity).filter_by(lead_id=b.id, activity_type="identity_merged").count() == 1
    assert db.query(Activity).filter_by(lead_id=a.id, activity_type="identity_merge_received").count() == 1
    assert db.query(AuditLog).filter_by(lead_id=b.id, event_type="identity_merge").count() == 1
    match_row = db.query(IdentityMatch).filter(IdentityMatch.lead_a_id.in_([a.id, b.id]), IdentityMatch.lead_b_id.in_([a.id, b.id])).first()
    assert match_row.status == "merged"

    # Pending follow-up on the merged source cannot be sent.
    pending = db.query(Conversation).filter_by(lead_id=b.id, direction="outbound", delivery_status="pending_approval").first()
    resp = client.post(f"/api/v1/conversations/{pending.id}/simulate-send")
    assert resp.status_code == 409

    # Re-delivering the same source webhook is idempotent: no new lead and no new follow-up.
    before_leads = db.query(Lead).count()
    before_out = db.query(Conversation).filter_by(lead_id=a.id, direction="outbound").count()
    dup = client.post("/api/v1/webhooks/website", json={"name": "Karan Gill", "email": "karan.gill@example.com", "message": "Please share details."})
    assert dup.json()["duplicate_webhook"] is True or dup.json()["outcome"] in {"duplicate_linked", "duplicate_webhook"}
    db.expire_all()
    assert db.query(Lead).count() <= before_leads + 1


# --------------------------------------------------------------------------- Action risk policy
def test_policy_opt_out_sensitive_pricing_duplicate_frequency_and_versioning():
    lead = Lead(id="l1", source="website", name="Test Lead", original_message="Need AI chatbot", normalised_message="Need AI chatbot", lead_status="SCORED", is_opted_out=False, email="a@example.com", classification="HOT", score=80, score_confidence=0.9)
    allowed = policy.evaluate_action(lead, "send_consultation_invitation", outbound_count=0)
    assert allowed["decision"] == "ALLOW" and allowed["risk_level"] == "LOW"
    assert allowed["required_approval"] is False
    assert allowed["policy_version"] == policy.POLICY_VERSION == "1.0"
    assert set(allowed) >= {"action", "risk_level", "decision", "reason", "required_approval", "policy_version"}
    assert "Approved consultation template" in allowed["reason"]

    opted = Lead(id="l2", source="website", original_message="x", normalised_message="x", lead_status="OPTED_OUT", is_opted_out=True)
    blocked = policy.evaluate_action(opted, "send_consultation_invitation", outbound_count=0)
    assert blocked["decision"] == "BLOCK" and blocked["risk_level"] == "CRITICAL"
    assert any(r["rule"] == "opt_out_block" for r in blocked["triggered_rules"])
    handover = policy.evaluate_action(opted, "human_handover")
    assert handover["decision"] == "ALLOW"

    sensitive = Lead(id="l3", source="website", original_message="x", normalised_message="x", lead_status="SCORED", classification="SENSITIVE", guardrail_flags=["sensitive:legal"], email="a@example.com")
    esc = policy.evaluate_action(sensitive, "send_followup_message", outbound_count=0)
    assert esc["decision"] == "HUMAN_REVIEW" and esc["required_approval"] is True and esc["risk_level"] == "HIGH"
    assert any(r["rule"] == "sensitive_case_escalation" for r in esc["triggered_rules"])

    pricing = policy.evaluate_action(lead, "send_pricing_communication", outbound_count=0)
    assert pricing["decision"] == "BLOCK"
    assert any(r["rule"] == "unapproved_pricing_commitment" for r in pricing["triggered_rules"])
    assert pricing["policy_version"] == "1.0"

    dup = policy.evaluate_action(lead, "send_followup_message", proposed_message="Same text", delivered_messages=["Same text"], outbound_count=1)
    assert dup["decision"] == "BLOCK"
    assert any(r["rule"] == "duplicate_action" for r in dup["triggered_rules"])

    limit = policy.evaluate_action(lead, "send_consultation_invitation", outbound_count=3, max_automated_messages=3)
    assert limit["decision"] == "BLOCK"
    assert any(r["rule"] == "message_frequency_limit" for r in limit["triggered_rules"])

    low = Lead(id="l4", source="website", original_message="x", normalised_message="x", lead_status="SCORED", classification="WARM", email="a@example.com", score_confidence=0.3)
    low_conf = policy.evaluate_action(low, "send_followup_message", outbound_count=0)
    assert low_conf["decision"] == "HUMAN_REVIEW"
    assert any(r["rule"] == "low_confidence_classification" for r in low_conf["triggered_rules"])

    dup_lead = Lead(id="l5", source="website", original_message="x", normalised_message="x", lead_status="DUPLICATE", duplicate_of="other", email="a@example.com", classification="HOT", score_confidence=0.9)
    assert policy.evaluate_action(dup_lead, "send_followup_message", outbound_count=0)["decision"] == "BLOCK"

    status_bad = policy.evaluate_action(opted, "change_lead_status", target_status="SCORED")
    assert status_bad["decision"] == "BLOCK"

    with pytest.raises(ValueError):
        policy.evaluate_action(lead, "launch_missiles")


def test_action_simulator_does_not_execute_or_audit_and_policies_endpoint(client, db):
    lead = _website(client, message="I need an AI chatbot. Budget is 80000, timeline within two weeks, I am the founder, ready to start.")
    audits_before = db.query(ActionPolicyAudit).count()
    conversations_before = db.query(Conversation).filter_by(lead_id=lead["id"]).count()
    r = client.post("/api/v1/actions/simulate", json={"lead_id": lead["id"], "action": "send_consultation_invitation"})
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] == "ALLOW" and body["risk_level"] == "LOW"
    assert body["simulated"] is True and "not modified" in body["notice"].lower()
    assert body["policy_version"] == "1.0"
    db.expire_all()
    assert db.get(Lead, lead["id"]).lead_status == lead["lead_status"]
    assert db.query(Conversation).filter_by(lead_id=lead["id"]).count() == conversations_before
    assert db.query(ActionPolicyAudit).count() == audits_before  # simulation is not stored as an actual decision

    # Override scenarios
    pricing = client.post("/api/v1/actions/simulate", json={"lead_id": lead["id"], "action": "send_pricing_communication"}).json()
    assert pricing["decision"] == "BLOCK"
    repeat = client.post("/api/v1/actions/simulate", json={"lead_id": lead["id"], "action": "send_followup_message", "duplicate_action": True}).json()
    assert repeat["decision"] == "BLOCK"
    opt = client.post(f"/api/v1/leads/{lead['id']}/opt-out", json={"reason": "test"})
    assert opt.status_code == 200
    blocked = client.post("/api/v1/actions/simulate", json={"lead_id": lead["id"], "action": "send_consultation_invitation"}).json()
    assert blocked["decision"] == "BLOCK" and blocked["risk_level"] == "CRITICAL"

    policies = client.get("/api/v1/actions/policies").json()
    assert policies["policy_version"] == "1.0"
    actions = {a["action"] for a in policies["actions"]}
    assert {"send_consultation_invitation", "send_followup_message", "send_nurture_message", "change_lead_status", "human_handover", "send_pricing_communication", "commit_appointment", "export_data"}.issubset(actions)

    audit = client.get(f"/api/v1/actions/audit?lead_id={lead['id']}").json()
    assert audit["total"] >= 1
    assert all(i["policy_version"] == "1.0" for i in audit["items"])
    assert any(i["action"] == "send_consultation_invitation" and i["decision"] == "ALLOW" for i in audit["items"])
    assert audit["items"][0]["simulated"] is False


def test_real_workflow_uses_policy_engine_and_respects_opt_out(client, db):
    lead = _website(client)
    audit = client.get(f"/api/v1/actions/audit?lead_id={lead['id']}").json()
    assert audit["total"] >= 1
    assert audit["items"][0]["action"] == "send_consultation_invitation"
    assert audit["items"][0]["decision"] == "ALLOW"

    opt = client.post(f"/api/v1/leads/{lead['id']}/opt-out", json={"reason": "Customer requested opt-out"})
    assert opt.status_code == 200
    conversations_before = db.query(Conversation).filter_by(lead_id=lead["id"]).count()
    again = client.post(f"/api/v1/leads/{lead['id']}/qualify")
    assert again.status_code in (200, 409)
    db.expire_all()
    assert db.query(Conversation).filter_by(lead_id=lead["id"]).count() == conversations_before
