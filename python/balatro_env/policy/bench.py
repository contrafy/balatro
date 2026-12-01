"""Paired-seed benchmark harness for programmatic policies on the headless engine (docs/heuristic/PLAN.md).

Policy contract (docs/heuristic/ENGINEERING.md): `Policy(params=None).act(obs, legal) -> {"type", "params"}`,
one fresh instance per run, fed only the public observation and `/legal` body that `HeadlessEnv` returns.

    python -m balatro_env.policy.bench run --policy strategy --role B --start 0 --n 30 --label baseline
    python -m balatro_env.policy.bench compare champion.jsonl challenger.jsonl
    python -m balatro_env.policy.bench hillclimb --space space.json --label hc1 ...

Seeds are namespaced by construction (`HR` + role + 5 symbols, a bijection of the index) and checked against the
held-out eval seeds, the `FUZZ*` range and every seed the swarm has recorded before anything is played:

    B  throughput / baseline measurement      T  optimizer (rotated per generation)
    P  promotion (fresh, never optimized on)  X  smoke tests

One engine, one process: runs are sequential (shared-RAM limit of one headless worker).
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import importlib
import json
import math
import os
import platform
import random
import re
import sys
import time
import traceback
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from balatro_env.data.seeds import ALPHABET, SEED_LEN, reserved_reason
from balatro_env.headless.source import BRIDGE_DIR, REPO_ROOT

DECK = "b_black"
STAKE = 8  # Gold
MAX_STEPS = 5000
RESULTS_DIR = REPO_ROOT / "docs" / "heuristic" / "results"
EXPERIMENTS_LOG = REPO_ROOT / "docs" / "heuristic" / "experiments.jsonl"

# ---------------------------------------------------------------------------------------------------------
# Seeds
# ---------------------------------------------------------------------------------------------------------

SEED_PREFIX = "HR"
ROLES = {"B": "benchmark", "T": "optimization", "P": "promotion", "X": "smoke"}
_TAIL_LEN = SEED_LEN - len(SEED_PREFIX) - 1
_TAIL_SPACE = len(ALPHABET) ** _TAIL_LEN
# Affine bijection on the tail space (multiplier coprime to 34 = 2 * 17) so neighbouring indices do not give
# neighbouring seed strings.
_MUL, _ADD = 28_657_339, 11_400_713
_SEED_TOKEN = re.compile(r"(?<![0-9A-Za-z])[1-9A-NP-Z]{%d}(?![0-9A-Za-z])" % SEED_LEN)


def bench_seed(role: str, index: int) -> str:
    """The index-th seed of a role. Roles differ in the third symbol, so role sets are disjoint."""
    if role not in ROLES:
        raise ValueError(f"unknown seed role {role!r}; known: {', '.join(ROLES)}")
    if not 0 <= index < _TAIL_SPACE:
        raise ValueError(f"seed index out of range: {index}")
    v = (index * _MUL + _ADD) % _TAIL_SPACE
    tail = ""
    for _ in range(_TAIL_LEN):
        v, r = divmod(v, len(ALPHABET))
        tail = ALPHABET[r] + tail
    return SEED_PREFIX + role + tail


def bench_seeds(role: str, start: int, n: int) -> list[str]:
    return [bench_seed(role, i) for i in range(start, start + n)]


def recorded_seeds(paths: Iterable[Path]) -> set[str]:
    """Every seed-shaped token in the swarm's records: file names below each path (trajectories are
    `<seed>_<port>_<ms>.jsonl[.gz]`, post-mortems `<port>_<seed>.md`) and the text of top-level
    `*.json`/`*.jsonl` files (manifest, swarm state/results). A superset of the played seeds."""
    found: set[str] = set()
    for root in paths:
        if not root.is_dir():
            continue
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                found.update(_SEED_TOKEN.findall(name.replace("_", " ").replace(".", " ")))
        for f in root.iterdir():
            if f.is_file() and f.suffix in (".json", ".jsonl"):
                found.update(_SEED_TOKEN.findall(f.read_text(encoding="utf-8", errors="replace")))
    return found


def check_seeds(seeds: Sequence[str], swarm_paths: Iterable[Path]) -> dict[str, Any]:
    """Raise unless every seed is free: not held-out, not FUZZ*, not recorded by the swarm, no duplicates."""
    paths = [Path(p) for p in swarm_paths]
    used = recorded_seeds(paths)
    bad = {s: reserved_reason(s) or "recorded by the swarm" for s in seeds if reserved_reason(s) or s in used}
    dup = [s for s, c in Counter(seeds).items() if c > 1]
    if bad or dup:
        raise SystemExit(f"seed check failed: reserved/used {bad}, duplicates {dup}")
    return {"scanned": [str(p) for p in paths if p.is_dir()], "swarm_seed_tokens": len(used),
            "checked": len(seeds), "conflicts": 0}


def default_swarm_paths(extra: Iterable[str] = ()) -> list[Path]:
    out = [REPO_ROOT / "data", REPO_ROOT / "docs" / "runs"]
    for e in extra:
        out += [Path(e), Path(e).parent / "docs" / "runs"]
    return out


# ---------------------------------------------------------------------------------------------------------
# Policies
# ---------------------------------------------------------------------------------------------------------

class StrategyBaseline:
    """The pre-existing rule autopilot (`balatro_env.strategy.decide`) behind the Policy contract."""

    def __init__(self, params: dict[str, Any] | None = None):
        from balatro_env import strategy
        from balatro_env.schemas import GameState, LegalActions

        self._decide, self._state, self._legal = strategy.decide, GameState, LegalActions

    def act(self, obs: dict[str, Any], legal: dict[str, Any]) -> dict[str, Any]:
        d = self._decide(self._state.model_validate(obs), self._legal.model_validate(legal))
        if d is None:
            raise RuntimeError(f"strategy.decide returned no action in phase {obs.get('phase')}")
        return {"type": d.action.type.value, "params": d.action.params}


def load_policy(spec: str) -> Callable[..., Any]:
    """`strategy` (the legacy baseline) or `module:Class`."""
    if spec == "strategy":
        return StrategyBaseline
    mod, _, attr = spec.partition(":")
    return getattr(importlib.import_module(mod), attr or "Policy")


# ---------------------------------------------------------------------------------------------------------
# One run
# ---------------------------------------------------------------------------------------------------------

class Runner:
    """Owns the single headless engine; replaces it after an engine error."""

    def __init__(self, deck: str = DECK, stake: int = STAKE, max_steps: int = MAX_STEPS,
                 record_dir: str | None = None, agent: str = "test-heuristic-bench"):
        self.deck, self.stake, self.max_steps = deck, stake, max_steps
        self._env_kw = {"record_dir": record_dir, "agent": agent}
        self.env = None
        self.boot_s = 0.0

    def _boot(self) -> None:
        from balatro_env.headless.env import HeadlessEnv

        t = time.perf_counter()
        self.env = HeadlessEnv(**self._env_kw)
        self.boot_s = time.perf_counter() - t

    def close(self) -> None:
        if self.env is not None:
            self.env.close()
            self.env = None

    def play(self, make_policy: Callable[[], Any], seed: str) -> dict[str, Any]:
        """Play one run to its end. Never raises for policy/bridge/engine faults: they are `status` values and
        the run counts as a loss at the point reached."""
        from balatro_env.headless.engine import EngineError

        wall0, cpu0 = time.perf_counter(), time.process_time()
        if self.env is None:
            self._boot()
        status, error = "ok", None
        steps = clears = skips = 0
        policy_s = 0.0
        phase_s: dict[str, float] = {}
        obs: dict[str, Any] = {}
        try:
            policy = make_policy()
            obs, legal = self.env.reset(seed=seed, deck=self.deck, stake=self.stake)
            done = False
            while not done:
                if steps >= self.max_steps:
                    status, error = "step_limit", f"{steps} steps in phase {obs.get('phase')}"
                    break
                t = time.perf_counter()
                try:
                    action = policy.act(obs, legal)
                    if not isinstance(action, dict) or not isinstance(action.get("type"), str):
                        raise TypeError(f"act() returned {action!r}, not a bridge action")
                except Exception as e:
                    status = "policy_error"
                    where = "".join(traceback.format_tb(e.__traceback__, limit=-2)).strip()
                    error = f"phase {obs.get('phase')}: {type(e).__name__}: {str(e)[:300]} | {where[-300:]}"
                    break
                finally:
                    dt = time.perf_counter() - t
                    policy_s += dt
                    phase_s[obs.get("phase")] = phase_s.get(obs.get("phase"), 0.0) + dt
                obs, legal, done, info = self.env.step(action)
                if not info["ok"]:
                    status, error = "illegal_action", f"{json.dumps(action)[:300]} -> {info.get('error')}"
                    break
                steps += 1
                if action["type"] == "SKIP_BLIND":
                    skips += 1
                elif action["type"] == "PLAY_HAND" and (obs.get("phase") == "ROUND_EVAL" or obs.get("won")):
                    clears += 1
        except EngineError as e:
            status, error = "engine_error", str(e)[:600]
            self.close()
        won = status == "ok" and bool(obs.get("won"))
        blind = obs.get("blind") or {}
        need, got = blind.get("chips_needed") or 0, blind.get("chips_scored") or 0
        # Dense fitness (PLAN "Fitness" 1): blinds passed, plus how close the losing blind came.
        partial = 0.0
        if not won:
            partial = 1.0 + (max(-1.0, min(0.0, math.log(got / need))) if status == "ok" and need > 0 and got > 0
                             else -1.0)
        return {
            "seed": seed, "status": status, "won": won, "ante": obs.get("ante"), "round": obs.get("round"),
            "clears": clears, "skips": skips, "fitness": round(clears + skips + partial, 4),
            "lost_to": None if won else blind.get("key"), "lost_scored": None if won else got,
            "lost_needed": None if won else need, "money": obs.get("money"),
            "jokers": [j.get("key") for j in obs.get("jokers") or []],
            "steps": steps, "wall_s": round(time.perf_counter() - wall0, 3),
            "cpu_s": round(time.process_time() - cpu0, 3), "policy_s": round(policy_s, 3),
            "policy_s_by_phase": {k: round(v, 3) for k, v in phase_s.items()}, "error": error,
        }


# ---------------------------------------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------------------------------------

def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def stdev(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        return float("nan")
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval for a proportion."""
    if n == 0:
        return (0.0, 1.0)
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - h) / d), min(1.0, (c + h) / d))


