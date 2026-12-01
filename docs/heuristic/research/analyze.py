"""Tables for docs/heuristic/FINDINGS.md from data/heuristic_research/runs.jsonl (see extract.py).

    python docs/heuristic/research/analyze.py [section ...]     # sections: death econ scale slots boss skip supply tactic
"""

from __future__ import annotations

import json
import statistics as st
import sys
from collections import Counter, defaultdict

RUNS = "data/heuristic_research/runs.jsonl"
XM = ("xr", "xg", "xc")
SCORER = ("xr", "xg", "xc", "m", "c", "rt")


def load():
    R = [json.loads(l) for l in open(RUNS, encoding="utf-8")]
    return [r for r in R if r["m_outcome"] in ("win", "loss")]


def final_ante(r):
    return 9 if r["m_outcome"] == "win" else r["end"]["ante"]


def med(xs):
    xs = [x for x in xs if x is not None]
    return st.median(xs) if xs else float("nan")


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else float("nan")


def pct(a, b):
    return f"{a}/{b} ({100 * a / b:.0f}%)" if b else f"{a}/0"


def wilson(a, n, z=1.96):
    if n == 0: return (0, 0)
    p = a / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (c - h, c + h)


def pw(a, n):
    lo, hi = wilson(a, n)
    return f"{a}/{n} = {100 * a / n:.0f}% [{100 * lo:.0f}-{100 * hi:.0f}]" if n else "0/0"


def entry(r, ante):
    """State at the first blind decision (select) of `ante`: the build leaving the previous ante's last shop."""
    for x in r["rounds"]:
        if x["ante"] == ante: return x
    return None


def nx(js, classes):
    return sum(1 for j in js if j.get("c") in classes and not j.get("db"))


def poly(js):
    return sum(1 for j in js if j.get("ed") == "polychrome")


def sec_death(R):
    print("## death\nN runs", len(R), "wins", sum(r["m_outcome"] == "win" for r in R))
    loss = [r for r in R if r["m_outcome"] == "loss"]
    by = defaultdict(list)
    for r in loss:
        lr = r["rounds"][-1]; by[r["end"]["ante"]].append(lr)
    played = Counter(); lost = Counter()
    for r in R:
        for x in r["rounds"]:
            if x["won"] is None: continue
            played[(x["ante"], x["kind"])] += 1; lost[(x["ante"], x["kind"])] += (x["won"] is False)
    print("ante | deaths | S/B/Boss | median total/need | blowout<0.5 | near>=0.85 | hazard S | hazard Big | hazard Boss")
    for a in sorted(by):
        xs = by[a]; k = Counter(x["kind"] for x in xs)
        ratios = [x["total"] / x["need"] for x in xs if x["need"]]
        hz = " | ".join(pw(lost[(a, kk)], played[(a, kk)]) for kk in ("Small", "Big", "Boss"))
        print(a, "|", len(xs), "|", f"{k['Small']}/{k['Big']}/{k['Boss']}", "|", f"{med(ratios):.2f}", "|",
              sum(x < 0.5 for x in ratios), "|", sum(x >= 0.85 for x in ratios), "|", hz)
    ratios = [x["total"] / x["need"] for xs in by.values() for x in xs if x["need"]]
    print("all losses: blowout", pct(sum(x < 0.5 for x in ratios), len(ratios)), "near", pct(sum(x >= 0.85 for x in ratios), len(ratios)),
          "0.5-0.85", pct(sum(0.5 <= x < 0.85 for x in ratios), len(ratios)))
    reach = Counter()
    for r in R:
        for a in range(1, final_ante(r) + 1): reach[a] += 1
    print("reach ante:", {a: reach[a] for a in sorted(reach)})
    print("by date cohort: date n mean_final_ante reach5")
    for d in sorted({r["date"] for r in R}):
        g = [r for r in R if r["date"] == d]
        print(" ", d, len(g), f"{mean([min(final_ante(r), 9) for r in g]):.2f}", pct(sum(final_ante(r) >= 5 for r in g), len(g)))


