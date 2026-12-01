"""Paired hill-climb over the bounded policy params (docs/heuristic/PLAN.md: "parameter search").

A (1+lambda) evolution strategy on rotated seed blocks. Generation g plays optimizer seeds
`T[seed_start + g*n, +n)` with the champion and with `lambda` mutants (a Gaussian step of `sigma * (hi - lo)` on
`coords` random params, clipped to the bounds). The best mutant by paired mean fitness difference replaces the
champion when that difference is positive and its sign test p is at most `accept_p`; sigma grows after an accept
and shrinks after a reject. Acceptance here is deliberately lenient and picks the best of `lambda`, so its
winners are optimistic: the result is a challenger for `bench promote` on fresh `P` seeds, never a champion.

    python -m balatro_env.policy.optimize --params docs/heuristic/params/default.json \
        --bounds docs/heuristic/params/bounds.json --label hc1 --gens 6 --seeds-per-gen 40 --candidates 4

Every game is a row in `docs/heuristic/results/<label>/g<gen>-<who>.jsonl`; re-running the same command resumes
(finished games are not replayed, mutations are a function of `--rng-seed`, generation and candidate index).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import Any, Sequence

from balatro_env.headless.source import REPO_ROOT
from balatro_env.policy import bench

PARAMS_DIR = REPO_ROOT / "docs" / "heuristic" / "params"


def load_bounds(path: Path) -> dict[str, tuple[float, float]]:
    """`{name: {"lo", "hi", ...}}` (policy/params.py --write) or `{name: [lo, hi]}`."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return {k: (v["lo"], v["hi"]) if isinstance(v, dict) else (v[0], v[1]) for k, v in raw.items()}


def mutate(params: dict[str, Any], bounds: dict[str, tuple[float, float]], tune: Sequence[str], sigma: float,
           coords: int, rng: random.Random) -> dict[str, Any]:
    """A copy of `params` with `coords` tunables moved inside their bounds. Integer-valued params stay integers
    and move by at least 1."""
    out = dict(params)
    for name in rng.sample(list(tune), min(coords, len(tune))):
        lo, hi = bounds[name]
        v = params[name]
        x = v + rng.gauss(0.0, sigma * (hi - lo))
        if float(v).is_integer() and float(lo).is_integer() and float(hi).is_integer():
            x = round(x)
            if x == v:
                x = v + rng.choice((-1, 1))
            out[name] = int(min(hi, max(lo, x)))
        else:
            out[name] = round(min(hi, max(lo, x)), 6)
    return out


