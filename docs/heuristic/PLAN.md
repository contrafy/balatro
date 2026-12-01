# Heuristic Gold-Stake policy: research plan

Goal: a programmatic (no-LLM) policy that wins Black Deck Gold Stake (stake 8), developed and measured on the
headless engine (`docs/HEADLESS.md`), interpretable enough that we can say *why* a rule raises win rate.

Baseline to beat (LLM swarm, 559 Gold runs to 2026-11-15, `docs/SWARM_STATUS.md`): 5 wins (~0.9%), Opus mean
ante 4.05, Sonnet 3.67. Death profile and the 14 data-backed rules: `docs/GOLD_ANALYSIS.md`.

## Principle: separate structure discovery from parameter optimization

- LLM agents are researchers: they read telemetry, find failure modes, propose features and structural rules,
  and write code. They never tune numbers by hand.
- Conventional compute tunes the numbers: every tunable lives in an external params file with bounds; an optimizer
  (hill-climb -> CMA-ES; MAP-Elites if throughput allows) searches it on paired seeds.
- One giant decision tree is explicitly rejected: tactical decisions get search, strategic decisions get a small
  parametric utility.

| decision | method | existing code to reuse |
|---|---|---|
| which cards to play | exhaustive enumeration + exact scoring | `solver.py` `RoundSolver.best_play/score` |
| discards | Monte Carlo / keep-value over the public remaining deck | `solver.py` `keep_value` |
| buy / pick (jokers, planets, packs, vouchers) | utility `U(a,s)` below | `shop_sim.py` (too slow for the inner loop at its 4-22 s budget: use a fast proxy, call it only where it pays) |
| sell / reorder | marginal contribution (est with vs without) + opportunity cost | `cli.py` est / joker_share |
| reroll | EV of a reroll vs interest and floor | GOLD_ANALYSIS rule 7 |
| skip blind | tag value vs risk at current headroom | GOLD_ANALYSIS rule 12 |
| build direction | dynamic: main hand = argmax(est x frequency) | `cli.py` main-hand logic |
| risk tolerance | evolutionary optimization of the thresholds | new |

Shop utility, all features normalised, weights are functions of (ante bucket, money, headroom, free slots):

$$U(a,s) = w_1 G + w_2 S + w_3 E + w_4 Y - w_5 R$$

- G: immediate gain (log ratio of next-blind round est with vs without `a`)
- S: scaling (growth/xMult potential over the next 2 antes)
- E: economy ($ now, interest lost, rent stream, sell value)
- Y: synergy with the main hand / owned jokers / deck
- R: risk of failing the next 3 blinds after paying for `a` (headroom vs requirement)

The structure (which features, which hard bars, e.g. Gold rental rules) is the LLMs' job; `w` and thresholds
are the optimizer's job.

## Fitness (curriculum; wins are too sparse to optimize directly at first)

1. blinds cleared per run + partial credit `clip(log(best_score / required), -1, 0)` on the losing blind (dense)
2. P(survive ante 1-3 economy bottleneck)
3. mean ante reached
4. win rate, once wins are frequent enough to measure

Every comparison is paired (same seeds for challenger and champion; seed determines deck/shops/tags). Optimization
seeds rotate per generation; promotion needs a paired test on fresh seeds (sign test or paired bootstrap, p < 0.05,
reported with effect size). The 500 held-out seeds in `python/balatro_env/data/eval_seeds.txt` are never used
for optimization or selection.

## Throughput decides ambition

Measure first: headless Gold runs per CPU-hour for (a) the v0 policy and (b) v0 with the MC discard solver.
Rough budget: a +0.2 mean-ante effect needs a few hundred paired runs to detect, so CMA-ES (population ~16) needs
roughly 16 x 200 runs per generation. If a run costs >30 s CPU, the inner loop must use the fast proxies and
long searches move to a cloud Linux box (HEADLESS.md "Linux (cloud)").

## Outer loop

```mermaid
flowchart LR
  C[champion policy] --> F[failure analysis: headless deaths + swarm post-mortems]
  F --> M[LLM structural mutation: new feature / rule / bar]
  M --> P[parameter search: hill-climb / CMA-ES on paired seeds]
  P --> T[paired tournament on fresh seeds]
  T -->|significant| C
  T -->|not| A[archive experiment + reason]
```

Middle-ground warm start: fit the initial shop weights to the 559 recorded LLM Gold trajectories (chosen vs
offered options, weighted by run depth) before any CMA-ES; it is cheap and gives the optimizer a sane start.

## Roles (night of 2026-11-30)

- Strategy researcher (Fable 5.2): telemetry + live swarm -> failure modes, features, rules -> `FINDINGS.md`.
- Policy engineer (Opus 5.5): `python/balatro_env/policy/` (headless bot, params externalised).
- Experimental scientist (Fable 5.2): throughput benchmark, paired-seed harness, optimizer, experiment log,
  `STATUS.md` (the PR body).

## Files

- `docs/heuristic/PLAN.md` this file
- `docs/heuristic/STATUS.md` PR body: headline numbers, champion, findings, next steps (scientist)
- `docs/heuristic/FINDINGS.md` evidence-backed failure modes and rule proposals (researcher)
- `docs/heuristic/EXPERIMENTS.md` + `experiments.jsonl` every experiment, kept or rejected (scientist)
- `docs/heuristic/params/*.json` champion and candidate parameter sets
- `python/balatro_env/policy/` the policy (engineer); `python/balatro_env/policy/bench.py` harness (scientist)
