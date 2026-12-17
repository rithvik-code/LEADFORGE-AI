"""Run the LEADFORGE AI evaluation harness.

Usage (from the project root):
    python -m evaluation.scripts.run_evaluation
    python -m evaluation.scripts.run_evaluation --prompt v2 --dataset v1
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
for path in (str(ROOT), str(BACKEND)):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.core.config import settings  # noqa: E402
from app.database.init_db import init_db  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.services.evaluation_service import run_evaluation  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run LEADFORGE AI evaluation on the labelled synthetic dataset.")
    parser.add_argument("--prompt", choices=["v1", "v2", "both"], default="both", help="Prompt version(s) to compare.")
    parser.add_argument("--dataset", default="v1", help="Dataset version (leads_<version>.json).")
    parser.add_argument("--no-reports", action="store_true", help="Do not write files under evaluation/results and reports.")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()
    try:
        result = run_evaluation(db, prompt_version=args.prompt, dataset_version=args.dataset, write_reports=not args.no_reports, update_docs=not args.no_reports)
    finally:
        db.close()

    print("\nLEADFORGE AI evaluation complete")
    print(f"Engine mode: {result['engine_mode']}")
    if result.get("fallback_warning"):
        print("WARNING: " + result["fallback_warning"])
    for run in result["runs"]:
        m = run["metrics"]
        print(
            f"- Run #{run['id']} prompt {run['prompt_version']}: accuracy={m.get('accuracy')} hot_recall={m.get('hot_recall')} "
            f"hot_precision={m.get('hot_precision')} extraction={m.get('extraction_accuracy')} routing={m.get('routing_correctness')} "
            f"duplicates={m.get('duplicate_handling_correctness')} guardrails={m.get('guardrail_correctness')} failures={m.get('failure_count')}"
        )
    print("\nPrompt comparison:")
    print(json.dumps(result["comparison"]["rows"], indent=2, default=str))
    if result.get("report_paths"):
        print("\nReport files:")
        print(json.dumps(result["report_paths"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
