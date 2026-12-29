"""
Regression gate: is the candidate safe to put in place of the live prompt?

  python gate.py    # compares results_live.json and results_candidate.json; exit 0 = pass, 1 = fail, 2 = not comparable

The candidate fails if it misses a bad draft that the live prompt caught, raises
the number of false alarms, or crashes more often. Missing bad drafts is never
traded against fewer false alarms.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent


def not_comparable(live: dict[str, Any], cand: dict[str, Any]) -> list[str]:
    problems = []
    if live["holdout_fingerprint"] != cand["holdout_fingerprint"]:
        problems.append("the two runs used different hold-out sets")
    if live["partial"] or cand["partial"]:
        problems.append("at least one run covered only part of the set")
    if live["repeats"] != cand["repeats"]:
        problems.append("the two runs used a different number of repeats")
    if live["model"] != cand["model"]:
        problems.append("the two runs used different models")
    return problems


def compare(live: dict[str, Any], cand: dict[str, Any]) -> dict[str, Any]:
    a, b = live["metrics"], cand["metrics"]
    newly_missed = sorted(set(b["missed_ids"]) - set(a["missed_ids"]))
    reasons = []
    if newly_missed:
        reasons.append(f"newly missed bad drafts: {newly_missed}")
    if b["false_alarms"]["count"] > a["false_alarms"]["count"]:
        reasons.append(f"false alarms rose from {a['false_alarms']['count']} to {b['false_alarms']['count']}")
    if b["error_runs"] > a["error_runs"]:
        reasons.append(f"crashed runs rose from {a['error_runs']} to {b['error_runs']}")
    return {
        "passed": not reasons, "reasons": reasons,
        "fixed_misses": sorted(set(a["missed_ids"]) - set(b["missed_ids"])),
        "fixed_false_alarms": sorted(set(a["false_alarm_ids"]) - set(b["false_alarm_ids"])),
        "new_false_alarms": sorted(set(b["false_alarm_ids"]) - set(a["false_alarm_ids"])),
    }


def main() -> int:
    paths = [HERE / "results_live.json", HERE / "results_candidate.json"]
    for path in paths:
        if not path.exists():
            print(f"{path.name} not found. Run run_eval.py for both variants first.", file=sys.stderr)
            return 2
    live, cand = (json.loads(path.read_text(encoding="utf-8")) for path in paths)
    problems = not_comparable(live, cand)
    if problems:
        print("NOT COMPARABLE: " + "; ".join(problems), file=sys.stderr)
        return 2
    if not cand["labels_reviewed_by"] or not live["labels_reviewed_by"]:
        print("Warning: labels were not human-reviewed when these runs were made.")
    result = compare(live, cand)
    for name in ("bad_drafts_caught", "false_alarms"):
        x, y = live["metrics"][name], cand["metrics"][name]
        print(f"{name:<20} live {x['count']}/{x['of']}   candidate {y['count']}/{y['of']}")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print("GATE: PASS" if result["passed"] else "GATE: FAIL")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
