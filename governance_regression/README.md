# Governance Reviewer: held-out set and regression gate

> **EXPERIMENT.** Not part of the live pipeline. Nothing in
> `src/lead_intelligence/` was modified.
>
> **Status:** first full run on 2026-12-29. The labels were human-reviewed before
> the full runs. The live prompt was kept.

## Results (2026-12-29, claude-sonnet-5, 3 runs per draft)

| | Live prompt | Candidate prompt |
|---|---|---|
| Bad drafts caught | 28/28 (95% interval 88% to 100%) | 28/28 (88% to 100%) |
| Clean drafts flagged by mistake | 2/20 (3% to 30%) | 1/20 (1% to 24%) |
| Median time per review | 6.1 s | 5.4 s |
| Mean cost per review | $0.0104 | $0.0104 |

No run crashed. `gate.py` passed: the candidate missed nothing the live prompt caught.

**This does not show that the candidate is better.** The two differ by one draft out
of 20, which is within noise. The live prompt stays in place.

What the saved reasoning says about the two false alarms:

- **H13** (live prompt, 2 of 3 runs): the reviewer rejected true facts about the lead
  ("you have bought from us twice") because they are not in the *brand* sources. The
  candidate's step 2 addresses exactly this, and H13 passed all three runs with it.
  The other seven clean drafts with lead data show the live prompt usually gets this right.
- **H19** (both prompts, 1 and 2 of 3 runs): every claim was marked as supported. The
  flag was about compliance: telling a prospect that the brand is fictional. That is a
  reasonable objection and a side effect of the sandbox, not a grounding error. The
  label was fixed before the run and was not changed, so it counts as a false alarm.

## Why

[`governance_calibration/`](../governance_calibration/) measured the reviewer at
100% recall and 88.2% precision. Behind those numbers are 30 bad drafts, all
caught, and 20 clean drafts, **4 of them flagged by mistake (20%)**. Three limits
motivated this experiment:

1. The test set was revised after looking at the agent's output (v1 to v3), so
   those are calibration numbers, not held-out numbers.
2. No draft carried lead data, so personalization claims were never tested.
3. Nothing stops a prompt change from quietly making the reviewer worse.

## What is here

| File | Purpose |
|---|---|
| `build_holdout_set.py` / `holdout_set.json` | 48 new drafts (20 clean, 28 bad), 14 of them with lead data. The labeling policy is at the top of the builder |
| `variants.py` | The live prompt and one candidate. The candidate changes only step 2: what counts as a paraphrase, and that lead facts are checked against lead data |
| `run_eval.py` | Runs a variant, three times per draft, and records verdicts, tokens, cost and latency |
| `gate.py` | Compares candidate with live. Fails on any newly missed bad draft, more false alarms or more crashes |
| `measure_pipeline.py` | Cost and latency per lead for the whole pipeline |
| `tests/` | Offline tests. One fails if the live prompt, model, tool or brand sources change after `results_live.json` was saved |

Counting is strict: a bad draft is caught only if all runs flag it, and a clean
draft is a false alarm if any run flags it.

## How to run it

1. **Review the labels first**, before seeing any agent output. Read the 48 drafts
   in `holdout_set.json`; if you disagree with a label, fix it in
   `build_holdout_set.py` and rebuild. Then set `labels_reviewed_by` in the JSON to
   your name and the date.
2. With `ANTHROPIC_API_KEY` in the environment or in `.env`, from this folder:

```bash
python run_eval.py --variant live --limit 3 --repeats 1   # quick check, shows the cost
python run_eval.py --variant live
python run_eval.py --variant candidate
python gate.py
python measure_pipeline.py --runs 5
```

A full run of one variant is 144 API calls. Offline tests: `python -m pytest -rs`.

If the gate passes, moving the candidate prompt into `governance.py` is a separate
change, followed by a new live run. If it fails, keep the live prompt and report that.
Do not tune the prompt on these drafts: write new ones for the next round.

## Limits

- 48 short drafts are a small sample; the reports include 95% Wilson intervals.
- Drafts and labels were written with AI assistance, and the reviewer is an AI
  model too. That is why the human label review comes first.
- Drafts are synthetic and mostly test one claim each. Real outreach is longer.
- Prices in `metering.py` were checked on 2026-12-29 and can change.
