# Programmatic Gold-Stake policy: benchmark harness and status

Scope: a programmatic Black Deck Gold Stake policy, its paired-seed harness, and the experiment log.
No programmatic Gold win was observed. No challenger was promoted.

## Headline numbers

| policy | runs | wins | mean ante (95% CI) | mean actual clears (95% CI) | failures | runs/wall-hour (1 worker) |
|---|---|---|---|---|---|---|
| legacy `strategy.py` (E1) | 1000 | 0 (CI 0-0.4%) | 1.30 (1.26-1.34) | 1.69 (1.56-1.81) | 21 (2.1%) | 27.6k |

Clears are blinds beaten by playing; skipped blinds are never counted. Details, commands, versions and seeds:
`docs/heuristic/EXPERIMENTS.md`.

The challenger run stopped after **38 of 100** planned baseline-seed games when an integer round value
crashed the swarm scheduler's result parser and its cleanup stopped the research workers. Those 38 games
all completed; the provisional comparison had 0 wins on either side. The on-disk benchmark and policy
fingerprints differ from the recorded run, so the comparison does not verify the published source
snapshot or support promotion. See [EXPERIMENTS.md](EXPERIMENTS.md) for the aggregate and provenance.

The engineer's separate 10-seed v1 smoke reached mean ante 2.90. Smoke seeds are not a paired benchmark.

## Champion

None promoted. The reference is the legacy `strategy.py` autopilot (E1). A challenger replaces it only after a
paired test on a fresh promotion seed block (fitness mean difference > 0, sign test p < 0.05).

## Legacy baseline throughput

- Engine with the legacy policy: 126 steps/s, 0.13 s/run (runs end at ante 1.3 on average, 16 steps), policy 8%
  of wall time. CPU time equals wall time (one busy core).
- Cost of a run is policy-dependent: the engine alone needs about 8 ms per decision, so a run that reaches the
  ante-8 boss (roughly 300-500 decisions) costs 3-4 s before any policy time.
- These runs usually ended early. Do not extrapolate their throughput to the challenger.
- Paired design: with n paired seeds the detectable mean fitness difference (80% power, two-sided 5%) is about
  2.8 x sd(diff) / sqrt(n). With the baseline's unpaired sd of 1.95 as a pessimistic sd(diff): n=100 -> 0.55
  blinds, n=400 -> 0.27, n=1000 -> 0.17.

## What is in the PR (scientist's part)

- `python/balatro_env/policy/bench.py`: harness. `run` (seeds of a role, one policy, resumable result file),
  `compare` (paired statistics of two result files), `seeds` (print + check a block).
- `python/tests/test_policy_bench.py`: seed disjointness and reservation checks, exact sign test, paired effect,
  skip-is-not-a-clear, failure accounting, reproducibility and resume on the real engine.
- `python/balatro_env/policy/optimize.py`: bounded hill-climb implementation. No optimizer result was
  verified overnight.
- `docs/heuristic/EXPERIMENTS.md` and `experiments.jsonl`: methods and aggregate results. Raw per-run rows
  are local only.

## Verification

- The current worktree passed 16 tests across `tests/test_policy.py` and `tests/test_policy_bench.py`,
  including real headless runs, seed checks, and optimizer mutation bounds. This verifies the current
  source, not the historical E2 measurement.
- Clear counting: on all 979 completed baseline runs the harness's clear count equals the game's round counter
  minus one (0 mismatches).
- Seed hygiene: 1000 `B` seeds checked against the 500 held-out seeds, `FUZZ*` and 937 seed tokens from the swarm
  records before the run: 0 conflicts. Held-out seeds are untouched.

## Known issues

- `schemas.JokerData.edition` is typed `dict` but the bridge sends a string (`"holo"`): the legacy autopilot
  fails validation on 2.1% of runs (counted as failures above). Not fixed in this PR.

## Next steps

1. Pin the source and default parameters, then complete a reproducible paired v1 comparison on the `B` block.
2. Run a paired ablation of bounded discard sample counts first; hand decisions consumed about 90% of E2 wall time.
3. If measured throughput supports it, tune on rotating `T` seed blocks and test promotion on a fresh `P` block.
   Keep the 500 held-out seeds out of optimization and selection.
