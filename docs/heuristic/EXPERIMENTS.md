# Heuristic policy: experiment log

Every experiment, kept or rejected, in run order. Machine-readable twin: `experiments.jsonl` (appended by the
harness). Local-only per-run rows are written under `results/<label>.jsonl`; their header records policy,
params, seeds, seed check, versions and command.

## Protocol

- Engine: headless (`docs/HEADLESS.md`), fast path on, one worker, one process. Black Deck (`b_black`), Gold
  Stake (8). Policies see only the public `obs` and `/legal` (`HeadlessEnv.reset/step`); a fresh policy
  instance per run; no trajectories recorded.
- Environment for every command below:
  `cd python && PYTHONPATH="$PWD" PY=C:/Users/contrafy/git/balatro/python/.venv/Scripts/python.exe`
  (worktree code, main venv: Python 3.13.7, lupa 2.8, game 1.0.1o-FULL, Windows 11, Ryzen 7 9700X).
- Seeds: `HR` + role + 5 symbols, a bijection of (role, index) (`bench.bench_seed`). Roles are disjoint in the
  third symbol: `B` baseline/throughput, `T` optimizer (a new index block per generation), `P` promotion (each
  block used for one promotion test only), `X` smoke. Before anything is played the harness rejects held-out eval
  seeds, `FUZZ*`, and every seed-shaped token in the swarm records (`--swarm-data`: trajectory file names,
  manifest, swarm state/results, `docs/runs`). The 500 held-out seeds are not used by anything here.
- Metrics per run: `won`; `ante` at the end; `clears` = blinds beaten by playing (a `PLAY_HAND` that ends the
  blind; skipped blinds are counted separately as `skips`, never as clears; cross-checked against the game's
  round counter); `status` (`ok`, `policy_error`, `illegal_action`, `step_limit`, `engine_error`; any non-`ok`
  run is a failure and scores as a loss where it stopped); `fitness` = clears + skips + (0 on a win, else
  1 + clip(ln(scored / required), -1, 0) on the losing blind) (PLAN fitness 1).
- Comparisons are paired on seeds: mean difference, 95% percentile bootstrap CI (4000 draws), Cohen's d_z, exact
  two-sided sign test. Promotion: fresh `P` block, primary metric fitness, promote only if mean difference > 0
  and sign-test p < 0.05; otherwise the champion stays.

## Seed blocks used

| role | indices | used by |
|---|---|---|
| X | 0-2 | E0 smoke |
| X | 100-104 | `tests/test_policy_bench.py` |
| B | 0-999 | E1 baseline |

One manual engine probe played 1 step of `HRB11111` before the scheme existed (no policy outcome).

## E0 harness smoke (2026-11-30 23:49)

`$PY -m balatro_env.policy.bench run --policy strategy --role X --start 0 --n 3 --label smoke-strategy --out /tmp/smoke-strategy.jsonl --swarm-data C:/Users/contrafy/git/balatro/data`

3 runs, 0 failures; clear counter equals round counter - 1 on every run. Not a measurement.

## E1 baseline: legacy `strategy.py`, no optimizer (2026-11-30 23:49-23:51)

`$PY -m balatro_env.policy.bench run --policy strategy --role B --start 0 --n 1000 --label baseline-strategy-B0-1000 --swarm-data C:/Users/contrafy/git/balatro/data`

Policy: `balatro_env.strategy.decide` behind the `Policy` contract (`bench.StrategyBaseline`), unmodified.
Bridge fingerprint `314913d147b7856d`; benchmark fingerprint `3108c2e7ee3d3acb`. The local result
header reports code fingerprint `8588a91d577688a9`; the aggregate log reports `2c581a85c1fb4cd0`.
Seed check: 937 swarm seed tokens scanned, 0 conflicts.

| metric | value |
|---|---|
| complete runs | 1000 (979 `ok`, 21 `policy_error`) |
| wins | 0 (0.0%, 95% Wilson CI 0.0-0.4%) |
| ante reached | mean 1.30 (95% CI 1.26-1.34), max 4; ante 1: 770, 2: 165, 3: 61, 4: 4 |
| actual clears (skips excluded; 0 skips) | mean 1.69 (95% CI 1.56-1.81), max 10 |
| fitness | mean 2.257 (95% CI 2.139-2.382), sd 1.948 |
| died on | Small Blind 419, Big Blind 355 (77% never see a boss); 340 runs clear nothing |
| time | 130.2 s wall, 129.1 s CPU summed over runs (0.13 s/run, max 0.6 s); whole command 133.4 s wall |
| throughput (1 worker) | 27.6k runs/wall-hour, 27.9k runs/CPU-hour; 16,366 steps, 126 steps/s; policy 8% of wall |

Failures: all 21 are `pydantic ValidationError: jokers.N.edition Input should be a valid dictionary
[input_value='holo']` in `GameState.model_validate`: `schemas.JokerData.edition` is typed `dict` but the bridge
sends a string once an owned joker has an edition. The legacy autopilot cannot continue such a run. Not fixed
here (the new policy reads the raw obs); excluding those runs changes nothing (979 `ok` runs: ante 1.30, clears
1.68).

Reading: the legacy autopilot is a floor, not a competitor. It buys the first affordable card, never skips, and
discards by a fixed 70% rule; 49% of its runs die without a joker.

## E2 interrupted default-policy benchmark (provisional)

`$PY -m balatro_env.policy.bench run --role B --start 0 --n 100 --budget-s 1140 --label policy-v0-default-B0 --swarm-data C:/Users/contrafy/git/balatro/data`

The supervisor exited early. The local result contains the first 38 of the 100 planned seeds, all with
`status=ok`; all 38 match E1 by seed. The recorded defaults were implicit (`params: null`), and neither
the recorded bench fingerprint (`2a107aff2c9aacad`) nor the recorded policy-code fingerprint
(`ef4e6795c4495657`) matches the later published snapshot. Bridge fingerprint: `314913d147b7856d`.

| mean over 38 matched seeds | default policy | legacy strategy |
|---|---:|---:|
| Gold wins | 0 | 0 |
| Ante reached | 2.47 | 1.18 |
| Actual blind clears | 5.68 | 1.29 |
| Fitness | 6.16 | 1.90 |
| Wall seconds/run | 15.00 | 0.11 |

Paired differences (default policy minus legacy; 95% bootstrap CI): ante **+1.289** [0.895, 1.684],
actual clears **+4.395** [3.237, 5.605], and fitness **+4.264** [3.055, 5.481]. The default policy peaked
at ante 5. Its observed throughput on this slice was 240 runs per wall-hour, with 98% of wall time
spent in the policy (510.1 of 570.1 seconds in `SELECTING_HAND`).

This is a descriptive prefix, not the planned comparison, a promotion test, or evidence that the
published policy achieves these numbers. No promotion seed block was run.