def hillclimb(runner: bench.Runner, policy: str, champion: dict[str, Any], bounds: dict[str, tuple[float, float]],
              tune: Sequence[str], *, label: str, gens: int, n: int, lam: int, sigma: float, coords: int,
              accept_p: float, seed_start: int, rng_seed: int, seed_check: dict[str, Any],
              budget_s: float | None = None, quiet: bool = True) -> dict[str, Any]:
    outdir = bench.RESULTS_DIR / label
    t0 = time.perf_counter()
    history: list[dict[str, Any]] = []

    def play(who: str, gen: int, params: dict[str, Any], seeds: list[str]) -> list[dict[str, Any]] | None:
        left = None if budget_s is None else max(0.0, budget_s - (time.perf_counter() - t0))
        runs = bench.run_experiment(runner, policy, params, seeds, outdir / f"g{gen:03d}-{who}.jsonl",
                                    f"{label}/g{gen:03d}-{who}", seed_check, budget_s=left, resume=True, quiet=quiet)
        return runs if len(runs) == len(seeds) else None  # None: out of budget mid-block

    for gen in range(gens):
        seeds = bench.bench_seeds("T", seed_start + gen * n, n)
        base = play("champion", gen, champion, seeds)
        if base is None:
            break
        trials = []
        for i in range(lam):
            cand = champion
            rng = random.Random(f"{rng_seed}:{gen}:{i}")
            while cand == champion:
                cand = mutate(champion, bounds, tune, sigma, coords, rng)
            runs = play(f"c{i}", gen, cand, seeds)
            if runs is None:
                break
            eff = bench.paired_effect([r["fitness"] for r in base], [r["fitness"] for r in runs])
            trials.append({"candidate": i, "delta": {k: v for k, v in cand.items() if champion.get(k) != v},
                           "fitness": bench.mean([r["fitness"] for r in runs]), "effect": eff, "params": cand})
        if len(trials) < lam:
            break
        best = max(trials, key=lambda t: t["effect"]["mean_diff"])
        accepted = best["effect"]["mean_diff"] > 0 and best["effect"]["p"] <= accept_p
        row = {"gen": gen, "seed_start": seed_start + gen * n, "seed_n": n, "sigma": round(sigma, 4),
               "champion_fitness": bench.mean([r["fitness"] for r in base]),
               "champion_ante": bench.mean([float(r["ante"] or 0) for r in base]),
               "champion_wins": sum(r["won"] for r in base),
               "trials": [{k: v for k, v in t.items() if k != "params"} for t in trials],
               "best": best["candidate"], "accepted": accepted}
        history.append(row)
        print(f"gen {gen}: champion fitness {row['champion_fitness']:.3f}; best c{best['candidate']} "
              f"{best['effect']['mean_diff']:+.3f} (sign p {best['effect']['p']:.3f}, "
              f"{best['effect']['better']}/{best['effect']['worse']}) delta {best['delta']} -> "
              f"{'ACCEPT' if accepted else 'reject'}", flush=True)
        if accepted:
            champion = best["params"]
        sigma = min(0.5, sigma * 1.3) if accepted else max(0.02, sigma * 0.85)
    return {"champion": champion, "history": history, "generations_done": len(history),
            "accepted": sum(h["accepted"] for h in history), "wall_s": round(time.perf_counter() - t0, 1)}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="balatro_env.policy.optimize", description=__doc__.split("\n\n")[0])
    ap.add_argument("--policy", default="balatro_env.policy:Policy")
    ap.add_argument("--params", required=True, help="starting params JSON (flat {name: number})")
    ap.add_argument("--bounds", required=True, help="bounds JSON")
    ap.add_argument("--tune", help="comma list of params to tune (default: every bounded param not frozen)")
    ap.add_argument("--freeze", default="", help="comma list of params never mutated (e.g. compute knobs)")
    ap.add_argument("--label", required=True)
    ap.add_argument("--gens", type=int, required=True)
    ap.add_argument("--seeds-per-gen", type=int, required=True)
    ap.add_argument("--candidates", type=int, default=4)
    ap.add_argument("--sigma", type=float, default=0.15, help="initial step, as a fraction of each param's range")
    ap.add_argument("--coords", type=int, default=3, help="params changed per mutant")
    ap.add_argument("--accept-p", type=float, default=0.2)
    ap.add_argument("--seed-start", type=int, required=True, help="first T seed index (blocks: +gen*seeds-per-gen)")
    ap.add_argument("--rng-seed", type=int, default=0)
    ap.add_argument("--budget-s", type=float)
    ap.add_argument("--verbose", action="store_true", help="print every game")
    ap.add_argument("--deck", default=bench.DECK)
    ap.add_argument("--stake", type=int, default=bench.STAKE)
    ap.add_argument("--max-steps", type=int, default=bench.MAX_STEPS)
    ap.add_argument("--swarm-data", action="append", default=[], metavar="DIR")
    a = ap.parse_args(argv)

    champion = json.loads(Path(a.params).read_text(encoding="utf-8"))
    bounds = load_bounds(Path(a.bounds))
    frozen = {s for s in a.freeze.split(",") if s}
    tune = [s for s in a.tune.split(",") if s] if a.tune else [
        k for k, (lo, hi) in bounds.items() if k in champion and k not in frozen and lo < hi]
    unknown = [k for k in tune if k not in bounds or k not in champion]
    if unknown or not tune:
        raise SystemExit(f"cannot tune {unknown or 'nothing'}: need a bound and a starting value for each param")
    check = bench.check_seeds(bench.bench_seeds("T", a.seed_start, a.gens * a.seeds_per_gen),
                              bench.default_swarm_paths(a.swarm_data))
    runner = bench.Runner(a.deck, a.stake, a.max_steps)
    try:
        res = hillclimb(runner, a.policy, champion, bounds, tune, label=a.label, gens=a.gens, n=a.seeds_per_gen,
                        lam=a.candidates, sigma=a.sigma, coords=a.coords, accept_p=a.accept_p,
                        seed_start=a.seed_start, rng_seed=a.rng_seed, seed_check=check, budget_s=a.budget_s,
                        quiet=not a.verbose)
    finally:
        runner.close()
    PARAMS_DIR.mkdir(parents=True, exist_ok=True)
    out = PARAMS_DIR / f"{a.label}.json"
    out.write_text(json.dumps(res["champion"], indent=1) + "\n", encoding="utf-8", newline="\n")
    (bench.RESULTS_DIR / a.label).mkdir(parents=True, exist_ok=True)
    (bench.RESULTS_DIR / a.label / "history.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    bench.log_experiment({"kind": "hillclimb", "label": a.label, "policy": a.policy, "start_params": a.params,
                          "tuned": tune, "seed_role": "T", "seed_start": a.seed_start,
                          "seed_n": res["generations_done"] * a.seeds_per_gen, "seeds_per_gen": a.seeds_per_gen,
                          "candidates": a.candidates, "sigma": a.sigma, "coords": a.coords, "accept_p": a.accept_p,
                          "rng_seed": a.rng_seed, "challenger_params": str(out.relative_to(REPO_ROOT)),
                          "command": " ".join(sys.argv), "versions": bench.versions(), **res})
    print(f"{res['generations_done']} generations, {res['accepted']} accepted, {res['wall_s']} s; challenger "
          f"params -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
