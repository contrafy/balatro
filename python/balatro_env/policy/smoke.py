"""Short headless smoke run of the policy: `python -m balatro_env.policy.smoke --n 3 [--trace] [--params p.json]`.

One process, one engine (no pool). Prints one JSON line per run: seed, outcome, ante, round, steps, decision seconds.
Not the benchmark (balatro_env/policy/bench.py is the scientist's harness); never pass held-out eval seeds here.
"""
from __future__ import annotations

import argparse
import json
import time

from balatro_env.headless import HeadlessEnv
from balatro_env.policy import Policy
from balatro_env.policy.bench import bench_seed


def play(env, seed, params=None, max_steps=3000, deck="b_black", stake=8, trace=False):
    pol = Policy(params)
    pol.debug = trace
    obs, legal = env.reset(seed=seed, deck=deck, stake=stake)
    t_pol = 0.0
    t0 = time.perf_counter()
    rejected = 0
    for step in range(max_steps):
        t = time.perf_counter()
        a = pol.act(obs, legal)
        t_pol += time.perf_counter() - t
        if trace:
            b = obs.get("blind") or {}
            print(f"  a{obs.get('ante')} {obs.get('phase'):14s} ${obs.get('money'):<3} {b.get('chips_scored', '')}/{b.get('chips_needed', '')} "
                  f"h{obs.get('hands_remaining')} d{obs.get('discards_remaining')} -> {a['type']} {a['params']}", flush=True)
            if pol.notes:
                print("     ", " | ".join(pol.notes), flush=True)
                pol.notes = []
        obs, legal, done, info = env.step(a)
        if not info["ok"]:
            rejected += 1
            raise RuntimeError(f"bridge rejected {a}: {info.get('error')}")
        if done:
            break
    return {"seed": seed, "outcome": info.get("outcome", "cutoff"), "ante": obs.get("ante"), "round": obs.get("round"),
            "steps": step + 1, "policy_s": round(t_pol, 1), "wall_s": round(time.perf_counter() - t0, 1),
            "money": obs.get("money"), "jokers": [j.get("name") for j in obs.get("jokers") or []]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", help="comma list; default: --n smoke-role seeds from bench.bench_seed('X', i)")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--n", type=int, default=1)
    ap.add_argument("--params")
    ap.add_argument("--max-steps", type=int, default=3000)
    ap.add_argument("--trace", action="store_true")
    a = ap.parse_args()
    env = HeadlessEnv(agent="test-heuristic-smoke")
    seeds = a.seeds.split(",") if a.seeds else [bench_seed("X", i) for i in range(a.start, a.start + a.n)]
    for s in seeds:
        print(json.dumps(play(env, s, a.params, a.max_steps, trace=a.trace)), flush=True)


if __name__ == "__main__":
    main()
