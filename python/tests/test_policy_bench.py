"""Benchmark harness tests (balatro_env.policy.bench). The run tests need Balatro.exe + lupa, like test_headless."""

from __future__ import annotations

import json

import pytest

from balatro_env.data.seeds import eval_seeds, fuzz_seed, is_valid_seed, reserved_reason
from balatro_env.headless.source import find_exe
from balatro_env.policy import bench

needs_engine = pytest.mark.skipif(find_exe() is None, reason="Balatro.exe not found (set BALATRO_EXE)")


# -- seeds ------------------------------------------------------------------------------------------------

def test_role_seed_sets_are_valid_unique_and_disjoint():
    sets = {role: bench.bench_seeds(role, 0, 3000) for role in bench.ROLES}
    every = [s for seeds in sets.values() for s in seeds]
    assert len(set(every)) == len(every)
    assert all(is_valid_seed(s) and reserved_reason(s) is None for s in every)
    # windows of one role never overlap, so rotated generations and fresh promotion ranges are distinct
    assert not set(bench.bench_seeds("T", 0, 500)) & set(bench.bench_seeds("T", 500, 500))


def test_check_seeds_rejects_reserved_and_swarm_seeds(tmp_path):
    data = tmp_path / "data"
    (data / "trajectories" / "2026-11-30").mkdir(parents=True)
    (data / "trajectories" / "2026-11-30" / "AB12CD34_7801_1791991787809.jsonl.gz").write_bytes(b"")
    (data / "swarm_state.json").write_text(json.dumps({"used_seeds": ["ZY6GJXIG"]}))
    free = bench.bench_seeds("X", 0, 5)
    assert bench.check_seeds(free, [data])["conflicts"] == 0
    for taken in (next(iter(eval_seeds())), fuzz_seed(7), "AB12CD34", "ZY6GJXIG"):
        with pytest.raises(SystemExit, match=taken):
            bench.check_seeds([*free, taken], [data])
    with pytest.raises(SystemExit, match="duplicates"):
        bench.check_seeds([free[0], free[0]], [data])


# -- statistics -------------------------------------------------------------------------------------------

def test_sign_test_exact_p():
    r = bench.sign_test([1.0] * 9 + [-1.0] + [0.0] * 4)
    assert (r["better"], r["worse"], r["ties"]) == (9, 1, 4)
    assert r["p"] == pytest.approx(22 / 1024)
    assert bench.sign_test([0.0, 0.0])["p"] == 1.0


def test_paired_effect_separates_a_real_shift_from_noise():
    base = [float(i % 7) for i in range(60)]
    shifted = bench.paired_effect(base, [b + (0.5 if i % 3 else 0.4) for i, b in enumerate(base)])
    assert shifted["mean_diff"] == pytest.approx(0.4667, abs=1e-3)
    assert shifted["ci95"][0] > 0 and shifted["p"] < 0.001
    noise = bench.paired_effect(base, [b + (1 if i % 2 else -1) for i, b in enumerate(base)])
    assert noise["ci95"][0] < 0 < noise["ci95"][1] and noise["p"] == 1.0


# -- runs on the headless engine --------------------------------------------------------------------------

class _SkipThenHighCard:
    """Skips the first blind offered, then plays single cards: loses the Big Blind of ante 1."""

    def __init__(self, params=None):
        self.skipped = False

    def act(self, obs, legal):
        types = [a["type"] for a in legal["actions"]]
        if "SKIP_BLIND" in types and not self.skipped:
            self.skipped = True
            return {"type": "SKIP_BLIND", "params": {}}
        if "SELECT_BLIND" in types:
            return {"type": "SELECT_BLIND", "params": {}}
        return {"type": "PLAY_HAND", "params": {"card_indices": [1]}}


class _Illegal:
    def __init__(self, params=None):
        pass

    def act(self, obs, legal):
        return {"type": "CASH_OUT", "params": {}}


