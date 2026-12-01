"""Programmatic Black Deck / Gold Stake policy (docs/heuristic/ENGINEERING.md).

    from balatro_env.policy import Policy
    action = Policy(params=None).act(obs, legal)   # one fresh Policy per game
"""
from balatro_env.policy.params import SPEC, load as load_params
from balatro_env.policy.policy import Policy

__all__ = ["Policy", "SPEC", "load_params"]
