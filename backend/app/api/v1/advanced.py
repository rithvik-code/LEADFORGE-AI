"""Advanced intelligence endpoints: digital twin, what-if, adaptive interviewer, identity graph, action policy."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.database.session import get_db
from app.models.entities import ActionPolicyAudit, Conversation, IdentityMatch, Lead, LeadExperiment
from app.schemas_advanced import (
    ActionSimulateRequest,
    ActionSimulateResponse,
    ConversationContinueRequest,
    ExperimentCreate,
    IdentityMergeRequest,
    IdentityReviewRequest,
)
from app.services import identity, intelligence, interviewer, policy, whatif

router = APIRouter(dependencies=[Depends(require_admin)])


def _lead(db: Session, lead_id: str) -> Lead:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


# --------------------------------------------------------------------------- Digital twin
@router.get("/leads/{lead_id}/intelligence", tags=["intelligence"], summary="Lead digital twin with facts, history and summary")
def get_intelligence(lead_id: str, db: Session = Depends(get_db)) -> dict:
    return intelligence.intelligence(db, _lead(db, lead_id))


@router.get("/leads/{lead_id}/timeline", tags=["intelligence"], summary="Append-only timestamped lead event timeline")
def get_timeline(lead_id: str, db: Session = Depends(get_db)) -> dict:
    lead = _lead(db, lead_id)
    events = intelligence.timeline(db, lead)
    return {"lead_id": lead.id, "immutable": True, "total": len(events), "events": events}


# --------------------------------------------------------------------------- What-if simulator
@router.post("/leads/{lead_id}/experiments", tags=["intelligence"], status_code=201, summary="Run and save a hypothetical what-if experiment (never modifies the lead)")
def create_experiment(lead_id: str, payload: ExperimentCreate, db: Session = Depends(get_db)) -> dict:
    lead = _lead(db, lead_id)
    overrides = payload.overrides.model_dump(exclude_unset=True)
    try:
        simulation = whatif.simulate(db, lead, overrides)
    except whatif.SimulationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    name = payload.name or "Scenario"
    experiment = whatif.save_experiment(db, lead, name, overrides, created_by=payload.created_by or "reviewer")
    return {"experiment": whatif.experiment_out(experiment), "simulation": simulation, "lead_modified": False}


@router.get("/leads/{lead_id}/experiments", tags=["intelligence"], summary="List saved what-if experiments and sensitivity analysis")
def list_experiments(lead_id: str, db: Session = Depends(get_db)) -> dict:
    lead = _lead(db, lead_id)
    rows = db.query(LeadExperiment).filter(LeadExperiment.lead_id == lead.id).order_by(LeadExperiment.id.desc()).all()
    return {
        "lead_id": lead.id,
        "items": [whatif.experiment_out(r) for r in rows],
        "total": len(rows),
        "sensitivity": whatif.sensitivity(db, lead),
        "next_best_question": whatif.next_best_question(db, lead),
    }


@router.post("/leads/{lead_id}/next-best-question", tags=["intelligence"], summary="Identify the highest-impact missing question")
def next_best_question(lead_id: str, db: Session = Depends(get_db)) -> dict:
    lead = _lead(db, lead_id)
    return whatif.next_best_question(db, lead)


# --------------------------------------------------------------------------- Adaptive interviewer
@router.post("/leads/{lead_id}/conversation/continue", tags=["intelligence"], summary="Receive a customer answer, re-extract, re-score and choose the next adaptive question")
def continue_conversation(lead_id: str, payload: ConversationContinueRequest, db: Session = Depends(get_db)) -> dict:
    lead = _lead(db, lead_id)
    try:
        return interviewer.continue_conversation(
            db,
            lead,
            payload.message,
            simulate_send=payload.simulate_send,
            takeover=payload.takeover,
            actor=payload.actor,
        )
    except interviewer.InterviewerError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/leads/{lead_id}/conversation/next-question", tags=["intelligence"], summary="Preview the next adaptive question without changing the lead")
def preview_question(lead_id: str, db: Session = Depends(get_db)) -> dict:
    lead = _lead(db, lead_id)
    return interviewer.next_question(db, lead)


@router.post("/leads/{lead_id}/conversation/reset-cycle", tags=["intelligence"], summary="Reset the two-question cycle for a new qualification round")
def reset_cycle(lead_id: str, db: Session = Depends(get_db)) -> dict:
    lead = _lead(db, lead_id)
    return {"decision": interviewer.reset_cycle(db, lead)}


# --------------------------------------------------------------------------- Identity graph
@router.get("/leads/{lead_id}/identity-graph", tags=["identity"], summary="Identity graph around one lead, built from stored relationships")
def lead_graph(lead_id: str, db: Session = Depends(get_db)) -> dict:
    return identity.build_graph(db, _lead(db, lead_id))


@router.get("/identity/graph", tags=["identity"], summary="Global identity graph of recent leads")
def global_graph(db: Session = Depends(get_db)) -> dict:
    return identity.build_graph(db, None)


@router.get("/identity/matches", tags=["identity"], summary="List weighted identity match candidates")
def list_matches(
    status: Optional[str] = Query(default=None, pattern="^(confirmed|probable|possible|rejected|merged)$"),
    min_confidence: float = Query(default=0.0, ge=0, le=1),
    db: Session = Depends(get_db),
) -> dict:
    items = identity.list_matches(db, status=status, min_confidence=min_confidence)
    return {"items": items, "total": len(items), "relationship_weights": identity.RELATIONSHIP_WEIGHTS, "relationship_types": identity.RELATIONSHIP_TYPES}


@router.post("/identity/matches/{match_id}/confirm", tags=["identity"], summary="Confirm a cross-channel identity match")
def confirm_match(match_id: int, payload: IdentityReviewRequest, db: Session = Depends(get_db)) -> dict:
    try:
        return identity.review_match(db, match_id, action="confirm", reviewer=payload.reviewer, notes=payload.notes)
    except identity.IdentityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/identity/matches/{match_id}/reject", tags=["identity"], summary="Reject a cross-channel identity match")
def reject_match(match_id: int, payload: IdentityReviewRequest, db: Session = Depends(get_db)) -> dict:
    try:
        return identity.review_match(db, match_id, action="reject", reviewer=payload.reviewer, notes=payload.notes)
    except identity.IdentityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/identity/merge", tags=["identity"], summary="Merge a confirmed source lead into a canonical lead, preserving all records")
def merge(payload: IdentityMergeRequest, db: Session = Depends(get_db)) -> dict:
    try:
        return identity.merge_leads(db, payload.source_lead_id, payload.target_lead_id, reviewer=payload.reviewer, notes=payload.notes)
    except identity.IdentityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# --------------------------------------------------------------------------- Action risk simulator
@router.post("/actions/simulate", tags=["actions"], response_model=ActionSimulateResponse, summary="Simulate an action policy decision without executing or modifying anything")
def simulate_action(payload: ActionSimulateRequest, db: Session = Depends(get_db)) -> dict:
    lead = _lead(db, payload.lead_id)
    outbound = db.query(Conversation).filter(Conversation.lead_id == lead.id, Conversation.direction == "outbound").all()
    delivered = [c.message for c in outbound if c.delivery_status in {"simulated", "sent", "delivered"}]
    proposed = payload.proposed_message
    if proposed is None and payload.action in policy.APPROVED_TEMPLATES:
        message_type = payload.message_type or policy.APPROVED_TEMPLATES[payload.action]
        proposed = f"[SIMULATED] Proposed {payload.action} ({message_type}) for lead {lead.name or lead.id[:8]}"
    try:
        decision = policy.evaluate_action(
            lead,
            payload.action,
            message_type=payload.message_type,
            proposed_message=proposed,
            approved_template=payload.approved_template,
            outbound_count=len(outbound),
            duplicate_action=payload.duplicate_action,
            human_approved=payload.human_approved,
            target_status=payload.target_status,
            delivered_messages=delivered,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    decision["simulated"] = True
    decision["notice"] = "Simulation only. No action was executed and the lead was not modified."
    return decision


@router.get("/actions/policies", tags=["actions"], summary="Action catalog, policy version and deterministic rules")
def get_policies() -> dict:
    return policy.policies_payload()


@router.get("/actions/audit", tags=["actions"], summary="Audit log of real action-policy decisions")
def get_action_audit(
    lead_id: Optional[str] = None,
    decision: Optional[str] = Query(default=None, pattern="^(ALLOW|HUMAN_REVIEW|BLOCK)$"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    query = db.query(ActionPolicyAudit)
    if lead_id:
        query = query.filter(ActionPolicyAudit.lead_id == lead_id)
    if decision:
        query = query.filter(ActionPolicyAudit.decision == decision)
    total = query.count()
    rows = query.order_by(ActionPolicyAudit.id.desc()).limit(limit).all()
    return {"items": [policy.policy_audit_out(r) for r in rows], "total": total, "policy_version": policy.POLICY_VERSION}
