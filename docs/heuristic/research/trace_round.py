"""Print the visible hand at every in-round decision of the policy for the first N blinds of a seed (diagnosis only).

    cd python && PYTHONPATH="$PWD" <venv python> ../docs/heuristic/research/trace_round.py HRBSBJJR [max_blinds]

One process, one headless engine. Never pass held-out eval seeds.
"""

from __future__ import annotations

import sys

from balatro_env.headless import HeadlessEnv
from balatro_env.policy import Policy

R = {"Ace": "A", "King": "K", "Queen": "Q", "Jack": "J", "10": "T"}


def card(c):
    return (R.get(str(c.get("rank")), str(c.get("rank"))) + str(c.get("suit") or "?")[0].lower()) if c.get("facing") != "back" else "??"


def main():
    seed = sys.argv[1]; max_blinds = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    env = HeadlessEnv(agent="test-heuristic-research-trace")
    pol = Policy(None)
    obs, legal = env.reset(seed=seed, deck="b_black", stake=8)
    blinds = 0
    for _ in range(400):
        a = pol.act(obs, legal)
        if obs.get("phase") == "SELECTING_HAND":
            b = obs.get("blind") or {}
            hand = obs.get("hand") or []
            idx = set(a["params"].get("card_indices") or [])
            shown = " ".join(("[" + card(c) + "]") if c.get("index") in idx else card(c) for c in hand)
            print(f"a{obs.get('ante')} {b.get('name')} {b.get('chips_scored')}/{b.get('chips_needed')} h{obs.get('hands_remaining')} d{obs.get('discards_remaining')} "
                  f"{a['type']:9s} {shown}   jokers: {[j.get('name') for j in obs.get('jokers') or []]}")
        elif obs.get("phase") == "BLIND_SELECT" and a["type"] == "SELECT_BLIND":
            blinds += 1
            if blinds > max_blinds: break
        obs, legal, done, info = env.step(a)
        if done:
            print("END", info.get("outcome"), "scored", (obs.get("blind") or {}).get("chips_scored"), "/", (obs.get("blind") or {}).get("chips_needed"))
            break


if __name__ == "__main__":
    main()