def spend_by_ante(r):
    out = defaultdict(lambda: Counter())
    for s in r["shops"]:
        a = s["ante"]
        for b in s["buys"]:
            cat = "joker" if b["set"] == "Joker" else ("planet" if b["set"] == "Planet" else ("tarot" if b["set"] == "Tarot" else "othercard"))
            out[a][cat] += b["cost"] or 0
        for p in s["packs"]: out[a]["pack_" + str(p["kind"])] += p["cost"] or 0; out[a]["pack"] += p["cost"] or 0
        out[a]["reroll"] += s["reroll_spend"]; out[a]["nreroll"] += s["rerolls"]
        for v in s["vbuy"]: out[a]["voucher"] += v["cost"] or 0
    for x in r["rounds"]:
        a = x["ante"]
        out[a]["cash"] += x.get("cash") or 0; out[a]["interest"] += x.get("interest") or 0; out[a]["rent"] += x.get("rent") or 0
        out[a]["cashouts"] += 1 if "cash" in x else 0; out[a]["int_pos"] += 1 if (x.get("interest") or 0) > 0 else 0
    return out


def sec_econ(R):
    print("\n## econ")
    agg = defaultdict(lambda: Counter()); n = Counter()
    for r in R:
        sp = spend_by_ante(r)
        for a in range(1, final_ante(r) + 1 if final_ante(r) < 9 else 9):
            n[a] += 1
            for k, v in sp.get(a, {}).items(): agg[a][k] += v
    keys = ["cash", "interest", "rent", "joker", "pack", "pack_Buffoon", "pack_Celestial", "pack_Arcana", "pack_Standard", "pack_Spectral",
            "planet", "tarot", "othercard", "reroll", "nreroll", "voucher"]
    print("mean per run reaching the ante; cash = cash-out total (blind+hands+interest+jokers), rent separately deducted before cash-out")
    print("ante | n | " + " | ".join(keys) + " | cashouts with interest")
    for a in sorted(n):
        print(a, "|", n[a], "|", " | ".join(f"{agg[a][k] / n[a]:.1f}" for k in keys), "|", pct(agg[a]["int_pos"], agg[a]["cashouts"]))
    tot = Counter()
    for a in agg:
        for k, v in agg[a].items(): tot[k] += v
    spend = tot["joker"] + tot["pack"] + tot["planet"] + tot["tarot"] + tot["othercard"] + tot["reroll"] + tot["voucher"] + tot["rent"]
    print("total spend $", spend, {k: f"{100 * tot[k] / spend:.0f}%" for k in ("joker", "pack", "planet", "tarot", "othercard", "reroll", "voucher", "rent")})
    print("\nmoney at ante entry (first selected blind of the ante): ante | n | p25/median/p75 | >=5 | >=10 | >=25")
    for a in range(1, 9):
        ms = [e["money"] for r in R if (e := entry(r, a))]
        if not ms: continue
        q = st.quantiles(ms, n=4) if len(ms) > 3 else [0, 0, 0]
        print(a, "|", len(ms), "|", f"{q[0]:.0f}/{q[1]:.0f}/{q[2]:.0f}", "|", pct(sum(m >= 5 for m in ms), len(ms)), "|",
              pct(sum(m >= 10 for m in ms), len(ms)), "|", pct(sum(m >= 25 for m in ms), len(ms)))
    print("\nP(die in ante a) by money at ante entry; and by (money, scorers)")
    for a in (2, 3, 4, 5):
        rows = defaultdict(lambda: [0, 0])
        for r in R:
            e = entry(r, a)
            if not e: continue
            b = "<5" if e["money"] < 5 else ("5-9" if e["money"] < 10 else ("10-19" if e["money"] < 20 else "20+"))
            rows[b][1] += 1; rows[b][0] += (final_ante(r) == a)
        print(" ante", a, {b: pw(*rows[b]) for b in ("<5", "5-9", "10-19", "20+") if rows[b][1]})
    print("\ncumulative interest earned through ante 3 vs reach ante 5 (runs that reached ante 4, to cut survivorship)")
    rows = defaultdict(lambda: [0, 0])
    for r in R:
        if final_ante(r) < 4: continue
        i = sum((x.get("interest") or 0) for x in r["rounds"] if x["ante"] <= 3)
        b = "0" if i == 0 else ("1-3" if i <= 3 else "4+")
        rows[b][1] += 1; rows[b][0] += final_ante(r) >= 5
    print(" ", {b: pw(*rows[b]) for b in ("0", "1-3", "4+")})
    print("\nrent paid through ante 3 (runs that reached ante 4) vs reach ante 5")
    rows = defaultdict(lambda: [0, 0])
    for r in R:
        if final_ante(r) < 4: continue
        i = sum((x.get("rent") or 0) for x in r["rounds"] if x["ante"] <= 3)
        b = "0" if i == 0 else ("3-9" if i <= 9 else ("12-21" if i <= 21 else "24+"))
        rows[b][1] += 1; rows[b][0] += final_ante(r) >= 5
    print(" ", {b: pw(*rows[b]) for b in ("0", "3-9", "12-21", "24+")})
    print("\nante-1: jokers owned when the Big / Boss is selected vs losing that blind")
    for kind in ("Small", "Big", "Boss"):
        rows = defaultdict(lambda: [0, 0])
        for r in R:
            for x in r["rounds"]:
                if x["ante"] == 1 and x["kind"] == kind and x["won"] is not None:
                    k = min(nx(x["jokers"], SCORER), 2)
                    rows[k][1] += 1; rows[k][0] += x["won"] is False
        print(" ", kind, "scorers 0/1/2+:", {k: pw(*rows[k]) for k in sorted(rows)})
    print("\nfirst shop (ante 1, after first cleared blind): money in, spend, what was bought")
    c = Counter(); m0 = []; left = []
    for r in R:
        if not r["shops"]: continue
        s = r["shops"][0]; m0.append(s["m0"]); left.append(s.get("m1"))
        bj = [b for b in s["buys"] if b["set"] == "Joker"]
        c["shops"] += 1; c["bought_joker"] += bool(bj); c["bought_pack"] += bool(s["packs"]); c["rerolled"] += bool(s["rerolls"])
        c["joker_offered"] += any(o.get("set") == "Joker" for o in s["offers"].values())
        c["bought_rental"] += any("R" in (b.get("s") or "") for b in bj)
        c["buffoon_offered"] += any(b["kind"] == "Buffoon" for b in s["boosters"].values())
        c["buffoon_bought"] += any(p["kind"] == "Buffoon" for p in s["packs"])
    print(" ", dict(c), "median m0", med(m0), "median m1", med(left))
    print("\nscorers at ante-2 entry vs final ante (runs reaching ante 2)")
    rows = defaultdict(list)
    for r in R:
        e = entry(r, 2)
        if e: rows[min(nx(e["jokers"], SCORER), 4)].append(final_ante(r))
    for k in sorted(rows):
        v = rows[k]; print(" ", k, "n", len(v), "mean final", f"{mean(v):.2f}", "die a2", pct(sum(x == 2 for x in v), len(v)), "reach5", pct(sum(x >= 5 for x in v), len(v)))
    print("\nrerolls by ante: shops | shops with reroll | rerolls | $ | xMult joker revealed by reroll (rr>0 offers) | of those bought")
    for a in range(1, 8):
        sh = [s for r in R for s in r["shops"] if s["ante"] == a]
        if not sh: continue
        rr = sum(s["rerolls"] for s in sh); sp = sum(s["reroll_spend"] for s in sh)
        xs = [o for s in sh for o in s["offers"].values() if o.get("rr", 0) > 0 and o.get("c") in XM]
        js = [o for s in sh for o in s["offers"].values() if o.get("rr", 0) > 0 and o.get("set") == "Joker"]
        print(" ", a, "|", len(sh), "|", sum(1 for s in sh if s["rerolls"]), "|", rr, "|", sp, "|", len(xs), f"(jokers {len(js)})", "|", sum(1 for o in xs if o.get("bought")))


