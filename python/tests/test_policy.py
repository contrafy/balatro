"""Heuristic policy (balatro_env.policy.Policy). Engine-backed tests need Balatro.exe + lupa, like test_headless."""

from __future__ import annotations

import json

import pytest

from balatro_env.data.legality import check_action
from balatro_env.headless.source import find_exe
from balatro_env.policy import SPEC, Policy, load_params
from balatro_env.policy import params as P
from balatro_env.policy.bench import bench_seed

needs_engine = pytest.mark.skipif(find_exe() is None, reason="Balatro.exe not found (set BALATRO_EXE)")


@pytest.fixture(scope="module", autouse=True)
def _quiet_faulthandler():
    """LuaJIT raises Lua errors as SEH exceptions its own pcall catches (see test_headless): not crashes."""
    import faulthandler

    was = faulthandler.is_enabled()
    faulthandler.disable()
    yield
    if was:
        faulthandler.enable()


def test_params_reject_unknown_names_and_override_defaults(tmp_path):
    with pytest.raises(KeyError, match="w_gian"):
        load_params({"w_gian": 1.0})
    p = load_params({"w_gain": 3.0})
    assert p["w_gain"] == 3.0 and p["w_need"] == SPEC["w_need"][0]
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"max_rerolls": 0}))
    assert load_params(str(f))["max_rerolls"] == 0


def test_published_param_files_match_spec():
    """default.json / bounds.json are what the optimizer reads: same names as SPEC, defaults inside bounds."""
    default = json.loads(P.DEFAULT_PATH.read_text())
    bounds = json.loads((P.PARAMS_DIR / "bounds.json").read_text())
    assert set(default) == set(SPEC) == set(bounds)
    for k, v in default.items():
        assert bounds[k]["lo"] <= v <= bounds[k]["hi"], k


def _hand(*cards):
    return [{"index": i + 1, "rank": r, "suit": s, "facing": "front"} for i, (r, s) in enumerate(cards)]


def test_death_targets_convert_a_lower_card_left_of_the_model():
    """Death turns every selected card into the RIGHTMOST one: the copied (best) card must be the higher index."""
    d = {"hand": _hand(("2", "Hearts"), ("King", "Spades"), ("5", "Clubs"), ("Ace", "Clubs"))}
    dom = {"subset": {"of": [1, 2, 3, 4], "min": 2, "max": 2}}
    assert Policy._targets(d, "c_death", dom) == [1, 4]
    # the best card leftmost: nothing lower lies left of it, so the tarot is not taken by rule
    d = {"hand": _hand(("Ace", "Clubs"), ("2", "Hearts"))}
    assert Policy._targets(d, "c_death", {"subset": {"of": [1, 2], "min": 2, "max": 2}}) is None


def test_suit_tarot_targets_skip_cards_already_of_that_suit():
    d = {"hand": _hand(("2", "Hearts"), ("3", "Spades"), ("4", "Hearts"), ("9", "Clubs"))}
    dom = {"subset": {"of": [1, 2, 3, 4], "min": 1, "max": 3}}
    assert Policy._targets(d, "c_sun", dom) == [2, 4]


def test_fallback_is_a_legal_progress_action():
    legal = {"actions": [
        {"type": "SELL_JOKER", "params": {"index": {"one_of": [1]}}},
        {"type": "SELECT_PACK_CARD", "params": {"index": {"one_of": [2]},
                                                "targets": {"subset": {"of": [1, 2, 3], "min": 1, "max": 2}}}},
    ]}
    a = Policy._fallback(legal)
    assert a == {"type": "SELECT_PACK_CARD", "params": {"index": 2, "targets": [1]}}
    assert check_action(legal, a) is None


@pytest.fixture(scope="module")
def env():
    pytest.importorskip("lupa")
    from balatro_env.headless import HeadlessEnv

    e = HeadlessEnv(agent="test-policy")
    yield e
    e.close()


@needs_engine
def test_hopeless_round_maximizes_score_instead_of_junk_plays(env):
    """When no sampled line clears, the solver's tie-breaks (unused-hand $, fewer discards) pick single-card plays;
    the policy plays its highest expected score instead (partial credit, Mr. Bones)."""
    from balatro_env.solver import best_round_plan

    obs, legal = env.reset(seed=bench_seed("X", 900), deck="b_black", stake=8)
    pol = Policy()
    while obs["phase"] != "SELECTING_HAND":
        obs, legal, _done, _info = env.step(pol.act(obs, legal))
    obs = dict(obs, discards_remaining=0, blind=dict(obs["blind"], chips_needed=10 ** 9))
    a = pol.act(obs, legal)
    plan = best_round_plan(obs, pol.est, samples=int(pol.p["hand_samples"]), time_budget_s=1e9, seed=0)
    best = max(plan, key=lambda r: r["exp_score"])
    assert a == {"type": "PLAY_HAND", "params": {"card_indices": sorted(best["cards"])}}


@needs_engine
def test_policy_plays_a_gold_run_with_only_legal_actions(env):
    obs, legal = env.reset(seed=bench_seed("X", 901), deck="b_black", stake=8)
    pol = Policy()
    phases = set()
    for _ in range(600):
        a = pol.act(obs, legal)
        assert check_action(legal, a) is None
        phases.add(obs["phase"])
        obs, legal, done, info = env.step(a)
        assert info["ok"], (a, info.get("error"))
        if done:
            break
    assert done
    assert {"BLIND_SELECT", "SELECTING_HAND", "ROUND_EVAL", "SHOP"} <= phases


def _shop_state(boss):
    ranks = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "Jack", "Queen", "King", "Ace"]
    suits = ["Spades", "Hearts", "Clubs", "Diamonds"]
    cards = [{"id": i + 1, "rank": r, "suit": s, "remaining": True}
             for i, (r, s) in enumerate((r, s) for s in suits for r in ranks)]
    return {"phase": "SHOP", "ante": 2, "money": 10, "stake": 8, "hand_size": 8, "hands_per_round": 3,
            "discards_per_round": 2, "joker_slots": 6, "jokers": [], "hand_levels": {}, "hand": [],
            "deck": {"cards": cards},
            "blind_select": {"choices": {"Small": {"chips": 1000, "state": "Defeated"},
                                         "Big": {"chips": 1500, "state": "Upcoming"},
                                         "Boss": {"chips": 2000, "state": "Upcoming", "name": boss}}}}


def test_headroom_reads_the_boss_rule():
    """The Needle leaves one hand: the three-hand sum overstates it (FINDINGS 6.1); The Plant switches faces off."""
    pol = Policy()
    plain = pol._ctx(_shop_state("The Hook"))["headroom"]
    needle = pol._ctx(_shop_state("The Needle"))["headroom"]
    assert needle == pytest.approx(plain / (3 * pol.p["cap_eff"]))
    assert pol._ctx(_shop_state("The Plant"))["headroom"] < plain
