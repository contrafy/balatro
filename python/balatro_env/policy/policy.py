"""Programmatic Gold-stake policy: tactical search for hands, a cheap parametric utility for everything strategic.

`Policy(params).act(obs, legal)` returns one bridge action `{"type", "params"}`. Every decision builds an ordered list
of candidate actions; the first one the bridge's `/legal` admits (data.legality.check_action) is returned, so the
policy never sends an illegal action. Only the public observation is read (no `hidden`, no draw order).

- SELECTING_HAND: solver.best_round_plan (Monte-Carlo over the public draw-pile composition, CRN, fixed sample count so
  decisions are deterministic) and solver.consumable_options for held hand tarots.
- SHOP / packs / blinds: U(a,s) = w_gain*G*(1 + w_need*deficit) + w_scale*S + w_syn*Y + E - w_risk*R (params.SPEC),
  G from cli.marginal_gain (round est with vs without the joker), deficit from the deck's best-hand quantile vs the
  ante's boss requirement.
"""
from __future__ import annotations

import math
import random

from balatro_env.data.legality import check_action
from balatro_env.policy import params as P
from balatro_env.policy import tables as T
from balatro_env.scripts import cli
from balatro_env.solver import TAROT_FX, RoundSolver, best_round_plan, consumable_options, default_estimate

DETERMINISTIC_BUDGET_S = 1e9  # the solver's time budget: sample counts, not wall time, bound the search


def _lst(v):
    return v if isinstance(v, list) else []


def _act(typ, **params):
    return {"type": typ, "params": params}


def _one_of(entry, name):
    return _lst(((entry.get("params") or {}).get(name) or {}).get("one_of"))


