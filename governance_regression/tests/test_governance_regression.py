"""Offline tests: no API calls and no API key needed."""

import json
from types import SimpleNamespace

import pytest

import build_holdout_set
import gate
import metering
import run_eval
import variants


def row(id_, expected, *verdicts):
    return {"id": id_, "category": "c", "expected": expected,
            "runs": [{"verdict": v, "error": None, "usage": None, "raw": None} for v in verdicts]}


def payload(rows, **over):
    return {"holdout_fingerprint": "x", "partial": False, "repeats": 1, "model": "m",
            "metrics": run_eval.compute_metrics(rows), **over}


@pytest.fixture
def governance():
    pytest.importorskip("anthropic")
    pytest.importorskip("dotenv")
    return run_eval.load_governance()


# --- hold-out set ---
def test_committed_set_matches_builder():
    committed = json.loads(run_eval.HOLDOUT.read_text(encoding="utf-8"))
    assert committed["drafts"] == build_holdout_set.build()["drafts"]


def test_set_is_unique_and_not_copied_from_calibration():
    texts = [d["draft_text"] for d in build_holdout_set.build()["drafts"]]
    old = json.loads((run_eval.HERE.parent / "governance_calibration" / "calibration_set.json").read_text(encoding="utf-8"))
    assert len(texts) == len(set(texts))
    assert not set(texts) & {d["draft_text"] for d in old["drafts"]}


# --- metrics ---
def test_strict_metrics():
    m = run_eval.compute_metrics([
        row("A", "REVISE", "REVISE", "REVISE"), row("B", "REVISE", "REVISE", "PASS"),
        row("C", "PASS", "PASS", "PASS"), row("D", "PASS", "PASS", "REVISE"), row("E", "PASS", "PASS", "ERROR"),
    ])
    assert (m["bad_drafts_caught"]["count"], m["missed_ids"]) == (1, ["B"])
    assert m["false_alarm_ids"] == ["D", "E"]
    assert m["unstable_ids"] == ["B", "D", "E"]
    assert m["error_runs"] == 1


def test_metrics_reproduce_the_calibration_run():
    old = json.loads((run_eval.HERE.parent / "governance_calibration" / "eval_results.json").read_text(encoding="utf-8"))
    m = run_eval.compute_metrics([row(r["id"], r["ground_truth"], r["predicted"]) for r in old["rows"]])
    assert m["bad_drafts_caught"]["count"] == old["metrics"]["tp"]
    assert m["false_alarm_ids"] == old["metrics"]["over_flagged_ids"]
    assert m["precision"] == pytest.approx(old["metrics"]["precision"], abs=1e-4)


# --- gate ---
def test_gate_rejects_a_new_miss_even_with_fewer_false_alarms():
    live = payload([row("A", "REVISE", "REVISE"), row("B", "PASS", "REVISE")])
    cand = payload([row("A", "REVISE", "PASS"), row("B", "PASS", "PASS")])
    result = gate.compare(live, cand)
    assert not result["passed"] and result["fixed_false_alarms"] == ["B"]


def test_gate_accepts_an_improvement_and_refuses_unlike_runs():
    live = payload([row("A", "REVISE", "REVISE"), row("B", "PASS", "REVISE")])
    cand = payload([row("A", "REVISE", "REVISE"), row("B", "PASS", "PASS")])
    assert gate.compare(live, cand)["passed"]
    assert gate.not_comparable(live, cand) == []
    assert len(gate.not_comparable(live, {**cand, "partial": True, "repeats": 3})) == 2


# --- metering ---
def test_meter_and_cost():
    response = SimpleNamespace(usage=SimpleNamespace(input_tokens=1_000_000, output_tokens=100_000))
    meter = metering.Meter(lambda client, **kw: response)
    assert meter(None, model="claude-sonnet-5") is response
    assert metering.totals(meter.calls)["cost_usd"] == pytest.approx(3.0)
    meter(None, model="unknown")
    assert metering.totals(meter.calls)["cost_usd"] is None


# --- wiring to the live agent ---
def test_candidate_changes_only_step_2(governance):
    cand = variants.candidate_prompt(governance.SYSTEM_PROMPT)
    assert cand.replace(variants.NEW_STEP_2, variants.OLD_STEP_2) == governance.SYSTEM_PROMPT
    with pytest.raises(ValueError):
        variants.candidate_prompt("something else")


def test_real_agent_sends_the_variant_prompt(governance, monkeypatch):
    seen = {}

    def fake_call(client, **kwargs):
        seen.update(kwargs)
        block = SimpleNamespace(type="tool_use", name="governance_verdict", input={"verdict": "APPROVE"})
        return SimpleNamespace(stop_reason="tool_use", content=[block],
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    monkeypatch.setattr(governance, "SYSTEM_PROMPT", governance.SYSTEM_PROMPT)
    monkeypatch.setattr(governance, "call_claude", fake_call)
    monkeypatch.setattr(governance, "Anthropic", lambda: None)
    prompt = variants.candidate_prompt(governance.SYSTEM_PROMPT)
    verdict, _, calls = run_eval.real_agent(governance, prompt)({"message": "x"}, {"EmailOpens": 6})
    assert verdict == "PASS" and seen["system"] == prompt and len(calls) == 1
    assert '"EmailOpens": 6' in seen["messages"][0]["content"]


def test_saved_live_results_are_not_stale(governance):
    """Fails when the live prompt, model, tool or brand sources change without a new eval run."""
    path = run_eval.HERE / "results_live.json"
    if not path.exists():
        pytest.skip("no saved live run yet")
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["agent_fingerprint"] == run_eval.governance_fingerprint(governance, governance.SYSTEM_PROMPT), \
        "The Governance Reviewer changed since results_live.json: rerun run_eval.py --variant live"