def cap_ratio(x):
    """Capacity proxy of a finished round: mean score per played hand x hands_per_round / need."""
    if not x["plays"] or not x["need"]: return None
    return mean([p[0] for p in x["plays"]]) * (x.get("hands") or 3) / x["need"]


def sec_scale(R):
    print("\n## scale")
    print("best single hand per ante (max over rounds of the ante), runs that played the ante's boss or died in the ante")
    base = {1: 300, 2: 1000, 3: 3200, 4: 9000, 5: 25000, 6: 60000, 7: 110000, 8: 200000}
    best = defaultdict(dict)
    for i, r in enumerate(R):
        for x in r["rounds"]:
            if x["plays"]:
                best[i][x["ante"]] = max(best[i].get(x["ante"], 0), max(p[0] for p in x["plays"]))
    print("ante | n | boss/3 | median best | >=boss/3 | >=boss/2 | died this ante if <boss/3 | if boss/3..boss/2 | if >=boss/2")
    for a in range(1, 9):
        rows = [(best[i][a], final_ante(r) == a) for i, r in enumerate(R) if a in best[i]]
        if not rows: continue
        b = base[a] * 2
        g1 = [d for v, d in rows if v < b / 3]; g2 = [d for v, d in rows if b / 3 <= v < b / 2]; g3 = [d for v, d in rows if v >= b / 2]
        print(a, "|", len(rows), "|", f"{b / 3:.0f}", "|", f"{med([v for v, _ in rows]):.0f}", "|", pct(sum(v >= b / 3 for v, _ in rows), len(rows)), "|",
              pct(sum(v >= b / 2 for v, _ in rows), len(rows)), "|", pw(sum(g1), len(g1)), "|", pw(sum(g2), len(g2)), "|", pw(sum(g3), len(g3)))
    print("growth of best hand ante->ante (median, runs with both): ", end="")
    for a in range(1, 7):
        g = [best[i][a + 1] / best[i][a] for i in best if a in best[i] and a + 1 in best[i] and best[i][a] > 0]
        print(f"a{a}->a{a + 1} x{med(g):.2f} (n={len(g)}; need x{base[a + 1] / base[a]:.2f})", end="; ")
    print()
    print("\nPROSPECTIVE headroom: capacity of the previous cleared round (mean hand x 3 hands) / need of the NEXT blind -> P(lose next blind)")
    rows = defaultdict(lambda: [0, 0]); rows_a = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for r in R:
        xs = [x for x in r["rounds"] if x["won"] is not None]
        for p, q in zip(xs, xs[1:]):
            if not p["plays"] or not q["need"]: continue
            c = mean([pl[0] for pl in p["plays"]]) * 3 / q["need"]
            b = "<0.5" if c < 0.5 else "0.5-0.8" if c < 0.8 else "0.8-1.2" if c < 1.2 else "1.2-2" if c < 2 else "2-4" if c < 4 else "4+"
            rows[b][1] += 1; rows[b][0] += q["won"] is False
            ab = "a1-2" if q["ante"] <= 2 else "a3-4" if q["ante"] <= 4 else "a5+"
            rows_a[ab][b][1] += 1; rows_a[ab][b][0] += q["won"] is False
    order = ["<0.5", "0.5-0.8", "0.8-1.2", "1.2-2", "2-4", "4+"]
    print("  all:", {b: pw(*rows[b]) for b in order})
    for ab in rows_a: print(" ", ab, {b: pw(*rows_a[ab][b]) for b in order if rows_a[ab][b][1]})
    print("\nsame with best hand of previous round x3 / next need")
    rows = defaultdict(lambda: [0, 0])
    for r in R:
        xs = [x for x in r["rounds"] if x["won"] is not None]
        for p, q in zip(xs, xs[1:]):
            if not p["plays"] or not q["need"]: continue
            c = max(pl[0] for pl in p["plays"]) * 3 / q["need"]
            b = "<0.5" if c < 0.5 else "0.5-0.8" if c < 0.8 else "0.8-1.2" if c < 1.2 else "1.2-2" if c < 2 else "2-4" if c < 4 else "4+"
            rows[b][1] += 1; rows[b][0] += q["won"] is False
    print("  all:", {b: pw(*rows[b]) for b in order})
    print("\nante entry build -> P(clear this ante). xm = active xMult jokers (reliable+growth+cond) + polychrome")
    for a in (2, 3, 4, 5, 6):
        rows = defaultdict(lambda: [0, 0]); rl = defaultdict(lambda: [0, 0]); rj = defaultdict(lambda: [0, 0]); rs = defaultdict(lambda: [0, 0])
        for r in R:
            e = entry(r, a)
            if not e: continue
            ok = final_ante(r) > a
            k = min(nx(e["jokers"], XM) + poly(e["jokers"]), 3); rows[k][1] += 1; rows[k][0] += ok
            l = min(e["mlvl"], 5); rl[l][1] += 1; rl[l][0] += ok
            j = len(e["jokers"]); rj[j][1] += 1; rj[j][0] += ok
            s_ = min(nx(e["jokers"], SCORER), 6); rs[s_][1] += 1; rs[s_][0] += ok
        print(" ante", a, "by xm:", {k: pw(*rows[k]) for k in sorted(rows)})
        print("         by main lvl:", {k: pw(*rl[k]) for k in sorted(rl)})
        print("         by scorers:", {k: pw(*rs[k]) for k in sorted(rs)})
    print("\nmain hand family at ante-3 entry vs reach ante 5")
    fam = defaultdict(lambda: [0, 0])
    for r in R:
        e = entry(r, 3)
        if not e: continue
        m = e["main"]
        f = "pair-family" if m in ("Pair", "Two Pair", "Three of a Kind", "Full House", "Four of a Kind") else ("flush" if m and "Flush" in m else ("straight" if m == "Straight" else "high/none"))
        fam[f][1] += 1; fam[f][0] += final_ante(r) >= 5
    print(" ", {k: pw(*v) for k, v in fam.items()})
    print("\nmost common hand type actually played per ante bucket (share of plays), and median score by type at ante 3-4")
    pc = defaultdict(Counter); sc = defaultdict(list)
    for r in R:
        for x in r["rounds"]:
            ab = "a1-2" if x["ante"] <= 2 else "a3-4" if x["ante"] <= 4 else "a5+"
            for p in x["plays"]:
                pc[ab][p[2]] += 1
                if ab == "a3-4": sc[p[2]].append(p[0])
    for ab in pc:
        t = sum(pc[ab].values()); print(" ", ab, t, {k: f"{100 * v / t:.0f}%" for k, v in pc[ab].most_common(8)})
    print("  a3-4 median score by type:", {k: (len(v), med(v)) for k, v in sorted(sc.items(), key=lambda kv: -len(kv[1]))[:8]})
    print("\nwinners (n=%d): ante-entry profile" % sum(r["m_outcome"] == "win" for r in R))
    for r in R:
        if r["m_outcome"] != "win": continue
        print(" ", r["header"]["seed"], r["date"])
        for a in (2, 3, 4, 5, 6, 7, 8):
            e = entry(r, a)
            if e: print("    a%d $%d main %s L%d lvls %d jokers %s best %s" % (a, e["money"], e["main"], e["mlvl"], e["lvls"],
                        ",".join((j["k"] or "?")[2:] + ("*" + j["s"] if j.get("s") else "") + ("x%s" % j["x"] if j.get("x") else "") for j in e["jokers"]),
                        max((p[0] for x in r["rounds"] if x["ante"] == a for p in x["plays"]), default=0)))


