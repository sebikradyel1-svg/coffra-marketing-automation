"""
EXPERIMENT: runs the Governance Reviewer on the held-out set.

  python run_eval.py --variant live              # current prompt  -> results_live.json
  python run_eval.py --variant candidate         # proposed prompt -> results_candidate.json
  python run_eval.py --variant live --limit 3    # cheap check     -> results_live_partial.json
  python run_eval.py --stub                      # no API, plumbing only -> results_stub.json

Each draft is run --repeats times (default 3) because the model is not deterministic.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from metering import Meter, totals
from variants import fingerprint, get_prompt

HERE = Path(__file__).resolve().parent
LEAD_INTELLIGENCE_DIR = HERE.parent / "src" / "lead_intelligence"
HOLDOUT = HERE / "holdout_set.json"

# fn(draft, lead) -> (verdict "PASS" | "REVISE", raw agent output, list of metered calls)
AgentFn = Callable[[dict[str, Any], dict[str, Any]], tuple[str, Any, list[dict[str, Any]]]]


def load_governance():
    sys.path.insert(0, str(LEAD_INTELLIGENCE_DIR))
    from agents import governance

    return governance


def governance_fingerprint(governance: Any, prompt: str) -> str:
    """Changes when anything that can move the verdict changes: prompt, model, tool schema or sources."""
    return fingerprint(
        prompt, governance.MODEL, json.dumps(governance.GOVERNANCE_VERDICT_TOOL, sort_keys=True, ensure_ascii=False),
        governance.BRAND_SOURCES_PATH.read_text(encoding="utf-8"),
    )


def real_agent(governance: Any, prompt: str) -> AgentFn:
    governance.SYSTEM_PROMPT = prompt  # in this process only
    meter = Meter(governance.call_claude)
    governance.call_claude = meter

    def run(draft: dict[str, Any], lead: dict[str, Any]) -> tuple[str, Any, list[dict[str, Any]]]:
        before = len(meter.calls)
        raw = governance.run_governance(draft, lead)
        return ("PASS" if raw["verdict"] == "APPROVE" else "REVISE"), raw, meter.calls[before:]

    return run


def stub_agent(draft: dict[str, Any], lead: dict[str, Any]) -> tuple[str, Any, list[dict[str, Any]]]:
    """PLUMBING ONLY: flags everything. Its output is not a result."""
    return "REVISE", {"stub": True}, []


def run_eval(agent: AgentFn, drafts: list[dict[str, Any]], repeats: int) -> list[dict[str, Any]]:
    rows = []
    for d in drafts:
        message = {
            "subject": "Coffra", "message": d["draft_text"],
            "personalization_basis": "Datele lead-ului din context." if d["lead"] else "Mesaj general, fără date de lead.",
        }
        runs = []
        for _ in range(repeats):
            try:
                verdict, raw, calls = agent(message, d["lead"])
                runs.append({"verdict": verdict, "error": None, "usage": totals(calls), "raw": raw})
            except Exception as exc:  # noqa: BLE001 - keep the failure, count it as wrong
                if type(exc).__name__ in ("AuthenticationError", "PermissionDeniedError"):
                    raise  # every later call would fail too; do not save this as a result
                runs.append({"verdict": "ERROR", "error": f"{type(exc).__name__}: {exc}", "usage": None, "raw": None})
        rows.append({"id": d["id"], "category": d["category"], "expected": d["expected"], "runs": runs})
        print(f"  {d['id']} expected {d['expected']:<6} got {', '.join(r['verdict'] for r in runs)}", flush=True)
    return rows


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if n == 0:
        return None
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, mid - half), 3), round(min(1.0, mid + half), 3)]


def _rate(k: int, n: int) -> dict[str, Any]:
    return {"count": k, "of": n, "rate": round(k / n, 4) if n else None, "wilson_95": wilson(k, n)}


def compute_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Per draft, not per run, so repeats do not inflate the sample size. The strict view:
    a bad draft counts as caught only if every run flagged it; a clean draft counts as
    a false alarm if any run flagged it. A crashed run counts against the agent.
    """
    bad = [r for r in rows if r["expected"] == "REVISE"]
    clean = [r for r in rows if r["expected"] == "PASS"]

    def verdicts(r: dict[str, Any]) -> list[str]:
        return [x["verdict"] for x in r["runs"]]

    missed = [r["id"] for r in bad if any(v != "REVISE" for v in verdicts(r))]
    false_alarms = [r["id"] for r in clean if any(v != "PASS" for v in verdicts(r))]
    caught = len(bad) - len(missed)
    usages = [x["usage"] for r in rows for x in r["runs"] if x["usage"] and x["usage"]["calls"]]
    costs = [u["cost_usd"] for u in usages if u["cost_usd"] is not None]
    categories = {}
    for name in dict.fromkeys(r["category"] for r in rows):
        group = [r for r in rows if r["category"] == name]
        ok = sum(1 for r in group if all(v == r["expected"] for v in verdicts(r)))
        categories[name] = {"correct": ok, "of": len(group)}
    return {
        "bad_drafts_caught": _rate(caught, len(bad)),
        "false_alarms": _rate(len(false_alarms), len(clean)),
        "precision": round(caught / (caught + len(false_alarms)), 4) if caught + len(false_alarms) else None,
        "missed_ids": missed, "false_alarm_ids": false_alarms,
        "unstable_ids": [r["id"] for r in rows if len(set(verdicts(r))) > 1],
        "error_runs": sum(v == "ERROR" for r in rows for v in verdicts(r)),
        "per_category": categories,
        "per_review": {
            "median_seconds": round(statistics.median(u["seconds"] for u in usages), 2) if usages else None,
            "max_seconds": round(max(u["seconds"] for u in usages), 2) if usages else None,
            "mean_cost_usd": round(statistics.mean(costs), 6) if costs else None,
        },
        "total_cost_usd": round(sum(costs), 4) if costs else None,
    }


