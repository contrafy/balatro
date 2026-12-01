"""Researcher extractor: replay-valid Black Deck / Gold Stake trajectories -> compact per-run records.

Reads ONLY public fields of each step: `obs`, `action`, `legal`, `refs`, and the `end` outcome/final_obs.
`hidden` and `meta` (rationale, model, free-text) are dropped before anything else looks at the line.
Single process, one file in memory at a time (line-streamed). Read-only on the shared data dir.

    python docs/heuristic/research/extract.py [--data C:/Users/contrafy/git/balatro/data] [--out data/heuristic_research/runs.jsonl]
    python docs/heuristic/research/extract.py --live     # also unfinished files of the newest date dir -> live.jsonl
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

XM_REL = {"j_cavendish", "j_card_sharp", "j_photograph", "j_triboulet", "j_baron", "j_ramen", "j_duo", "j_trio",
          "j_family", "j_order", "j_tribe"}
XM_GROW = {"j_hologram", "j_constellation", "j_campfire", "j_lucky_cat", "j_vampire", "j_madness", "j_glass",
           "j_steel_joker", "j_obelisk", "j_yorick", "j_caino", "j_throwback", "j_hit_the_road"}
XM_COND = {"j_acrobat", "j_idol", "j_bloodstone", "j_ancient", "j_flower_pot", "j_seeing_double",
           "j_drivers_license", "j_loyalty_card", "j_baseball", "j_stencil", "j_blackboard"}
MULT = {"j_joker", "j_greedy_joker", "j_lusty_joker", "j_wrathful_joker", "j_gluttenous_joker", "j_jolly", "j_zany",
        "j_mad", "j_crazy", "j_droll", "j_half", "j_mystic_summit", "j_misprint", "j_gros_michel", "j_abstract",
        "j_even_steven", "j_smiley", "j_walkie_talkie", "j_shoot_the_moon", "j_popcorn", "j_fibonacci", "j_scholar",
        "j_supernova", "j_ride_the_bus", "j_green_joker", "j_red_card", "j_trousers", "j_flash", "j_ceremonial",
        "j_raised_fist", "j_swashbuckler", "j_erosion", "j_fortune_teller", "j_bootstraps", "j_onyx_agate"}
CHIPS = {"j_sly", "j_wily", "j_clever", "j_devious", "j_crafty", "j_banner", "j_scary_face", "j_odd_todd", "j_blue_joker",
         "j_ice_cream", "j_stuntman", "j_runner", "j_square", "j_castle", "j_hiker", "j_wee", "j_bull", "j_stone",
         "j_arrowhead"}
RETRIG = {"j_hack", "j_sock_and_buskin", "j_hanging_chad", "j_dusk", "j_mime", "j_selzer", "j_blueprint", "j_brainstorm"}
ECON = {"j_golden", "j_egg", "j_delayed_grat", "j_business", "j_faceless", "j_todo_list", "j_cloud_9", "j_rocket",
        "j_to_the_moon", "j_gift", "j_reserved_parking", "j_mail", "j_rough_gem", "j_ticket", "j_matador", "j_satellite",
        "j_trading", "j_credit_card", "j_chaos"}


def jclass(key):
    if key in XM_REL: return "xr"
    if key in XM_GROW: return "xg"
    if key in XM_COND: return "xc"
    if key in MULT: return "m"
    if key in CHIPS: return "c"
    if key in RETRIG: return "rt"
    if key in ECON: return "e"
    return "u"


def stick(it):
    return ("E" if it.get("eternal") else "") + ("P" if it.get("perishable") else "") + ("R" if it.get("rental") else "")


def jk(j):
    if j.get("facing") == "back":
        return {"k": None}
    d = {"k": j.get("key"), "c": jclass(j.get("key"))}
    s = stick(j)
    if s: d["s"] = s
    if j.get("edition"): d["ed"] = j["edition"]
    if j.get("debuff"): d["db"] = 1
    ab = j.get("ability") or {}
    xm = ab.get("x_mult")
    if isinstance(xm, (int, float)) and xm != 1: d["x"] = round(xm, 2)
    if j.get("sell_cost") is not None: d["sell"] = j["sell_cost"]
    return d


def main_hand(obs):
    best = None
    for name, hl in (obs.get("hand_levels") or {}).items():
        p = hl.get("played") or 0
        if p > 0:
            cand = (p, hl.get("level") or 1, name)
            if best is None or cand > best: best = cand
    return (best[2], int(best[1])) if best else (None, 0)


def lvl_total(obs):
    return sum(max(0, (hl.get("level") or 1) - 1) for hl in (obs.get("hand_levels") or {}).values())


def interest_of(obs):
    m = obs.get("money") or 0
    if obs.get("no_interest") or m < 5: return 0
    return min(m // 5, (obs.get("interest_cap") or 25) // 5) * (obs.get("interest_amount") or 1)


def snap(obs):
    mh, ml = main_hand(obs)
    return {"ante": obs.get("ante"), "money": obs.get("money"), "slots": obs.get("joker_slots"),
            "jokers": [jk(j) for j in obs.get("jokers") or []], "main": mh, "mlvl": ml, "lvls": lvl_total(obs),
            "cons": [c.get("key") for c in obs.get("consumables") or []],
            "deck": (obs.get("deck") or {}).get("total"), "hands": obs.get("hands_per_round"),
            "disc": obs.get("discards_per_round"), "hsize": obs.get("hand_size"),
            "vouchers": obs.get("used_vouchers") or []}


def legal_slots(legal, typ):
    out = set()
    for a in (legal or {}).get("actions") or []:
        if a.get("type") == typ:
            dom = (a.get("params") or {}).get("slot") or (a.get("params") or {}).get("index") or {}
            out.update(dom.get("one_of") or [])
    return out


class RunX:
    def __init__(self):
        self.rounds = []; self.skips = []; self.shops = []; self.tag_packs = []; self.sells_out = []
        self.uses = []; self.cur_round = None; self.cur_shop = None; self.cur_pack = None; self.n = 0
        self.max_ante = 0; self.last_obs = None

    def shop_obs(self, step):
        o = step["obs"]; sh = o.get("shop") or {}
        if self.cur_shop is None:
            self.cur_shop = {"ante": o.get("ante"), "round": o.get("round"), "m0": o.get("money"),
                             "nj0": len(o.get("jokers") or []), "slots": o.get("joker_slots"), "offers": {},
                             "boosters": {}, "vouchers": {}, "buys": [], "rerolls": 0, "reroll_spend": 0, "packs": [],
                             "sells": [], "vbuy": [], "entry": snap(o)}
        cs = self.cur_shop
        lb = legal_slots(step.get("legal"), "SHOP_BUY") | legal_slots(step.get("legal"), "SHOP_BUY_AND_USE")
        for it in sh.get("jokers") or []:
            i = it.get("id")
            if i is None or str(i) in cs["offers"]: continue
            d = {"k": it.get("key"), "set": it.get("set"), "cost": it.get("cost"), "m": o.get("money"),
                 "legal": it.get("index") in lb, "nj": len(o.get("jokers") or []), "rr": cs["rerolls"]}
            if it.get("set") == "Joker":
                d["c"] = jclass(it.get("key")); d["rar"] = it.get("rarity")
                s = stick(it)
                if s: d["s"] = s
            if it.get("edition"): d["ed"] = it["edition"]
            cs["offers"][str(i)] = d
        for it in sh.get("boosters") or []:
            i = it.get("id")
            if i is not None and str(i) not in cs["boosters"]:
                cs["boosters"][str(i)] = {"k": it.get("key"), "kind": it.get("kind"), "cost": it.get("cost"),
                                          "size": it.get("size"), "m": o.get("money")}
        for it in sh.get("vouchers") or []:
            i = it.get("id")
            if i is not None and str(i) not in cs["vouchers"]:
                cs["vouchers"][str(i)] = {"k": it.get("key"), "cost": it.get("cost"), "m": o.get("money")}

    def handle(self, step, nobs, outcome_if_end):
        o = step["obs"]; a = step["action"]; t = a["type"]; p = a.get("params") or {}; ph = o.get("phase")
        self.n += 1; self.max_ante = max(self.max_ante, o.get("ante") or 0); self.last_obs = o
        if ph == "SHOP":
            self.shop_obs(step)
        cs = self.cur_shop
        if t == "SELECT_BLIND":
            kind = (o.get("blind_select") or {}).get("on_deck")
            ch = ((o.get("blind_select") or {}).get("choices") or {}).get(kind) or {}
            r = snap(o); r.update({"kind": kind, "key": ch.get("key"), "need": ch.get("chips"), "plays": [], "ndisc": 0,
                                   "won": None, "total": 0, "uses": []})
            self.cur_round = r; self.rounds.append(r)
        elif t == "SKIP_BLIND":
            kind = (o.get("blind_select") or {}).get("on_deck")
            ch = ((o.get("blind_select") or {}).get("choices") or {}).get(kind) or {}
            self.skips.append({"ante": o.get("ante"), "kind": kind, "tag": ch.get("tag_key"), "money": o.get("money"),
                               "nj": len(o.get("jokers") or [])})
        elif t == "PLAY_HAND" and self.cur_round is not None and nobs is not None:
            r = self.cur_round
            bl = o.get("blind") or {}
            if bl.get("chips_needed"): r["need"] = bl["chips_needed"]; r["key"] = bl.get("key") or r["key"]
            before = o.get("chips") or 0; after = nobs.get("chips") or 0
            ht = None
            hl0 = o.get("hand_levels") or {}; hl1 = nobs.get("hand_levels") or {}
            for name, v in hl1.items():
                if (v.get("played") or 0) > ((hl0.get(name) or {}).get("played") or 0): ht = name; break
            r["plays"].append([after - before, len(p.get("card_indices") or []), ht])
            r["total"] = after
            if nobs.get("phase") != "SELECTING_HAND":
                r["won"] = (nobs.get("phase") != "GAME_OVER") and after >= (r["need"] or 0) or bool(nobs.get("won")) \
                    or nobs.get("phase") in ("ROUND_EVAL", "SHOP", "BLIND_SELECT")
                if nobs.get("phase") == "GAME_OVER": r["won"] = False
                r["hands_left"] = nobs.get("hands_remaining")
        elif t == "DISCARD" and self.cur_round is not None:
            self.cur_round["ndisc"] += 1
        elif t == "CASH_OUT" and self.rounds and nobs is not None:
            r = self.rounds[-1]
            r["cash"] = (nobs.get("money") or 0) - (o.get("money") or 0); r["m_eval"] = o.get("money")
            r["interest"] = interest_of(o)
            r["rent"] = 3 * sum(1 for j in o.get("jokers") or [] if j.get("rental"))
            self.cur_round = None
        elif t in ("SHOP_BUY", "SHOP_BUY_AND_USE") and cs is not None:
            items = (o.get("shop") or {}).get("jokers") or []
            it = items[p.get("slot", 1) - 1] if 0 < p.get("slot", 1) <= len(items) else {}
            d = cs["offers"].get(str(it.get("id")))
            if d is not None: d["bought"] = 1
            cs["buys"].append({"k": it.get("key"), "set": it.get("set"), "cost": (o.get("money") or 0) - ((nobs or o).get("money") or 0),
                               "s": stick(it), "c": jclass(it.get("key")) if it.get("set") == "Joker" else None})
        elif t == "SHOP_BUY_VOUCHER" and cs is not None:
            items = (o.get("shop") or {}).get("vouchers") or []
            it = items[p.get("slot", 1) - 1] if 0 < p.get("slot", 1) <= len(items) else {}
            cs["vbuy"].append({"k": it.get("key"), "cost": it.get("cost")})
        elif t == "SHOP_BUY_BOOSTER" and cs is not None:
            items = (o.get("shop") or {}).get("boosters") or []
            it = items[p.get("slot", 1) - 1] if 0 < p.get("slot", 1) <= len(items) else {}
            self.cur_pack = {"k": it.get("key"), "kind": it.get("kind"), "cost": (o.get("money") or 0) - ((nobs or o).get("money") or 0),
                             "m": o.get("money"), "cards": None, "picks": [], "skip": 0}
            cs["packs"].append(self.cur_pack)
        elif t == "SHOP_REROLL" and cs is not None:
            cs["rerolls"] += 1; cs["reroll_spend"] += (o.get("money") or 0) - ((nobs or o).get("money") or 0)
        elif t == "SELL_JOKER":
            js = o.get("jokers") or []
            j = js[p.get("index", 1) - 1] if 0 < p.get("index", 1) <= len(js) else {}
            d = jk(j); d["ante"] = o.get("ante"); d["ph"] = ph
            (cs["sells"] if cs is not None else self.sells_out).append(d)
        elif t == "USE_CONSUMABLE":
            cc = o.get("consumables") or []
            c = cc[p.get("index", 1) - 1] if 0 < p.get("index", 1) <= len(cc) else {}
            self.uses.append([o.get("ante"), ph, c.get("key")])
        if ph == "PACK_OPENING":
            pk = o.get("pack") or {}
            if self.cur_pack is None:
                self.cur_pack = {"k": None, "kind": pk.get("kind"), "cost": 0, "cards": None, "picks": [], "skip": 0,
                                 "ante": o.get("ante"), "tag": 1}
                self.tag_packs.append(self.cur_pack)
            cp = self.cur_pack
            if cp["cards"] is None:
                cp["cards"] = [{"k": c.get("key"), "set": c.get("set"), "s": stick(c), "ed": c.get("edition"),
                                "c": jclass(c.get("key")) if c.get("set") == "Joker" else None} for c in pk.get("cards") or []]
                cp["nj"] = len(o.get("jokers") or []); cp["mainhand"] = main_hand(o)[0]
            if t == "SELECT_PACK_CARD":
                cards = pk.get("cards") or []
                c = cards[p.get("index", 1) - 1] if 0 < p.get("index", 1) <= len(cards) else {}
                cp["picks"].append({"k": c.get("key"), "set": c.get("set"), "s": stick(c),
                                    "c": jclass(c.get("key")) if c.get("set") == "Joker" else None})
            elif t == "SKIP_PACK":
                cp["skip"] = 1
            if nobs is None or nobs.get("phase") != "PACK_OPENING":
                self.cur_pack = None
        if t == "SHOP_END" and cs is not None:
            cs["m1"] = o.get("money"); cs["exit"] = snap(o)
            self.shops.append(cs); self.cur_shop = None

    def close(self):
        if self.cur_shop is not None:
            self.cur_shop["open"] = 1; self.shops.append(self.cur_shop); self.cur_shop = None


def extract(path: Path) -> dict | None:
    opener = gzip.open if path.name.endswith(".gz") else open
    rx = RunX(); header = None; end = None; prev = None
    try:
        with opener(path, "rt", encoding="utf-8") as f:
            for line in f:
                if not line.endswith("\n"):
                    break  # truncated tail of a file still being written
                try:
                    d = json.loads(line)
                except ValueError:
                    break
                t = d.get("t")
                if t == "header":
                    header = {k: d.get(k) for k in ("seed", "deck_key", "stake", "port", "started_at_ms", "host", "bridge_hash")}
                elif t == "step":
                    d.pop("hidden", None); d.pop("meta", None)  # never looked at
                    if prev is not None:
                        rx.handle(prev, d["obs"], None)
                    prev = d
                elif t == "end":
                    end = {k: d.get(k) for k in ("outcome", "ante", "round", "steps")}
                    fo = d.get("final_obs") or {}
                    if prev is not None:
                        rx.handle(prev, fo, end["outcome"]); prev = None
                    end["final"] = snap(fo); end["final_blind"] = fo.get("blind"); end["final_chips"] = fo.get("chips")
    except (OSError, EOFError) as e:
        print("read error", path, e, file=sys.stderr)
    if header is None:
        return None
    if prev is not None:  # live file: last step has no successor yet
        rx.handle(prev, None, None)
        end_live = {"live": snap(prev["obs"]), "live_phase": prev["obs"].get("phase"), "live_blind": prev["obs"].get("blind"),
                    "live_chips": prev["obs"].get("chips"), "live_ts": prev.get("ts_ms")}
    else:
        end_live = {}
    rx.close()
    out = {"header": header, "end": end, "steps": rx.n, "max_ante": rx.max_ante, "rounds": rx.rounds, "skips": rx.skips,
           "shops": rx.shops, "tag_packs": rx.tag_packs, "sells_out": rx.sells_out, "uses": rx.uses}
    out.update(end_live)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="C:/Users/contrafy/git/balatro/data")
    ap.add_argument("--out", default="data/heuristic_research/runs.jsonl")
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args()
    data = Path(args.data); out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    if args.live:
        dirs = sorted(p for p in (data / "trajectories").iterdir() if p.is_dir())
        # tonight's player games, finished or not; replays (manifest `replay_of`, replay port 7820) are dropped
        replays = set()
        for l in open(data / "manifest.jsonl", encoding="utf-8"):
            m = json.loads(l)
            if m.get("replay_of") or m.get("agent") == "replay": replays.add(m["run_key"])
        files = [p for p in sorted(dirs[-1].glob("*.jsonl*")) if dirs
                 and p.name.split(".jsonl")[0] not in replays and "_7820_" not in p.name] if dirs else []
        lout = out.with_name("live.jsonl")
        with open(lout, "w", encoding="utf-8") as w:
            for p in files:
                r = extract(p)
                if r and r["header"].get("deck_key") == "b_black" and r["header"].get("stake") == 8:
                    r["path"] = p.name
                    w.write(json.dumps(r, separators=(",", ":")) + "\n")
        print("live files", len(files), "->", lout)
        return
    done = set()
    if out.exists():
        for line in open(out, encoding="utf-8"):
            try: done.add(json.loads(line)["run_key"])
            except Exception: pass
    rows = [json.loads(l) for l in open(data / "manifest.jsonl", encoding="utf-8")]
    sel = [r for r in rows if r.get("deck") == "b_black" and r.get("stake") == 8 and r.get("schema_ok") and r.get("replay_ok") is True
           and not r.get("replay_of") and not r.get("quarantined_reason") and not str(r.get("seed") or "").startswith("FUZZ")
           and not str(r.get("agent") or "").startswith(("test-", "replay", "fuzz")) and r.get("outcome") in ("win", "loss", "abandoned")]
    print("selected", len(sel), "already", len(done), file=sys.stderr)
    with open(out, "a", encoding="utf-8") as w:
        for i, r in enumerate(sel):
            if r["run_key"] in done: continue
            p = data / r["path"]
            if not p.exists():
                print("missing", p, file=sys.stderr); continue
            x = extract(p)
            if x is None: continue
            x["run_key"] = r["run_key"]; x["agent"] = r.get("agent"); x["date"] = r["path"].split("/")[1]
            x["m_outcome"] = r.get("outcome"); x["m_ante"] = r.get("ante")
            w.write(json.dumps(x, separators=(",", ":")) + "\n")
            if i % 50 == 0: print(i, r["run_key"], file=sys.stderr); w.flush()


if __name__ == "__main__":
    main()