def sec_slots(R):
    print("\n## slots (Black Deck: joker_slots = 6 = 5 base + 1)")
    print("ante entry: n | joker count distribution 0..6+ | mean | <=5 jokers (a slot open)")
    for a in range(1, 9):
        es = [e for r in R if (e := entry(r, a))]
        if not es: continue
        c = Counter(min(len(e["jokers"]), 7) for e in es)
        print(a, "|", len(es), "|", [c[k] for k in range(8)], "|", f"{mean([len(e['jokers']) for e in es]):.2f}", "|",
              pct(sum(len(e["jokers"]) < e["slots"] for e in es), len(es)))
    print("\nP(clear ante) by joker count at entry")
    for a in (3, 4, 5, 6):
        rows = defaultdict(lambda: [0, 0])
        for r in R:
            e = entry(r, a)
            if not e: continue
            k = "<=3" if len(e["jokers"]) <= 3 else str(min(len(e["jokers"]), 6))
            rows[k][1] += 1; rows[k][0] += final_ante(r) > a
        print(" ante", a, {k: pw(*rows[k]) for k in sorted(rows)})
    print("\ncomposition of the row at ante entry (mean count per run): xm | +mult | +chips | retrig | econ | utility | eternal non-scorer | rental | perishable")
    for a in range(2, 8):
        es = [e for r in R if (e := entry(r, a))]
        if not es: continue
        f = lambda fn: f"{mean([fn(e['jokers']) for e in es]):.2f}"
        print(" ", a, len(es), "|", f(lambda js: nx(js, XM)), "|", f(lambda js: nx(js, ("m",))), "|", f(lambda js: nx(js, ("c",))), "|", f(lambda js: nx(js, ("rt",))), "|",
              f(lambda js: nx(js, ("e",))), "|", f(lambda js: nx(js, ("u",))), "|",
              f(lambda js: sum(1 for j in js if "E" in j.get("s", "") and j.get("c") in ("e", "u"))), "|",
              f(lambda js: sum(1 for j in js if "R" in j.get("s", ""))), "|", f(lambda js: sum(1 for j in js if "P" in j.get("s", ""))))
    print("\nfull row (6/6) at ante-a entry: xm jokers in the row -> P(clear ante)")
    for a in (4, 5, 6):
        rows = defaultdict(lambda: [0, 0])
        for r in R:
            e = entry(r, a)
            if not e or len(e["jokers"]) < e["slots"]: continue
            k = min(nx(e["jokers"], XM) + poly(e["jokers"]), 3)
            rows[k][1] += 1; rows[k][0] += final_ante(r) > a
        print(" ante", a, {k: pw(*rows[k]) for k in sorted(rows)})
    print("\nxMult joker offered in a shop while the row is FULL vs with a free slot: offered | bought")
    rows = defaultdict(lambda: [0, 0])
    for r in R:
        for s in r["shops"]:
            for o in s["offers"].values():
                if o.get("c") not in XM: continue
                full = o["nj"] >= s["slots"]; aff = o["m"] >= o["cost"]
                k = ("full" if full else "free", "affordable" if aff else "short", o["c"])
                rows[k][1] += 1; rows[k][0] += bool(o.get("bought"))
    for k in sorted(rows): print(" ", k, pw(*rows[k]))
    print("\njoker sells per run by final ante; and class sold")
    sc = Counter(); n_s = defaultdict(list)
    for r in R:
        sells = [d for s in r["shops"] for d in s["sells"]] + r["sells_out"]
        n_s[min(final_ante(r), 7)].append(len(sells))
        for d in sells: sc[d.get("c")] += 1
    print(" ", {k: f"{mean(v):.2f} (n={len(v)})" for k, v in sorted(n_s.items())}, dict(sc))
    print("\nat death: jokers owned vs slots, money left, free slot AND money>=4")
    c = Counter(); rows = defaultdict(lambda: Counter())
    for r in R:
        if r["m_outcome"] != "loss": continue
        f = r["rounds"][-1]; a = r["end"]["ante"]
        njk = len(f["jokers"]); rows[a]["n"] += 1; rows[a]["free"] += njk < f["slots"]; rows[a]["free2"] += njk <= f["slots"] - 2
        rows[a]["m5"] += f["money"] >= 5; rows[a]["m10"] += f["money"] >= 10; rows[a]["free_m4"] += (njk < f["slots"] and f["money"] >= 4)
        rows[a]["noxm"] += (nx(f["jokers"], XM) + poly(f["jokers"]) == 0); rows[a]["dead"] += sum(1 for j in f["jokers"] if j.get("c") in ("e", "u"))
        rows[a]["jk"] += njk
    for a in sorted(rows):
        v = rows[a]; n = v["n"]
        print(" ante", a, "n", n, "free slot", pct(v["free"], n), "2+ free", pct(v["free2"], n), "money>=5 entering the fatal blind", pct(v["m5"], n), ">=10", pct(v["m10"], n),
              "free&$4+", pct(v["free_m4"], n), "0 xMult", pct(v["noxm"], n), "econ/utility jokers per row", f"{v['dead'] / n:.2f}", "jokers", f"{v['jk'] / n:.2f}")


