"""Second-pass tables (confound checks) for FINDINGS.md. Same cache as analyze.py."""

from __future__ import annotations

import math
import sys
from collections import Counter, defaultdict

sys.path.insert(0, "docs/heuristic/research")
from analyze import load, final_ante, entry, nx, poly, pw, pct, mean, med, XM, SCORER  # noqa: E402

BASE = {1: 300, 2: 1000, 3: 3200, 4: 9000, 5: 25000, 6: 60000, 7: 110000, 8: 200000}


def capb(c):
    return "<0.8" if c < 0.8 else "0.8-1.2" if c < 1.2 else "1.2-2" if c < 2 else "2+"


def monb(m):
    return "$0-4" if m < 5 else "$5-9" if m < 10 else "$10-19" if m < 20 else "$20+"


def prev_cap(r, a):
    """Capacity of the build entering ante a: mean hand of the last cleared round before ante a, x3, / boss need of ante a."""
    prev = [x for x in r["rounds"] if x["ante"] < a and x["won"] and x["plays"]]
    if not prev: return None
    return mean([p[0] for p in prev[-1]["plays"]]) * 3 / (BASE[a] * 2)


def two_way(R):
    print("## money x capacity at ante entry -> P(die in that ante). capacity = last cleared round mean hand x3 / this ante's boss need")
    for a in (3, 4, 5):
        rows = defaultdict(lambda: [0, 0])
        for r in R:
            e = entry(r, a); c = prev_cap(r, a)
            if not e or c is None: continue
            k = (("<0.5" if c < 0.5 else "0.5-1" if c < 1 else "1+"), monb(e["money"]))
            rows[k][1] += 1; rows[k][0] += final_ante(r) == a
        print(" ante", a)
        for cb in ("<0.5", "0.5-1", "1+"):
            print("   cap", cb, {mb: pw(*rows[(cb, mb)]) for mb in ("$0-4", "$5-9", "$10-19", "$20+") if rows[(cb, mb)][1]})


def logit(R):
    try:
        import numpy as np
    except ImportError:
        print("no numpy"); return
    print("\n## logistic: P(clear ante a) ~ standardized features at ante entry (IRLS, ridge 1e-2); coef = log-odds per 1 SD")
    names = ["log2 capacity", "log2(1+money)", "n jokers", "xm count", "main lvl", "rentals", "scorers"]
    for a in (3, 4, 5):
        X = []; y = []
        for r in R:
            e = entry(r, a); c = prev_cap(r, a)
            if not e or not c: continue
            js = e["jokers"]
            X.append([math.log2(c), math.log2(1 + max(0, e["money"])), len(js), nx(js, XM) + poly(js), e["mlvl"],
                      sum(1 for j in js if "R" in j.get("s", "")), nx(js, SCORER)])
            y.append(1.0 if final_ante(r) > a else 0.0)
        X = np.array(X); y = np.array(y)
        sd = X.std(0); sd[sd == 0] = 1
        Z = (X - X.mean(0)) / sd
        Z1 = np.hstack([np.ones((len(Z), 1)), Z]); w = np.zeros(Z1.shape[1])
        for _ in range(50):
            p = 1 / (1 + np.exp(-Z1 @ w)); W = p * (1 - p)
            H = Z1.T @ (Z1 * W[:, None]) + 1e-2 * np.eye(len(w)); g = Z1.T @ (y - p) - 1e-2 * w
            w = w + np.linalg.solve(H, g)
        se = np.sqrt(np.diag(np.linalg.inv(H)))
        print(" ante", a, "n", len(y), "base rate", f"{y.mean():.2f}")
        for n_, c_, s_, sdv in zip(names, w[1:], se[1:], sd):
            print(f"    {n_:16s} {c_:+.2f} +-{1.96 * s_:.2f}  (1 SD = {sdv:.2f})")