class _Raises:
    def __init__(self, params=None):
        pass

    def act(self, obs, legal):
        raise KeyError("boom")


@pytest.fixture(scope="module")
def runner():
    pytest.importorskip("lupa")
    import faulthandler

    faulthandler.disable()  # LuaJIT raises Lua errors as SEH exceptions on Windows (see test_headless)
    r = bench.Runner()
    yield r
    r.close()


@needs_engine
def test_skipped_blind_is_not_a_clear(runner):
    r = runner.play(_SkipThenHighCard, bench.bench_seed("X", 100))
    assert (r["status"], r["won"], r["skips"], r["clears"], r["ante"]) == ("ok", False, 1, 0, 1)
    assert r["lost_to"] == "bl_big" and r["lost_scored"] < r["lost_needed"]
    assert 1.0 <= r["fitness"] < 2.0  # one blind passed (the skip) + partial credit on the lost one


@needs_engine
def test_policy_faults_are_failures_not_crashes(runner):
    seed = bench.bench_seed("X", 101)
    illegal = runner.play(_Illegal, seed)
    assert illegal["status"] == "illegal_action" and "CASH_OUT" in illegal["error"]
    raised = runner.play(_Raises, seed)
    assert raised["status"] == "policy_error" and "boom" in raised["error"]
    assert illegal["fitness"] == raised["fitness"] == 0 and not raised["won"]
    # the engine is still usable for the next run
    assert runner.play(bench.StrategyBaseline, seed)["status"] == "ok"


@needs_engine
def test_same_seed_same_policy_is_reproducible_and_resumable(runner, tmp_path):
    seeds = bench.bench_seeds("X", 102, 3)
    game = ("status", "won", "ante", "round", "clears", "skips", "fitness", "lost_to", "lost_scored", "jokers",
            "steps")
    out = tmp_path / "r.jsonl"
    first = bench.run_experiment(runner, "strategy", None, seeds[:2], out, "t", {}, quiet=True)
    resumed = bench.run_experiment(runner, "strategy", None, seeds, out, "t", {}, resume=True, quiet=True)
    assert [r["seed"] for r in resumed] == seeds
    assert len(bench.read_results(out)[1]) == 3  # the two finished seeds were not replayed
    again = [runner.play(bench.StrategyBaseline, s) for s in seeds]
    assert [[r[k] for k in game] for r in again] == [[r[k] for k in game] for r in resumed]
    assert resumed[:2] == first
    with pytest.raises(SystemExit, match="exists"):
        bench.run_experiment(runner, "strategy", None, seeds, out, "t", {}, quiet=True)
    c = bench.compare_runs(resumed, again)
    assert c["paired_seeds"] == 3 and c["fitness"]["mean_diff"] == 0 and c["fitness"]["ties"] == 3


# -- optimizer --------------------------------------------------------------------------------------------

def test_mutants_stay_in_bounds_keep_integer_params_integer_and_leave_frozen_params():
    import random

    from balatro_env.policy.optimize import mutate

    bounds = {"w": (0.0, 1.0), "k": (0, 8), "edge": (0.0, 2.0), "frozen": (0.0, 9.0)}
    base = {"w": 0.5, "k": 2, "edge": 2.0, "frozen": 3.0, "unbounded": 7}
    rng = random.Random(1)
    moved = set()
    for _ in range(300):
        m = mutate(base, bounds, ["w", "k", "edge"], sigma=0.6, coords=2, rng=rng)
        assert set(m) == set(base) and m["frozen"] == 3.0 and m["unbounded"] == 7
        assert all(bounds[k][0] <= m[k] <= bounds[k][1] for k in ("w", "k", "edge"))
        assert isinstance(m["k"], int)
        changed = {k for k in base if m[k] != base[k]}
        assert len(changed) <= 2
        moved |= changed
    assert moved == {"w", "k", "edge"}