def sec_boss(R):
    print("\n## boss")
    played = defaultdict(lambda: [0, 0]); by_ante = defaultdict(lambda: [0, 0]); ratios = defaultdict(list); ex = defaultdict(list)
    for r in R:
        for x in r["rounds"]:
            if x["kind"] != "Boss" or x["won"] is None: continue
            played[x["key"]][1] += 1; played[x["key"]][0] += x["won"] is False
            by_ante[x["ante"]][1] += 1; by_ante[x["ante"]][0] += x["won"] is False
            if x["won"] is False:
                ratios[x["key"]].append(x["total"] / x["need"] if x["need"] else None); ex[x["key"]].append((r["header"]["seed"], x["ante"], x["total"], x["need"]))
    rate = {a: v[0] / v[1] for a, v in by_ante.items()}
    exp = Counter()
    for r in R:
        for x in r["rounds"]:
            if x["kind"] == "Boss" and x["won"] is not None: exp[x["key"]] += rate[x["ante"]]
    print("boss loss rate by ante:", {a: pw(*by_ante[a]) for a in sorted(by_ante)})
    print("boss | lost/faced [95% CI] | expected losses from ante mix | obs/exp | median total/need when lost | example (seed, ante, total, need)")
    for k, v in sorted(played.items(), key=lambda kv: -(kv[1][0] / max(exp[kv[0]], 1e-9))):
        print(" ", k, "|", pw(*v), "|", f"{exp[k]:.1f}", "|", f"{v[0] / exp[k]:.2f}" if exp[k] else "-", "|", f"{med(ratios[k]):.2f}" if ratios[k] else "-", "|", ex[k][:2])
    print("\nprior-round capacity (mean hand x3 / boss need) for boss LOSSES vs boss WINS, by boss (median) -> low = under-scaled anyway; high = boss-specific")
    cap = defaultdict(lambda: ([], []))
    for r in R:
        xs = [x for x in r["rounds"] if x["won"] is not None]
        for p, q in zip(xs, xs[1:]):
            if q["kind"] != "Boss" or not p["plays"] or not q["need"]: continue
            c = mean([pl[0] for pl in p["plays"]]) * 3 / q["need"]
            cap[q["key"]][0 if q["won"] is False else 1].append(c)
    print("boss | lost n, median cap, share of losses with cap>=1.2 (looked safe) | won n, median cap")
    for k, (l, w) in sorted(cap.items(), key=lambda kv: -len(kv[1][0])):
        if len(l) + len(w) < 8: continue
        print(" ", k, "|", len(l), f"{med(l):.2f}" if l else "-", pct(sum(c >= 1.2 for c in l), len(l)), "|", len(w), f"{med(w):.2f}" if w else "-")
    print("\nP(lose boss) when prior capacity >= 1.2 ('looked safe'), per boss")
    for k, (l, w) in sorted(cap.items(), key=lambda kv: -sum(c >= 1.2 for c in kv[1][0]) / max(1, sum(c >= 1.2 for c in kv[1][0]) + sum(c >= 1.2 for c in kv[1][1]))):
        a = sum(c >= 1.2 for c in l); n = a + sum(c >= 1.2 for c in w)
        if n >= 8: print(" ", k, pw(a, n))
    print("\ndeaths by blind kind:", Counter(r["rounds"][-1]["kind"] for r in R if r["m_outcome"] == "loss"))