def bootstrap_ci(xs: Sequence[float], draws: int = 4000, seed: int = 0) -> tuple[float, float]:
    """95% percentile bootstrap interval of the mean (of paired differences when `xs` are differences)."""
    if len(xs) < 2:
        return (float("nan"), float("nan"))
    rng, n = random.Random(seed), len(xs)
    means = sorted(sum(rng.choices(xs, k=n)) / n for _ in range(draws))
    return (means[int(0.025 * draws)], means[int(0.975 * draws) - 1])


def sign_test(diffs: Sequence[float]) -> dict[str, Any]:
    """Exact two-sided sign test on the non-zero differences."""
    pos, neg = sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)
    n = pos + neg
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(min(pos, neg) + 1)) / 2 ** n) if n else 1.0
    return {"better": pos, "worse": neg, "ties": len(diffs) - n, "p": p}


def paired_effect(base: Sequence[float], cand: Sequence[float]) -> dict[str, Any]:
    """Candidate minus baseline on the same seeds: mean difference, bootstrap CI, Cohen's d_z, sign test."""
    diffs = [c - b for b, c in zip(base, cand, strict=True)]
    sd = stdev(diffs)
    lo, hi = bootstrap_ci(diffs)
    return {"n": len(diffs), "mean_diff": mean(diffs), "ci95": [lo, hi],
            "dz": mean(diffs) / sd if sd and sd == sd else float("nan"), **sign_test(diffs)}


