"""
EXPERIMENT: cost and latency per lead for the full live pipeline
(Qualification -> Outreach -> Governance) on the HOT sample lead.

  python measure_pipeline.py --runs 5    # writes pipeline_cost.json; needs the full requirements.txt
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

from metering import Meter, totals

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src" / "lead_intelligence"))


def main() -> int:
    p = argparse.ArgumentParser(description="Cost and latency per lead (experiment)")
    p.add_argument("--runs", type=int, default=5)
    args = p.parse_args()
    if args.runs < 1:
        p.error("--runs must be at least 1")

    from agents import governance, outreach, qualification  # also loads .env
    from test_pipeline import SAMPLE_LEADS

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set; nothing run, no results written.", file=sys.stderr)
        return 1
    meters = {}
    for name, module in (("qualification", qualification), ("outreach", outreach), ("governance", governance)):
        meters[name] = module.call_claude = Meter(module.call_claude)
    lead = next(v for k, v in SAMPLE_LEADS.items() if k.startswith("HOT"))

    runs = []
    for i in range(args.runs):
        for m in meters.values():
            m.calls.clear()
        error = None
        try:
            draft = outreach.run_outreach(lead, qualification.run_qualification(lead))
            governance.run_governance(draft, lead)
        except (RuntimeError, json.JSONDecodeError) as exc:  # known agent failures; still billed
            error = f"{type(exc).__name__}: {exc}"
        steps = {name: totals(m.calls) for name, m in meters.items()}
        whole = totals([c for m in meters.values() for c in m.calls])
        runs.append({"error": error, "steps": steps, "total": whole})
        print(f"run {i + 1}: {whole['seconds']} s, ${whole['cost_usd']}, error={error}")

    done = [r["total"] for r in runs if r["error"] is None]
    costs = [t["cost_usd"] for t in done if t["cost_usd"] is not None]
    summary = {
        "completed_runs": len(done), "of": len(runs),
        "median_seconds": round(statistics.median(t["seconds"] for t in done), 2) if done else None,
        "mean_cost_usd": round(statistics.mean(costs), 6) if costs else None,
        "note": "One sample lead. Seconds are API time only (no RAG or model loading).",
    }
    print(summary)
    (HERE / "pipeline_cost.json").write_text(json.dumps({
        "experiment": True, "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": summary, "runs": runs}, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