def sec_skip(R):
    print("\n## skip")
    for a in range(1, 7):
        for kind in ("Small", "Big"):
            sk = [0, 0]; pl = [0, 0]
            for r in R:
                if final_ante(r) < a: continue
                skipped = any(s["ante"] == a and s["kind"] == kind for s in r["skips"])
                playedk = any(x["ante"] == a and x["kind"] == kind for x in r["rounds"])
                if skipped: sk[1] += 1; sk[0] += final_ante(r) == a
                elif playedk: pl[1] += 1; pl[0] += final_ante(r) == a
            print(" ante", a, kind, "skip -> died this ante", pw(*sk), "| played ->", pw(*pl))
    tags = defaultdict(lambda: [0, 0, []])
    for r in R:
        for s in r["skips"]:
            t = tags[(s["tag"], "a1" if s["ante"] == 1 else "a2+")]
            t[1] += 1; t[0] += final_ante(r) == s["ante"]; t[2].append(final_ante(r) - s["ante"])
    print("tag (ante bucket) | died in the skip ante | mean antes survived after")
    for k, v in sorted(tags.items(), key=lambda kv: -kv[1][1])[:30]:
        print(" ", k, pw(v[0], v[1]), f"{mean(v[2]):.2f}")


def sec_supply(R):
    print("\n## supply")
    print("ante | shops | joker offers | xr | xg | xc | clean(no sticker) share of jokers | rental share | xm offers affordable at sight | xm bought")
    for a in range(1, 8):
        sh = [s for r in R for s in r["shops"] if s["ante"] == a]
        js = [o for s in sh for o in s["offers"].values() if o.get("set") == "Joker"]
        if not js: continue
        xm = [o for o in js if o["c"] in XM]
        print(" ", a, "|", len(sh), "|", len(js), "|", sum(o["c"] == "xr" for o in js), "|", sum(o["c"] == "xg" for o in js), "|", sum(o["c"] == "xc" for o in js), "|",
              pct(sum(not o.get("s") for o in js), len(js)), "|", pct(sum("R" in o.get("s", "") for o in js), len(js)), "|",
              pct(sum(o["m"] >= o["cost"] for o in xm), len(xm)), "|", pct(sum(bool(o.get("bought")) for o in xm), len(xm)))
    print("\nshops (first view, rr=0) showing >=1 xMult joker by ante; per-reroll view rate")
    for a in range(1, 7):
        sh = [s for r in R for s in r["shops"] if s["ante"] == a]
        v0 = sum(any(o.get("c") in XM and o.get("rr", 0) == 0 for o in s["offers"].values()) for s in sh)
        rr = sum(s["rerolls"] for s in sh); vr = len({(id(s), o["rr"]) for s in sh for o in s["offers"].values() if o.get("c") in XM and o.get("rr", 0) > 0})
        print(" ", a, "first view", pw(v0, len(sh)), "| reroll views", pw(vr, rr))
    print("\nBuffoon packs opened: n | contains xm | picked xm | skipped; Celestial: n | contains main-hand planet | picked it")
    PL = {"Pair": "c_mercury", "Two Pair": "c_uranus", "Three of a Kind": "c_venus", "Straight": "c_saturn", "Flush": "c_jupiter",
          "Full House": "c_earth", "Four of a Kind": "c_mars", "High Card": "c_pluto"}
    for ab, lo, hi in (("a1", 1, 1), ("a2-3", 2, 3), ("a4+", 4, 9)):
        packs = [(s, p) for r in R for s in r["shops"] if lo <= s["ante"] <= hi for p in s["packs"] if p.get("cards")]
        bf = [p for _, p in packs if p["kind"] == "Buffoon"]; ce = [p for _, p in packs if p["kind"] == "Celestial"]
        print(" ", ab, "Buffoon", len(bf), sum(any(c.get("c") in XM for c in p["cards"]) for p in bf), sum(any(c.get("c") in XM for c in p["picks"]) for p in bf), sum(p["skip"] for p in bf),
              "| Celestial", len(ce), sum(PL.get(p.get("mainhand")) in [c["k"] for c in p["cards"]] for p in ce), sum(PL.get(p.get("mainhand")) in [c["k"] for c in p["picks"]] for p in ce),
              "| $ Buffoon", sum(p["cost"] or 0 for p in bf), "$ Celestial", sum(p["cost"] or 0 for p in ce))
    print("\nvouchers bought:", Counter(v["k"] for r in R for s in r["shops"] for v in s["vbuy"]).most_common(12))