def ante1(R):
    print("\n## ante-1 first shop: what was done with the first $ -> scorers at Big select, ante-1 death, final ante")
    rows = defaultdict(list)
    for r in R:
        if not r["shops"]: continue
        s = r["shops"][0]
        if s["ante"] != 1: continue
        bj = any(b["set"] == "Joker" for b in s["buys"]); bp = any(p["kind"] == "Buffoon" for p in s["packs"])
        k = "shop joker + buffoon" if bj and bp else "shop joker only" if bj else "buffoon only" if bp else "neither"
        nxt = [x for x in r["rounds"] if x["ante"] == 1 and x["kind"] != "Small"]
        sc = nx(nxt[0]["jokers"], SCORER) if nxt else None
        rows[k].append((sc, final_ante(r), s["m0"], s.get("m1")))
    for k, v in rows.items():
        print(" ", k, "n", len(v), "mean scorers next blind", f"{mean([x[0] for x in v]):.2f}", "0 scorers", pct(sum(x[0] == 0 for x in v if x[0] is not None), len(v)),
              "died a1", pct(sum(x[1] == 1 for x in v), len(v)), "died a<=2", pct(sum(x[1] <= 2 for x in v), len(v)), "mean final", f"{mean([x[1] for x in v]):.2f}", "m0", med([x[2] for x in v]))
    print("ante-1 Buffoon packs: jokers offered per pack, pick classes, sticker of pick")
    pk = [p for r in R for s in r["shops"] if s["ante"] == 1 for p in s["packs"] if p["kind"] == "Buffoon" and p.get("cards")]
    print("  n", len(pk), "any scorer offered", pct(sum(any(c.get("c") in SCORER for c in p["cards"]) for p in pk), len(pk)),
          "picked class", Counter(c.get("c") for p in pk for c in p["picks"]).most_common(), "picked sticker", Counter(c.get("s") or "clean" for p in pk for c in p["picks"]).most_common())
    print("ante-1 shop joker offers (first view): scorer offered & affordable", end=" ")
    sh = [s for r in R for s in r["shops"] if s["ante"] == 1]
    print(pct(sum(any(o.get("c") in SCORER and o["m"] >= o["cost"] and o.get("rr", 0) == 0 for o in s["offers"].values()) for s in sh), len(sh)),
          "| clean scorer affordable", pct(sum(any(o.get("c") in SCORER and o["m"] >= o["cost"] and not o.get("s") and o.get("rr", 0) == 0 for o in s["offers"].values()) for s in sh), len(sh)))


def rentals(R):
    print("\n## rentals: jokers bought with a rental sticker (shop buys + pack picks), by ante bucket and class; rent paid per run")
    c = Counter()
    for r in R:
        for s in r["shops"]:
            ab = "a1-2" if s["ante"] <= 2 else "a3+"
            for b in s["buys"]:
                if b["set"] == "Joker": c[(ab, "R" in (b.get("s") or ""), b.get("c") in XM)] += 1
            for p in s["packs"]:
                for k in p["picks"]:
                    if k.get("set") == "Joker": c[(ab, "R" in (k.get("s") or ""), k.get("c") in XM)] += 1
    for ab in ("a1-2", "a3+"):
        tot = sum(v for k, v in c.items() if k[0] == ab); rent = sum(v for k, v in c.items() if k[0] == ab and k[1])
        print(" ", ab, "jokers acquired", tot, "rental", pct(rent, tot), "rental xm", c[(ab, True, True)], "rental non-xm", c[(ab, True, False)])
    print("rental count at ante entry -> P(clear ante), split by scorer count")
    for a in (2, 3, 4):
        rows = defaultdict(lambda: [0, 0])
        for r in R:
            e = entry(r, a)
            if not e: continue
            rn = min(sum(1 for j in e["jokers"] if "R" in j.get("s", "")), 2); sc = "sc<=2" if nx(e["jokers"], SCORER) <= 2 else "sc3-4" if nx(e["jokers"], SCORER) <= 4 else "sc5+"
            rows[(sc, rn)][1] += 1; rows[(sc, rn)][0] += final_ante(r) > a
        print(" ante", a, {k: pw(*v) for k, v in sorted(rows.items())})
    tr = [sum(x.get("rent") or 0 for x in r["rounds"]) for r in R]; tc = [sum(x.get("cash") or 0 for x in r["rounds"]) for r in R]
    print("  rent / cash-out income over all runs:", sum(tr), "/", sum(tc), f"= {100 * sum(tr) / sum(tc):.0f}%")