def summarize(runs: Sequence[dict[str, Any]]) -> dict[str, Any]:
    n = len(runs)
    if not n:
        return {"runs": 0}
    wins = sum(r["won"] for r in runs)
    wall, cpu, pol = (sum(r[k] for r in runs) for k in ("wall_s", "cpu_s", "policy_s"))
    out: dict[str, Any] = {
        "runs": n, "wins": wins, "win_rate": wins / n, "win_ci95": list(wilson(wins, n)),
        "failures": dict(Counter(r["status"] for r in runs if r["status"] != "ok")),
        "ante_hist": dict(sorted(Counter(r["ante"] for r in runs).items(), key=lambda kv: str(kv[0]))),
        "skips": sum(r["skips"] for r in runs),
        "clear_count_mismatch": sum(r["status"] == "ok" and r["round"] is not None
                                    and r["clears"] != r["round"] - (0 if r["won"] else 1) for r in runs),
        "wall_s": round(wall, 1), "cpu_s": round(cpu, 1), "policy_s": round(pol, 1),
        "policy_s_by_phase": {k: round(v, 1) for k, v in sum(
            (Counter(r.get("policy_s_by_phase") or {}) for r in runs), Counter()).most_common()},
        "steps": sum(r["steps"] for r in runs),
        "runs_per_wall_hour": 3600 * n / wall if wall else None,
        "runs_per_cpu_hour": 3600 * n / cpu if cpu else None,
        "wall_s_per_run": {"mean": wall / n, "max": max(r["wall_s"] for r in runs)},
    }
    for k in ("ante", "clears", "fitness"):
        xs = [float(r[k] or 0) for r in runs]
        out[k] = {"mean": mean(xs), "sd": stdev(xs), "ci95": list(bootstrap_ci(xs)), "max": max(xs)}
    return out