def sec_tactic(R):
    print("\n## tactic")
    c = Counter(); margins = []
    for r in R:
        if r["m_outcome"] != "loss": continue
        x = r["rounds"][-1]
        c["deaths"] += 1; c["disc_unused"] += x["ndisc"] < (x.get("disc") or 0); c["no_disc_used"] += x["ndisc"] == 0
        c["plays<hands"] += len(x["plays"]) < (x.get("hands") or 3)
        if x["need"]: margins.append(x["total"] / x["need"])
        small = [p for p in x["plays"] if p[1] <= 2]
        c["had_1-2card_play"] += bool(small)
    print(" ", dict(c))
    print("won rounds: hands used distribution by ante bucket (unused hands pay $1)")
    for ab, lo, hi in (("a1-2", 1, 2), ("a3-4", 3, 4), ("a5+", 5, 9)):
        xs = [x for r in R for x in r["rounds"] if x["won"] and lo <= x["ante"] <= hi]
        print(" ", ab, len(xs), Counter(len(x["plays"]) for x in xs).most_common(), "discards used mean", f"{mean([x['ndisc'] for x in xs]):.2f}")
    print("cards per play (share of plays with 5 cards) by ante bucket")
    for ab, lo, hi in (("a1-2", 1, 2), ("a3-4", 3, 4), ("a5+", 5, 9)):
        ps = [p for r in R for x in r["rounds"] if lo <= x["ante"] <= hi for p in x["plays"]]
        print(" ", ab, len(ps), pct(sum(p[1] == 5 for p in ps), len(ps)))
    print("consumables used per run by kind prefix through ante 3 (runs reaching ante 4)")
    u = Counter(); n = 0
    for r in R:
        if final_ante(r) < 4: continue
        n += 1
        for a, ph, k in r["uses"]:
            if a <= 3 and k: u[k] += 1
    print(" ", n, [(k, f"{v / n:.2f}") for k, v in u.most_common(20)])


SECS = {"death": sec_death, "econ": sec_econ, "scale": sec_scale, "slots": sec_slots, "boss": sec_boss, "skip": sec_skip,
        "supply": sec_supply, "tactic": sec_tactic}

if __name__ == "__main__":
    R = load()
    for name in (sys.argv[1:] or list(SECS)):
        SECS[name](R)
