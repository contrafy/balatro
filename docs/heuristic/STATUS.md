# Programmatic Gold-Stake policy: benchmark harness and status

Draft PR body. Scope: a no-LLM policy for Black Deck / Gold Stake measured on the headless engine, the paired-seed
harness that measures it, and the experiment log. Plan: `docs/heuristic/PLAN.md`. No Gold win has been observed
by any programmatic policy so far.

## Headline numbers

| policy | runs | wins | mean ante (95% CI) | mean actual clears (95% CI) | failures | runs/wall-hour (1 worker) |
|---|---|---|---|---|---|---|
| legacy `strategy.py` (E1) | 1000 | 0 (CI 0-0.4%) | 1.30 (1.26-1.34) | 1.69 (1.56-1.81) | 21 (2.1%) | 27.6k |

Clears are blinds beaten by playing; skipped blinds are never counted. Details, commands, versions and seeds:
`docs/heuristic/EXPERIMENTS.md`.

## Champion

None promoted. The reference is the legacy `strategy.py` autopilot (E1). A challenger replaces it only after a
paired test on a fresh promotion seed block (fitness mean difference > 0, sign test p < 0.05).

## Throughput and night budget (measured 2026-11-30 23:51 CST)

- Engine with the legacy policy: 126 steps/s, 0.13 s/run (runs end at ante 1.3 on average, 16 steps), policy 8%
  of wall time. CPU time equals wall time (one busy core).
- Cost of a run is policy-dependent: the engine alone needs about 8 ms per decision, so a run that reaches the
  ante-8 boss (roughly 300-500 decisions) costs 3-4 s before any policy time.
- Window left tonight after the baseline: about 2 h 20 min of one worker (8,400 s). Runs affordable =
  8,400 s / (s per run): 1 s -> 8,400; 5 s -> 1,680; 30 s -> 280.
- Paired design: with n paired seeds the detectable mean fitness difference (80% power, two-sided 5%) is about
  2.8 x sd(diff) / sqrt(n). With the baseline's unpaired sd of 1.95 as a pessimistic sd(diff): n=100 -> 0.55
  blinds, n=400 -> 0.27, n=1000 -> 0.17.

## What is in the PR (scientist's part)

- `python/balatro_env/policy/bench.py`: harness. `run` (seeds of a role, one policy, resumable result file),
  `compare` (paired statistics of two result files), `seeds` (print + check a block).
- `python/tests/test_policy_bench.py`: seed disjointness and reservation checks, exact sign test, paired effect,
  skip-is-not-a-clear, failure accounting, reproducibility and resume on the real engine.
- `docs/heuristic/EXPERIMENTS.md`, `experiments.jsonl`, `results/*.jsonl`: the log and raw per-run rows.

## Verification

- Clear counting: on all 979 completed baseline runs the harness's clear count equals the game's round counter
  minus one (0 mismatches).
- Seed hygiene: 1000 `B` seeds checked against the 500 held-out seeds, `FUZZ*` and 937 seed tokens from the swarm
  records before the run: 0 conflicts. Held-out seeds are untouched.

## Known issues

- `schemas.JokerData.edition` is typed `dict` but the bridge sends a string (`"holo"`): the legacy autopilot
  fails validation on 2.1% of runs (counted as failures above). Not fixed in this PR.

## Next steps

1. Benchmark the engineer's `balatro_env.policy.Policy` with default params on `B` seeds 0-999 (paired with E1)
   and measure its cost per run; that number sets the optimizer budget.
2. If the budget supports it: paired hill-climb over the bounded params (`docs/heuristic/params/bounds.json`) on
   rotated `T` seed blocks, then one promotion test on a fresh `P` block.
