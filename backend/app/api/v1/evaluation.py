"""Evaluation Lab endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.database.session import get_db
from app.models.entities import EvaluationRun
from app.schemas import EvaluationOut, EvaluationRunListOut, EvaluationRunRequest
from app.services.evaluation_service import load_dataset, run_evaluation
from app.services.serializers import evaluation_out

router = APIRouter(prefix="/evaluation", tags=["evaluation"], dependencies=[Depends(require_admin)])


@router.post("/run", summary="Run the real workflow evaluation on the labelled synthetic dataset")
def run_eval(
    payload: EvaluationRunRequest = Body(default=EvaluationRunRequest()),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return run_evaluation(db, prompt_version=payload.prompt_version, dataset_version=payload.dataset_version, write_reports=True)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/runs", response_model=EvaluationRunListOut, summary="List stored evaluation runs")
def list_runs(
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
    prompt_version: str | None = Query(default=None, pattern="^(v1|v2)$"),
) -> dict:
    query = db.query(EvaluationRun).order_by(EvaluationRun.id.desc())
    if prompt_version:
        query = query.filter(EvaluationRun.prompt_version == prompt_version)
    rows = query.limit(limit).all()
    total = db.query(EvaluationRun).count()
    # List view omits the per-case array to keep the payload small; detail endpoint returns everything.
    items = [evaluation_out(run) for run in rows]
    for item in items:
        item["metrics"].pop("cases", None)
    return {"items": items, "total": total}


@router.get("/runs/{run_id}", response_model=EvaluationOut, summary="Get one evaluation run with metrics, confusion matrix and failure analysis")
def get_run(run_id: int, db: Session = Depends(get_db)) -> dict:
    run = db.get(EvaluationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Evaluation run not found")
    return evaluation_out(run)


@router.get("/dataset", summary="Return the version-controlled synthetic evaluation dataset")
def get_dataset(version: str = Query(default="v1", max_length=20)) -> dict:
    try:
        dataset = load_dataset(version)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    category_counts: dict[str, dict] = {}
    for case in dataset["cases"]:
        key = case["category"]
        bucket = category_counts.setdefault(key, {"label": case.get("category_label", key), "count": 0})
        bucket["count"] += 1
    return {
        "version": dataset["version"],
        "name": dataset["name"],
        "synthetic": dataset["synthetic"],
        "notice": dataset.get("notice"),
        "matching_rules": dataset.get("matching_rules"),
        "case_count": len(dataset["cases"]),
        "category_counts": category_counts,
        "cases": dataset["cases"],
    }