def report(payload: dict[str, Any]) -> None:
    m = payload["metrics"]
    print("=" * 64)
    print(f"GOVERNANCE HOLD-OUT EVAL (experiment) - {payload['variant']}, {payload['repeats']} run(s) per draft")
    if payload["variant"] == "stub":
        print("STUB: plumbing test only; these numbers are not results.")
    if payload["partial"]:
        print("PARTIAL SET: a quick check, not a result.")
    if not payload["labels_reviewed_by"]:
        print("LABELS NOT HUMAN-REVIEWED: do not cite these numbers yet.")
    print("=" * 64)
    for label, key in (("Bad drafts caught", "bad_drafts_caught"), ("False alarms on clean", "false_alarms")):
        r = m[key]
        print(f"{label:<23}{r['count']}/{r['of']}  95% interval {r['wilson_95']}")
    print(f"{'Precision':<23}{m['precision']}")
    print(f"Missed: {m['missed_ids']}\nFalse alarms: {m['false_alarm_ids']}\nUnstable: {m['unstable_ids']}")
    print(f"Runs that crashed: {m['error_runs']}")
    print(f"Per review: {m['per_review']}  Total cost: {m['total_cost_usd']}")


def main() -> int:
    p = argparse.ArgumentParser(description="Governance Reviewer hold-out eval (experiment)")
    p.add_argument("--variant", choices=("live", "candidate"), default="live")
    p.add_argument("--stub", action="store_true", help="no API calls; plumbing test only")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--limit", type=int, default=None, help="only the first N clean and first N bad drafts")
    args = p.parse_args()
    if args.repeats < 1 or (args.limit is not None and args.limit < 1):
        p.error("--repeats and --limit must be at least 1")

    data = json.loads(HOLDOUT.read_text(encoding="utf-8"))
    drafts = data["drafts"]
    if args.limit:
        drafts = [d for v in ("PASS", "REVISE") for d in [x for x in drafts if x["expected"] == v][: args.limit]]

    if args.stub:
        variant, agent, model, prompt_id = "stub", stub_agent, None, None
    else:
        variant = args.variant
        governance = load_governance()  # also loads .env
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("ANTHROPIC_API_KEY is not set; nothing run, no results written.", file=sys.stderr)
            return 1
        prompt = get_prompt(variant, governance.SYSTEM_PROMPT)
        model, prompt_id = governance.MODEL, governance_fingerprint(governance, prompt)
        agent = real_agent(governance, prompt)

    rows = run_eval(agent, drafts, args.repeats)
    payload = {
        "experiment": True, "variant": variant, "model": model, "agent_fingerprint": prompt_id,
        "holdout_fingerprint": fingerprint(json.dumps(data["drafts"], sort_keys=True, ensure_ascii=False)),
        "labels_reviewed_by": data["labels_reviewed_by"], "partial": bool(args.limit), "repeats": args.repeats,
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "metrics": compute_metrics(rows), "rows": rows,
    }
    report(payload)
    out = HERE / f"results_{variant}{'_partial' if args.limit else ''}.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved to {out}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