# ---------------------------------------------------------------------------------------------------------
# Provenance and result files
# ---------------------------------------------------------------------------------------------------------

def _sha(paths: Iterable[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(p.name.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


@functools.lru_cache(maxsize=1)
def versions() -> dict[str, Any]:
    import lupa

    from balatro_env.headless.source import extract_source, game_version

    pkg = Path(__file__).resolve().parents[1]
    return {
        "python": platform.python_version(), "platform": platform.platform(), "lupa": lupa.__version__,
        "cpu": platform.processor(), "game": game_version(extract_source()),
        "bridge_sha": _sha([BRIDGE_DIR / "main.lua", BRIDGE_DIR / "lovely.toml"]),
        "bench_sha": _sha([Path(__file__)]),
        # every module a policy can import (policy/, strategy, solver, ...), bench excluded
        "code_sha": _sha(p for p in pkg.rglob("*.py") if p != Path(__file__).resolve()),
    }


def read_results(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(header, runs) of a results file written by `run_experiment`."""
    header: dict[str, Any] = {}
    runs: list[dict[str, Any]] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        kind = row.pop("kind", None)
        if kind == "header":
            header = row
        elif kind == "run":
            runs.append(row)
    return header, runs


def log_experiment(row: dict[str, Any]) -> None:
    EXPERIMENTS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(EXPERIMENTS_LOG, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"logged_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **row}) + "\n")


def run_experiment(runner: Runner, policy_spec: str, params: dict[str, Any] | None, seeds: Sequence[str],
                   out: Path, label: str, seed_check: dict[str, Any], budget_s: float | None = None,
                   resume: bool = False, quiet: bool = False) -> list[dict[str, Any]]:
    """Play `seeds` in order with a fresh policy each, appending one line per finished run to `out`.
    `budget_s` stops before starting a run once the wall budget is spent; `resume` skips seeds already in
    `out` (same policy, params and code only: the header must match)."""
    cls = load_policy(policy_spec)
    header = {"kind": "header", "label": label, "policy": policy_spec, "params": params,
              "deck": runner.deck, "stake": runner.stake, "max_steps": runner.max_steps,
              "seeds": list(seeds), "seed_check": seed_check, "versions": versions(),
              "command": " ".join(sys.argv), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    done: list[dict[str, Any]] = []
    if out.exists():
        if not resume:
            raise SystemExit(f"{out} exists; pass --resume to continue it or choose another --label")
        old, done = read_results(out)
        same = ("policy", "params", "deck", "stake", "max_steps")
        if any(old.get(k) != header[k] for k in same) or old["versions"]["code_sha"] != header["versions"]["code_sha"]:
            raise SystemExit(f"{out}: header differs (policy/params/code changed); not resuming")
    else:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(header) + "\n", encoding="utf-8", newline="\n")
    have = {r["seed"] for r in done}
    t0 = time.perf_counter()
    with open(out, "a", encoding="utf-8", newline="\n") as f:
        for seed in seeds:
            if seed in have:
                continue
            if budget_s is not None and time.perf_counter() - t0 >= budget_s:
                break
            r = runner.play(lambda: cls(params=params), seed)
            done.append(r)
            f.write(json.dumps({"kind": "run", **r}) + "\n")
            f.flush()
            if not quiet:
                print(f"{len(done):4d} {seed} {r['status']:<14} won={int(r['won'])} ante={r['ante']} "
                      f"clears={r['clears']} fit={r['fitness']:.2f} steps={r['steps']} wall={r['wall_s']:.1f}s"
                      + (f"  {r['error'][:160]}" if r["error"] else ""), flush=True)
    order = {s: i for i, s in enumerate(seeds)}
    return sorted((r for r in done if r["seed"] in order), key=lambda r: order[r["seed"]])


def compare_runs(base: Sequence[dict[str, Any]], cand: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Paired comparison on the seeds both sides finished."""
    b, c = {r["seed"]: r for r in base}, {r["seed"]: r for r in cand}
    seeds = [s for s in b if s in c]
    out: dict[str, Any] = {"paired_seeds": len(seeds)}
    for k in ("fitness", "clears", "ante", "won"):
        out[k] = paired_effect([float(b[s][k] or 0) for s in seeds], [float(c[s][k] or 0) for s in seeds])
    return out


# ---------------------------------------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------------------------------------

def _fmt_summary(s: dict[str, Any]) -> str:
    if not s.get("runs"):
        return "no runs"
    a, c, f = s["ante"], s["clears"], s["fitness"]
    return (f"runs {s['runs']}  wins {s['wins']} ({s['win_rate']:.1%}, 95% CI {s['win_ci95'][0]:.1%}-"
            f"{s['win_ci95'][1]:.1%})  failures {s['failures'] or 0}\n"
            f"ante mean {a['mean']:.2f} [{a['ci95'][0]:.2f}, {a['ci95'][1]:.2f}] max {a['max']:.0f}  "
            f"hist {s['ante_hist']}\n"
            f"clears (skips not counted) mean {c['mean']:.2f} [{c['ci95'][0]:.2f}, {c['ci95'][1]:.2f}] "
            f"max {c['max']:.0f}  skips {s['skips']}  count mismatches {s['clear_count_mismatch']}\n"
            f"fitness mean {f['mean']:.3f} [{f['ci95'][0]:.3f}, {f['ci95'][1]:.3f}] sd {f['sd']:.3f}\n"
            f"wall {s['wall_s']}s ({s['wall_s_per_run']['mean']:.2f} s/run, max {s['wall_s_per_run']['max']:.1f}) "
            f"cpu {s['cpu_s']}s  policy share {s['policy_s'] / s['wall_s']:.0%} {s['policy_s_by_phase'] or ''}  "
            f"steps {s['steps']}\n"
            f"runs/hour: {s['runs_per_wall_hour']:.0f} wall, {s['runs_per_cpu_hour']:.0f} CPU (one worker)")


def _fmt_compare(c: dict[str, Any]) -> str:
    lines = [f"paired seeds {c['paired_seeds']} (candidate - baseline)"]
    for k in ("fitness", "clears", "ante", "won"):
        e = c[k]
        lines.append(f"  {k:<8} diff {e['mean_diff']:+.3f}  95% CI [{e['ci95'][0]:+.3f}, {e['ci95'][1]:+.3f}]  "
                     f"d_z {e['dz']:+.2f}  better/worse/tie {e['better']}/{e['worse']}/{e['ties']}  "
                     f"sign p {e['p']:.4f}")
    return "\n".join(lines)


def _load_params(path: str | None) -> dict[str, Any] | None:
    return json.loads(Path(path).read_text(encoding="utf-8")) if path else None


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--deck", default=DECK)
    p.add_argument("--stake", type=int, default=STAKE)
    p.add_argument("--max-steps", type=int, default=MAX_STEPS)
    p.add_argument("--swarm-data", action="append", default=[], metavar="DIR",
                   help="extra swarm data dir to scan for used seeds (its sibling docs/runs too); repeatable")
    p.add_argument("--record-dir", help="record trajectories here (agent test-heuristic-bench); off by default")


def cmd_run(a: argparse.Namespace) -> int:
    seeds = bench_seeds(a.role, a.start, a.n)
    check = check_seeds(seeds, default_swarm_paths(a.swarm_data))
    out = Path(a.out) if a.out else RESULTS_DIR / f"{a.label}.jsonl"
    runner = Runner(a.deck, a.stake, a.max_steps, a.record_dir)
    params = _load_params(a.params)
    try:
        runs = run_experiment(runner, a.policy, params, seeds, out, a.label, check, a.budget_s, a.resume)
    finally:
        runner.close()
    s = summarize(runs)
    print(_fmt_summary(s))
    log_experiment({"kind": "run", "label": a.label, "policy": a.policy, "params_file": a.params,
                    "seed_role": a.role, "seed_start": a.start, "seed_n": a.n, "results": str(out.relative_to(REPO_ROOT))
                    if out.is_relative_to(REPO_ROOT) else str(out), "command": " ".join(sys.argv),
                    "versions": versions(), "summary": s})
    return 0


def cmd_compare(a: argparse.Namespace) -> int:
    (hb, base), (hc, cand) = read_results(Path(a.baseline)), read_results(Path(a.candidate))
    for k in ("deck", "stake"):
        if hb.get(k) != hc.get(k):
            raise SystemExit(f"{k} differs: {hb.get(k)} vs {hc.get(k)}")
    c = compare_runs(base, cand)
    print(f"baseline  {hb.get('label')}: {_fmt_summary(summarize(base))}\n")
    print(f"candidate {hc.get('label')}: {_fmt_summary(summarize(cand))}\n")
    print(_fmt_compare(c))
    if a.log:
        log_experiment({"kind": "compare", "baseline": a.baseline, "candidate": a.candidate,
                        "command": " ".join(sys.argv), "comparison": c})
    return 0


def cmd_summary(a: argparse.Namespace) -> int:
    for path in a.results:
        header, runs = read_results(Path(path))
        print(f"{header.get('label')} ({header.get('policy')}, code {header['versions']['code_sha']}):\n"
              f"{_fmt_summary(summarize(runs))}\n")
    return 0


def promotion_blocks() -> list[dict[str, Any]]:
    """Promotion seed blocks already consumed (rows the `promote` command logged before playing)."""
    if not EXPERIMENTS_LOG.is_file():
        return []
    rows = (json.loads(line) for line in EXPERIMENTS_LOG.read_text(encoding="utf-8").splitlines() if line.strip())
    return [r for r in rows if r.get("kind") == "promote_block"]


def cmd_pair(a: argparse.Namespace) -> int:
    """Champion vs challenger on the same seeds in one process (so both sides run the same code). With role `P`
    (`promote`) it is a promotion test: the block is logged as consumed before the first run, so a block can
    decide one promotion only (re-running the same label resumes it)."""
    promotion = a.role == "P"
    seeds = bench_seeds(a.role, a.start, a.n)
    mine = False
    for b in promotion_blocks() if promotion else ():
        if b["label"] == a.label:
            if (b["seed_start"], b["seed_n"]) != (a.start, a.n):
                raise SystemExit(f"promotion {a.label} was started on P[{b['seed_start']}, +{b['seed_n']})")
            mine = True
        elif a.start < b["seed_start"] + b["seed_n"] and b["seed_start"] < a.start + a.n:
            raise SystemExit(f"P[{a.start}, +{a.n}) overlaps the block of promotion {b['label']}; use fresh seeds")
    check = check_seeds(seeds, default_swarm_paths(a.swarm_data))
    if promotion and not mine:
        log_experiment({"kind": "promote_block", "label": a.label, "seed_start": a.start, "seed_n": a.n})
    runner = Runner(a.deck, a.stake, a.max_steps, a.record_dir)
    sides = {"champion": (a.champion_policy, _load_params(a.champion_params)),
             "challenger": (a.policy, _load_params(a.params))}
    runs: dict[str, list[dict[str, Any]]] = {}
    try:
        for side, (spec, params) in sides.items():
            runs[side] = run_experiment(runner, spec, params, seeds, RESULTS_DIR / f"{a.label}-{side}.jsonl",
                                        f"{a.label}-{side}", check, resume=True, quiet=a.quiet)
    finally:
        runner.close()
    c = compare_runs(runs["champion"], runs["challenger"])
    for side in sides:
        print(f"{side}: {_fmt_summary(summarize(runs[side]))}\n")
    print(_fmt_compare(c))
    row = {"kind": "promote" if promotion else "pair", "label": a.label, "seed_role": a.role,
           "seed_start": a.start, "seed_n": a.n,
           "champion": {"policy": a.champion_policy, "params_file": a.champion_params,
                        "summary": summarize(runs["champion"])},
           "challenger": {"policy": a.policy, "params_file": a.params, "summary": summarize(runs["challenger"])},
           "comparison": c, "command": " ".join(sys.argv), "versions": versions()}
    if promotion:
        row["alpha"] = a.alpha
        row["promote"] = c["fitness"]["mean_diff"] > 0 and c["fitness"]["p"] < a.alpha
        print(f"verdict: {'PROMOTE challenger' if row['promote'] else 'KEEP champion'} "
              f"(fitness mean diff > 0 and sign p < {a.alpha})")
    log_experiment(row)
    return 0


def cmd_seeds(a: argparse.Namespace) -> int:
    seeds = bench_seeds(a.role, a.start, a.n)
    print(json.dumps(check_seeds(seeds, default_swarm_paths(a.swarm_data))), file=sys.stderr)
    print("\n".join(seeds))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="balatro_env.policy.bench", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="play seeds [start, start+n) of a role with one policy")
    r.add_argument("--policy", default="balatro_env.policy:Policy", help="'strategy' or module:Class")
    r.add_argument("--params", help="JSON params file passed to Policy(params=...)")
    r.add_argument("--role", choices=sorted(ROLES), required=True)
    r.add_argument("--start", type=int, default=0)
    r.add_argument("--n", type=int, required=True)
    r.add_argument("--label", required=True)
    r.add_argument("--out", help=f"results file (default {RESULTS_DIR.relative_to(REPO_ROOT)}/<label>.jsonl)")
    r.add_argument("--budget-s", type=float, help="start no new run after this many wall seconds")
    r.add_argument("--resume", action="store_true")
    _add_common(r)
    r.set_defaults(fn=cmd_run)

    c = sub.add_parser("compare", help="paired comparison of two results files on their common seeds")
    c.add_argument("baseline")
    c.add_argument("candidate")
    c.add_argument("--log", action="store_true", help="append the comparison to experiments.jsonl")
    c.set_defaults(fn=cmd_compare)

    s = sub.add_parser("seeds", help="print (and check) seeds of a role")
    s.add_argument("--role", choices=sorted(ROLES), required=True)
    s.add_argument("--start", type=int, default=0)
    s.add_argument("--n", type=int, required=True)
    s.add_argument("--swarm-data", action="append", default=[], metavar="DIR")
    s.set_defaults(fn=cmd_seeds)

    m = sub.add_parser("summary", help="summarize results files")
    m.add_argument("results", nargs="+")
    m.set_defaults(fn=cmd_summary)

    for name, role, text in (("pair", None, "champion vs challenger on the same seeds, one process"),
                             ("promote", "P", "promotion test of a challenger on a fresh P seed block")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--champion-policy", default="strategy")
        p.add_argument("--champion-params")
        p.add_argument("--policy", default="balatro_env.policy:Policy", help="challenger: 'strategy' or module:Class")
        p.add_argument("--params", help="challenger params JSON")
        if role is None:
            p.add_argument("--role", choices=sorted(set(ROLES) - {"P"}), required=True)
        p.add_argument("--start", type=int, required=True)
        p.add_argument("--n", type=int, required=True)
        p.add_argument("--label", required=True)
        p.add_argument("--alpha", type=float, default=0.05)
        p.add_argument("--quiet", action="store_true")
        _add_common(p)
        p.set_defaults(fn=cmd_pair, **({"role": role} if role else {}))

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