def tactic(R):
    print("\n## tactic: lost rounds with discards left (boss The Water excluded: it has 0 discards)")
    c = Counter(); ex = []
    for r in R:
        if r["m_outcome"] != "loss": continue
        x = r["rounds"][-1]
        if x["key"] == "bl_water": continue
        c["deaths"] += 1
        left = (x.get("disc") or 0) - x["ndisc"]
        c["discards_left>=1"] += left >= 1; c["discards_left=all"] += x["ndisc"] == 0
        ratio = x["total"] / x["need"] if x["need"] else 0
        if left >= 1 and ratio >= 0.7: c["left>=1 & ratio>=0.7"] += 1; ex.append((r["header"]["seed"], x["ante"], x["key"], x["total"], x["need"], left))
        c["final hand < 50% of mean of earlier hands"] += len(x["plays"]) >= 2 and x["plays"][-1][0] < 0.5 * mean([p[0] for p in x["plays"][:-1]])
        c["hand types in fatal round >=2"] += len({p[2] for p in x["plays"]}) >= 2
        c["high card played in fatal round"] += any(p[2] == "High Card" for p in x["plays"])
    print(" ", dict(c)); print("  examples", ex[:6])
    print("score dispersion inside a round (won+lost rounds with 3 plays, ante>=3): max/min play ratio quartiles")
    rs = sorted(max(p[0] for p in x["plays"]) / max(1, min(p[0] for p in x["plays"])) for r in R for x in r["rounds"] if x["ante"] >= 3 and len(x["plays"]) == 3)
    print("  n", len(rs), "p25/50/75", rs[len(rs) // 4], rs[len(rs) // 2], rs[3 * len(rs) // 4])
    print("near-miss deaths (ratio>=0.85): n and how many held >= $5 at blind select / had free slot")
    nm = [r for r in R if r["m_outcome"] == "loss" and r["rounds"][-1]["need"] and r["rounds"][-1]["total"] / r["rounds"][-1]["need"] >= 0.85]
    print("  n", len(nm), "held>=$5", pct(sum(r["rounds"][-1]["money"] >= 5 for r in nm), len(nm)), "held>=$10", pct(sum(r["rounds"][-1]["money"] >= 10 for r in nm), len(nm)),
          "free slot", pct(sum(len(r["rounds"][-1]["jokers"]) < r["rounds"][-1]["slots"] for r in nm), len(nm)))


def last_shop(R):
    print("\n## last shop before the fatal blind: money in, money out, what was on offer and left unbought")
    c = Counter()
    for r in R:
        if r["m_outcome"] != "loss" or not r["shops"]: continue
        s = r["shops"][-1]; x = r["rounds"][-1]
        if "m1" not in s: continue
        c["n"] += 1; c["left>=5"] += s["m1"] >= 5; c["left>=10"] += s["m1"] >= 10
        free = len(s["exit"]["jokers"]) < s["slots"]
        unb = [o for o in s["offers"].values() if o.get("set") == "Joker" and not o.get("bought") and o.get("c") in SCORER and o["cost"] <= s["m1"]]
        c["affordable scorer joker left on shelf at exit (free slot)"] += bool(unb) and free
        c["affordable xm left on shelf at exit"] += any(o["c"] in XM for o in unb)
        bfl = [b for b in s["boosters"].values() if b["kind"] == "Buffoon" and b["cost"] <= s["m1"]]
        c["affordable Buffoon pack unopened at exit (free slot)"] += bool(bfl) and free and not any(p["kind"] == "Buffoon" for p in s["packs"])
        c["fatal blind is boss"] += x["kind"] == "Boss"
    print(" ", dict(c))


def growth(R):
    print("\n## what was added in ante a's shops by runs whose best hand grew >=x2.8 into ante a+1 vs <x1.5 (a in 3..5); acquisitions per run")
    best = defaultdict(dict)
    for i, r in enumerate(R):
        for x in r["rounds"]:
            if x["plays"]: best[i][x["ante"]] = max(best[i].get(x["ante"], 0), max(p[0] for p in x["plays"]))
    acc = {"fast": Counter(), "slow": Counter()}; n = Counter()
    for i, r in enumerate(R):
        for a in (3, 4, 5):
            if a not in best[i] or a + 1 not in best[i] or best[i][a] <= 0: continue
            g = best[i][a + 1] / best[i][a]
            grp = "fast" if g >= 2.8 else "slow" if g < 1.5 else None
            if not grp: continue
            n[grp] += 1
            e0 = entry(r, a); e1 = entry(r, a + 1)
            acc[grp]["d_xm"] += (nx(e1["jokers"], XM) + poly(e1["jokers"])) - (nx(e0["jokers"], XM) + poly(e0["jokers"]))
            acc[grp]["d_mlvl"] += e1["mlvl"] - e0["mlvl"] if e1["main"] == e0["main"] else 0
            acc[grp]["d_lvls"] += e1["lvls"] - e0["lvls"]
            acc[grp]["d_jokers"] += len(e1["jokers"]) - len(e0["jokers"])
            acc[grp]["d_mult"] += nx(e1["jokers"], ("m",)) - nx(e0["jokers"], ("m",))
            acc[grp]["d_retrig"] += nx(e1["jokers"], ("rt",)) - nx(e0["jokers"], ("rt",))
            acc[grp]["xgrow_gain"] += sum((j.get("x") or 1) for j in e1["jokers"] if j.get("c") == "xg") - sum((j.get("x") or 1) for j in e0["jokers"] if j.get("c") == "xg")
            for s in r["shops"]:
                if s["ante"] == a + 1 and False: pass
    for g in acc: print(" ", g, "n", n[g], {k: f"{v / n[g]:+.2f}" for k, v in acc[g].items()})
    print("\nxMult jokers held at entry of ante 5+ (key: runs holding, P(clear that ante)) -- top keys")
    rows = defaultdict(lambda: [0, 0])
    for r in R:
        for a in (5, 6, 7):
            e = entry(r, a)
            if not e: continue
            for j in e["jokers"]:
                if j.get("c") in XM or j.get("k") in ("j_blueprint", "j_brainstorm"):
                    rows[j["k"]][1] += 1; rows[j["k"]][0] += final_ante(r) > a
    base = [0, 0]
    for r in R:
        for a in (5, 6, 7):
            if entry(r, a): base[1] += 1; base[0] += final_ante(r) > a
    print("  baseline", pw(*base))
    for k, v in sorted(rows.items(), key=lambda kv: -kv[1][1])[:16]: print("  ", k, pw(*v))


if __name__ == "__main__":
    R = load()
    fns = {"two": two_way, "logit": logit, "ante1": ante1, "rent": rentals, "tactic": tactic, "last": last_shop, "growth": growth}
    for n in (sys.argv[1:] or list(fns)): fns[n](R)