class Policy:
    def __init__(self, params=None):
        self.p = P.load(params)
        self.est = default_estimate()
        self._shop_id = None
        self._rerolls = 0
        self.debug = False  # True: self.notes holds the scored options of the last shop/pack decision
        self.notes = []

    # ---- entry point ---------------------------------------------------------------------------------------
    def act(self, obs, legal):
        phase = obs.get("phase")
        handler = {"SELECTING_HAND": self._hand, "SHOP": self._shop, "PACK_OPENING": self._pack,
                   "BLIND_SELECT": self._blind, "ROUND_EVAL": self._round_eval}.get(phase)
        cli._SHARE_MEMO.clear()  # keyed by id(obs): stale across observations
        if handler is not None:
            for a in handler(obs, legal):
                if a is not None and check_action(legal, a) is None:
                    return a
        return self._fallback(legal)

    @staticmethod
    def _fallback(legal):
        """First legal progress action with its minimal params (never a sale, a reorder or a new run)."""
        skip = {"REORDER", "SORT_HAND", "SELL_JOKER", "SELL_CONSUMABLE", "START_RUN", "USE_CONSUMABLE"}
        for e in sorted(_lst(legal.get("actions")), key=lambda e: e.get("type") not in ("SHOP_END", "SKIP_PACK")):
            if e.get("type") in skip:
                continue
            params = {}
            for name, dom in (e.get("params") or {}).items():
                if "one_of" in dom:
                    params[name] = _lst(dom["one_of"])[0]
                elif "subset" in dom:
                    s = dom["subset"]
                    must = _lst(s.get("must_include"))
                    rest = [i for i in _lst(s.get("of")) if i not in must]
                    params[name] = must + rest[:max(0, int(s.get("min") or 0) - len(must))]
            return {"type": e["type"], "params": params}
        raise RuntimeError(f"no progress action in phase {legal.get('phase')}")

    # ---- shared context ------------------------------------------------------------------------------------
    def _ctx(self, d):
        """Main hand, headroom vs this ante's boss, reserve, free slots: the state features of every utility."""
        mh = cli.main_hand(d)
        ch = (d.get("blind_select") or {}).get("choices") or {}
        boss = ch.get("Boss") or {}
        need = float(boss.get("chips") or 0)
        if not need or boss.get("state") == "Defeated":
            nt = cli.next_ante_targets(d)
            need = float(nt[3]) if nt else need
        # boss-aware estimate while this ante's boss is ahead (FINDINGS 6.1: Needle, Water, Plant, suit bosses)
        bname = boss.get("name") if boss.get("state") not in (None, "Defeated") else None
        hands = 1 if bname == "The Needle" else int(d.get("hands_per_round") or 3)
        drop = T.BOSS_DROP.get(bname)
        best = (self._best_without(d, drop) if drop else
                cli.deck_best_est(d, samples=24, hs_delta=-1 if bname == "The Manacle" else 0)) \
            or cli.typical_est(d, mh, best=True)
        eff = 1.0 if hands == 1 else self.p["cap_eff"]
        headroom = best * hands * eff / need if need > 0 else 10.0
        ante = int(d.get("ante") or 1)
        jokers = _lst(d.get("jokers"))
        scorers = sum(1 for j in jokers if cli.is_scorer(d, j, mh))
        fill = min(int(d.get("joker_slots") or 5), self.p["fill_base"] + self.p["fill_per_ante"] * (ante - 1))
        return {"mh": mh, "headroom": headroom, "scorers": scorers, "fill_gap": fill - len(jokers), "deficit": max(0.0, 1.0 - headroom), "ante": ante,
                "money": int(d.get("money") or 0), "free": int(d.get("joker_slots") or 5) - len(jokers),
                "reserve": 0.0 if ante <= 1 else self.p["reserve_base"] + self.p["reserve_per_ante"] * (ante - 2),
                "rounds_left": cli._rounds_left(d), "run_left": max(0.0, (9 - ante) / 8)}

    @staticmethod
    def _best_without(d, drop, samples=24, pct=0.75):
        """cli.deck_best_est with the cards a boss debuffs dealt but unusable (they take hand slots, score nothing):
        the pct quantile of the best hand est over `samples` fixed-seed deals of hand_size cards."""
        cards = [c for c in _lst((d.get("deck") or {}).get("cards")) if c.get("rank") is not None]
        hs = int(d.get("hand_size") or 8)
        if len(cards) < hs:
            return None
        rng = random.Random(7)
        base = dict(d, phase="SELECTING_HAND", blind={}, hands_remaining=1, discards_remaining=0,
                    _plan_fillers=True, _misprint_roll=11.5)
        vals = []
        for _ in range(samples):
            deal = [dict(c, index=i + 1, facing="front", debuff=False, highlighted=False)
                    for i, c in enumerate(c for c in rng.sample(cards, hs) if not drop(c))]
            vals.append(max((e for _h, _i, e in cli._candidates(dict(base, hand=deal))), default=0) if deal else 0)
        vals.sort()
        return vals[min(len(vals) - 1, int(pct * len(vals)))]

    @staticmethod
    def _interest(d, money):
        if d.get("no_interest") or money <= 0:
            return 0
        cap = int(d.get("interest_cap") or 25)
        return int(d.get("interest_amount") or 1) * min(money, cap) // 5

    def _spend_cost(self, d, ctx, cost):
        """$ cost of spending `cost` now: the price, lost interest over interest_horizon, money left below the reserve."""
        m = ctx["money"]
        lost = (self._interest(d, m) - self._interest(d, m - cost)) * self.p["interest_horizon"]
        risk = max(0.0, ctx["reserve"] - (m - cost)) * self.p["w_risk"] * min(1.0, ctx["headroom"])
        return cost + lost + risk

    # ---- jokers --------------------------------------------------------------------------------------------
    def _joker_core(self, d, c, ctx, gain):
        """G + S + Y + econ of joker c (no price): its value to the run while owned."""
        p = self.p
        name = c.get("name")
        cls, score = cli.classify_joker(name, 0, ctx["mh"])
        G = math.log1p(max(-0.9, gain)) * p["w_gain"] * (1 + p["w_need"] * ctx["deficit"])
        scaling = cls.startswith(("XMULT(growth", "PLUS(permanent growth", "XMULT(Stencil")) or name in cli.GROWTH_X
        S = ctx["run_left"] * (p["w_scale"] * scaling + p["w_xmult"] * cli._rg_x(cls))
        Y = p["w_syn"] * score / 100.0
        st = cli._stk(c)
        horizon = min(p["econ_horizon"], ctx["rounds_left"])
        # income pays for later blinds only: an under-scaled build discounts it (FINDINGS 3.2: economy picks at
        # ante 1 left runs without a scorer at the next blind)
        econ = p["w_econ"] * T.ECON_PER_ROUND.get(name, 0) * horizon * min(1.0, ctx["headroom"])
        v = G + S + Y
        if self.debug:
            self.notes.append(f"{name}[g{gain:.2f} G{G:.1f} S{S:.1f} Y{Y:.1f} e{econ:.1f}]")
        if st["perishable"]:
            v *= p["perish_factor"]
        v += econ
        if st["rental"]:
            v -= 3 * min(p["rent_horizon"], ctx["rounds_left"])
        if st["eternal"]:
            v -= p["eternal_penalty"]
        return v

    def _joker_buy_u(self, d, c, ctx, cost):
        gain = cli.marginal_gain(d, ctx["mh"], c)
        u = self._joker_core(d, c, ctx, gain) - self._spend_cost(d, ctx, cost) + max(1, cost // 2) \
            + self._row_bonus(d, c, ctx, gain)
        if ctx["free"] <= 1 and c.get("edition") != "negative":
            u -= self.p["last_slot_cost"]
        return u

    def _row_bonus(self, d, c, ctx, gain):
        """Bonuses of a new joker for the row: the first scorer, filling toward the target joker count."""
        p = self.p
        scores = gain > 0.05 or cli._is_scoring_cls(cli.classify_joker(c.get("name"), 0, ctx["mh"])[0])
        b = p["w_first"] if scores and ctx["scorers"] == 0 else 0.0
        if gain > 0.02 and ctx["fill_gap"] > 0 and ctx["headroom"] < p["h_safe"]:
            b += p["w_fill"]
        return b

    def _keep_value(self, d, j, ctx):
        """Value of keeping owned joker j (what selling it loses, before its sell price)."""
        if cli._dead_perishable(j) or j.get("debuff"):
            return -1.0
        share = min(0.95, cli.joker_share(d, j, ctx["mh"]))
        return self._joker_core(d, j, ctx, share / (1 - share))

    def _weakest(self, d, ctx):
        """(keep value - sell value, joker) of the cheapest owned joker to give up; None when none is sellable."""
        best = None
        for j in _lst(d.get("jokers")):
            if cli._stk(j)["eternal"]:
                continue
            v = self._keep_value(d, j, ctx) - int(j.get("sell_cost") or 0)
            if best is None or v < best[0]:
                best = (v, j)
        return best

    # ---- consumables ---------------------------------------------------------------------------------------
    def _consumable_value(self, d, c, ctx):
        """$ value of using consumable c now (planets, money tarots, generators); None: keep it for a hand decision."""
        key = c.get("key")
        p = self.p
        if key in T.PLANET_HAND:
            v = p["planet_main"] if self._is_main(d, ctx, T.PLANET_HAND[key]) else p["planet_other"]
            return v * (1 + p["w_need"] * ctx.get("deficit", 0.0))
        if key == "c_black_hole":
            return T.SPECTRAL_VALUE[key]
        if key == "c_hermit":
            return min(max(0, ctx["money"]), 20)
        if key == "c_temperance":
            return min(50, sum(int(j.get("sell_cost") or 0) for j in _lst(d.get("jokers"))))
        if key in ("c_high_priestess", "c_emperor"):
            return T.TAROT_VALUE[key]
        if key == "c_judgement":
            return T.TAROT_VALUE[key] if ctx["free"] > 0 else -1
        if key == "c_wheel_of_fortune":
            return T.TAROT_VALUE[key] if any(not j.get("edition") for j in _lst(d.get("jokers"))) else -1
        return None

    def _is_main(self, d, ctx, hand):
        mh = ctx["mh"]
        if mh in (None, "undecided"):
            return hand in ("Pair", "Two Pair")
        return hand == mh or (mh in ("Two Pair", "Full House") and hand == "Pair")

    def _use_now(self, d, legal, ctx):
        """USE_CONSUMABLE actions for held consumables worth using immediately."""
        for e in _lst(legal.get("actions")):
            if e.get("type") != "USE_CONSUMABLE" or "targets" in (e.get("params") or {}):
                continue
            for i in _one_of(e, "index"):
                c = next((x for x in _lst(d.get("consumables")) if x.get("index") == i), None)
                if c is None:
                    continue
                v = self._consumable_value(d, c, ctx)
                if v is not None and v > 0:
                    yield _act("USE_CONSUMABLE", index=i)

    # ---- SELECTING_HAND ------------------------------------------------------------------------------------
    def _hand(self, d, legal):
        ctx = {"mh": cli.main_hand(d), "money": int(d.get("money") or 0),
               "free": int(d.get("joker_slots") or 5) - len(_lst(d.get("jokers")))}
        yield from self._use_now(d, legal, ctx)
        sure = self._sure_clear(d)
        if sure:
            yield _act("PLAY_HAND", card_indices=sure)
        plan = best_round_plan(d, self.est, samples=int(self.p["hand_samples"]),
                               time_budget_s=DETERMINISTIC_BUDGET_S, seed=0)
        if not plan:
            return
        if max(r["p_survive"] for r in plan) <= 0:
            # no sampled line clears (or survives with Mr. Bones): the solver's tie-breaks (unused-hand $, fewer
            # discards) would play single junk cards; score as much as possible instead
            plan.sort(key=lambda r: -r["exp_score"])
        top = plan[0]
        if any(c.get("key") in TAROT_FX for c in _lst(d.get("consumables"))):
            opts = consumable_options(d, self.est, time_budget_s=DETERMINISTIC_BUDGET_S,
                                      samples=int(self.p["tarot_samples"]), seed=0)
            if opts and opts[0]["p_clear"] > top["p_clear"] + self.p["tarot_margin"]:
                o = opts[0]
                yield _act("USE_CONSUMABLE", index=o["consumable"], targets=o["targets"])
        yield _act("PLAY_HAND" if top["action"] == "PLAY" else "DISCARD", card_indices=sorted(top["cards"]))
        for r in plan[1:]:  # a plan the bridge rejects (forced cards, limits) falls through to the next one
            yield _act("PLAY_HAND" if r["action"] == "PLAY" else "DISCARD", card_indices=sorted(r["cards"]))

    def _sure_clear(self, d):
        """Hand indices of the highest-scoring play when it clears the blind now with deterministic scoring; None when
        the round solver's secondary values could matter (growth / Obelisk / final-hand jokers, forced cards, random
        effects, face-down cards, Psychic). Skips the Monte-Carlo search on rounds that are already won."""
        rs = RoundSolver(d, self.est, seed=0)
        if rs.random_fx or rs.fd_pos or rs.forced or rs.psychic or rs.growth_j or rs.final_dep or rs.ctx0[3] is not None:
            return None
        s, play, _t = rs.best_play([c for c in rs.slots if c is not None], rs.h0, rs.d0, rs.ctx0, raw=True)
        return sorted(c.d["index"] for c in play) if play and s >= rs.need0 > 0 else None

    # ---- BLIND_SELECT / ROUND_EVAL -------------------------------------------------------------------------
    def _tag_value(self, d, key):
        money = int(d.get("money") or 0)
        if key == "tag_economy":
            return min(max(0, money), 40)
        if key == "tag_investment":
            return 25 * 0.7  # paid after the boss
        if key == "tag_skip":
            return 5 * (int((d.get("run") or {}).get("skips") or 0) + 1)
        return T.TAG_VALUE.get(key, 0) * self.p["w_tag"]

    def _blind(self, d, legal):
        ctx = self._ctx(d)
        yield from self._use_now(d, legal, ctx)
        bs = d.get("blind_select") or {}
        on = bs.get("on_deck")
        ch = (bs.get("choices") or {}).get(on) or {}
        tag = ch.get("tag_key")
        if on in ("Small", "Big") and ctx["headroom"] >= self.p["skip_headroom"] \
                and ctx["ante"] <= self.p["skip_max_ante"] and tag in T.TAG_NOW:
            cost = self.p["skip_cost_small"] if on == "Small" else self.p["skip_cost_big"]
            if self._tag_value(d, tag) > cost:
                yield _act("SKIP_BLIND")
        yield _act("SELECT_BLIND")

    def _round_eval(self, d, legal):
        yield _act("CASH_OUT")

    # ---- SHOP ----------------------------------------------------------------------------------------------
    def _shop(self, d, legal):
        sid = (d.get("ante"), d.get("round"))
        if sid != self._shop_id:
            self._shop_id, self._rerolls = sid, 0
        ctx = self._ctx(d)
        yield from self._use_now(d, legal, ctx)
        for j in _lst(d.get("jokers")):
            if cli._dead_perishable(j) and not cli._stk(j)["eternal"]:
                yield _act("SELL_JOKER", index=j["index"])
        sh = d.get("shop") or {}
        opts = []  # (utility, actions in order)
        weak = self._weakest(d, ctx) if ctx["free"] <= 0 else None
        for c in _lst(sh.get("jokers")):
            cost = int(c.get("cost") or 0)
            if cost > ctx["money"]:
                continue
            s = c.get("set")
            if s == "Joker":
                u = self._joker_buy_u(d, c, ctx, cost)
                if ctx["free"] > 0 or c.get("edition") == "negative":
                    opts.append((u, [_act("SHOP_BUY", slot=c["index"])]))
                elif weak is not None and u - weak[0] > self.p["sell_margin"]:
                    opts.append((u - weak[0], [_act("SELL_JOKER", index=weak[1]["index"])]))
            elif s in ("Planet", "Tarot", "Spectral"):
                v = self._consumable_value(d, c, ctx)
                if v is not None:
                    opts.append((v - self._spend_cost(d, ctx, cost), [_act("SHOP_BUY_AND_USE", slot=c["index"])]))
        for v in _lst(sh.get("vouchers")):
            cost = int(v.get("cost") or 0)
            if cost <= ctx["money"]:
                val = T.VOUCHER_VALUE.get(v.get("key"), 0) * self.p["w_voucher"]
                opts.append((val - self._spend_cost(d, ctx, cost), [_act("SHOP_BUY_VOUCHER", slot=v["index"])]))
        for b in _lst(sh.get("boosters")):
            cost = int(b.get("cost") or 0)
            if cost <= ctx["money"]:
                opts.append((self._pack_value(b, ctx) - self._spend_cost(d, ctx, cost),
                             [_act("SHOP_BUY_BOOSTER", slot=b["index"])]))
        opts.sort(key=lambda o: -o[0])
        if self.debug:
            self.notes += [f"hr={ctx['headroom']:.2f} mh={ctx['mh']}"] + [f"{u:.1f}:{a[0]['type']}{a[0]['params']}" for u, a in opts]
        for u, acts in opts:
            if u <= self.p["buy_threshold"]:
                break
            yield from acts
        rc = int(sh.get("reroll_cost") or 0)
        floor = self.p["reroll_floor_base"] + self.p["reroll_floor_per_ante"] * (ctx["ante"] - 1)
        if self._rerolls < self.p["max_rerolls"] and ctx["free"] > 0 and ctx["money"] - rc >= floor:
            self._rerolls += 1
            yield _act("SHOP_REROLL")
            self._rerolls -= 1  # not taken (illegal): undo
        yield _act("SHOP_END")

    def _pack_value(self, b, ctx):
        kind = str(b.get("kind") or "").lower()
        v = self.p.get(f"pack_{kind}", 0.0)
        if kind == "buffoon" and ctx["free"] <= 0:
            v *= 0.2
        if kind in ("buffoon", "celestial"):  # score sources: worth more the further the build is behind
            v *= 1 + self.p["w_need"] * ctx["deficit"]
        key = str(b.get("key") or "")
        if "jumbo" in key:
            v *= self.p["pack_size_mult"]
        elif "mega" in key:
            v *= self.p["pack_size_mult"] ** 2
        return v

    # ---- PACK_OPENING --------------------------------------------------------------------------------------
    def _pack(self, d, legal):
        ctx = self._ctx(d)
        cards = {c.get("index"): c for c in _lst((d.get("pack") or {}).get("cards"))}
        scored = []
        for e in _lst(legal.get("actions")):
            if e.get("type") != "SELECT_PACK_CARD":
                continue
            for i in _one_of(e, "index"):
                c = cards.get(i)
                if c is None:
                    continue
                v, targets = self._pick_value(d, c, e, ctx)
                if v is None:
                    continue
                a = _act("SELECT_PACK_CARD", index=i, **({"targets": targets} if targets else {}))
                scored.append((v, a))
        # a joker that needs a slot: give up the weakest owned one when the pick is worth more
        if ctx["free"] <= 0:
            weak = self._weakest(d, ctx)
            for c in cards.values():
                if c.get("set") == "Joker" and c.get("edition") != "negative" and weak is not None:
                    g = cli.marginal_gain(d, ctx["mh"], c)
                    u = self._joker_core(d, c, ctx, g) + self._row_bonus(d, c, ctx, g)
                    if u - weak[0] > self.p["sell_margin"]:
                        scored.append((u - weak[0], _act("SELL_JOKER", index=weak[1]["index"])))
        scored.sort(key=lambda s: -s[0])
        if self.debug:
            self.notes += [f"{v:.1f}:{a['type']}{a['params']}" for v, a in scored]
        for v, a in scored:
            if v < self.p["pick_min"]:
                break
            yield a
        yield _act("SKIP_PACK")

    def _pick_value(self, d, c, entry, ctx):
        """($ value, targets) of taking pack card c (free); targets for tarots/spectrals chosen by rule."""
        s = c.get("set")
        key = c.get("key")
        if s == "Joker":
            g = cli.marginal_gain(d, ctx["mh"], c)
            return self._joker_core(d, c, ctx, g) + self._row_bonus(d, c, ctx, g), None
        if s == "Planet" or key == "c_black_hole":
            return self._consumable_value(d, c, ctx) + self.p["pick_min"], None  # a free planet is never worse than skip
        dom = (entry.get("params") or {}).get("targets")
        targets = self._targets(d, key, dom) if dom else None
        if dom and targets is None:
            return None, None
        if s == "Tarot":
            v = self._consumable_value(d, c, ctx)
            return (T.TAROT_VALUE.get(key, 0) if v is None else v), targets
        if s == "Spectral":
            v = T.SPECTRAL_VALUE.get(key, 0)
            if key == "c_wraith":
                v -= 0.5 * max(0, ctx["money"])
            if key in ("c_soul", "c_wraith") and ctx["free"] <= 0:
                v = -1
            return v, targets
        # playing card (Standard pack)
        v = (T.ENH_VALUE.get(c.get("enhancement"), 0) + T.SEAL_VALUE.get(c.get("seal"), 0)
             + T.EDITION_VALUE.get(c.get("edition"), 0))
        return v, None

    @staticmethod
    def _targets(d, key, dom):
        """Hand targets for a tarot/spectral used from a pack: enhancements on the highest ranks, destruction and
        suit conversion on the lowest off-suit cards, Death copies the highest card onto a lower one left of it."""
        sub = dom.get("subset") or {}
        of = set(_lst(sub.get("of")))
        lo, hi = int(sub.get("min") or 1), int(sub.get("max") or 1)
        hand = [c for c in _lst(d.get("hand")) if c.get("index") in of and c.get("facing") != "back"]
        if len(hand) < lo:
            return None
        rv = lambda c: T.RANKV.get(str(c.get("rank")), 0)
        plain = lambda c: not c.get("enhancement") and not c.get("seal") and not c.get("edition")
        if key == "c_death":
            model = max(hand, key=rv)
            low = sorted((c for c in hand if c["index"] < model["index"] and rv(c) < rv(model)), key=rv)
            return [low[0]["index"], model["index"]] if low else None
        if key in T.SUIT_TAROT:
            suit = T.SUIT_TAROT[key]
            off = sorted((c for c in hand if c.get("suit") != suit), key=rv)
            return sorted(c["index"] for c in off[:hi]) or None
        if key in ("c_hanged_man", "c_immolate"):
            return sorted(c["index"] for c in sorted(hand, key=rv)[:hi])
        if key == "c_strength":
            return sorted(c["index"] for c in sorted(hand, key=lambda c: -rv(c))[:hi] if rv(c) < 14) or None
        # enhancements / seals / editions / copies: the highest plain cards
        pool = sorted((c for c in hand if plain(c)), key=lambda c: -rv(c)) or sorted(hand, key=lambda c: -rv(c))
        n = max(lo, min(hi, T.ENHANCE_TAROT.get(key, 1)))
        return sorted(c["index"] for c in pool[:n]) if len(pool) >= n else None
