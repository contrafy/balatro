"""Failure-mode profile of a headless bench result file (scientist's `docs/heuristic/results/<label>.jsonl`).

    python docs/heuristic/research/bot_deaths.py docs/heuristic/results/policy-v0-default-B0.jsonl [more.jsonl]

Uses only the per-run rows the harness writes (ante, lost_to, lost_scored/needed, money, jokers at the end).
Prints the same cuts as FINDINGS sections 2, 3.2, 5 so a policy can be read against the recorded-player reference.
"""

from __future__ import annotations

import json
import sys
from collections import Counter

sys.path.insert(0, "docs/heuristic/research")
from extract import jclass  # noqa: E402

XM = ("xr", "xg", "xc"); SC = XM + ("m", "c", "rt")
# recorded players (FINDINGS 2.1): share of runs dying in ante 1..8, and state at death
REF_DIE = {1: 42 / 535, 2: 71 / 535, 3: 110 / 535, 4: 120 / 535, 5: 115 / 535, 6: 50 / 535, 7: 15 / 535, 8: 7 / 535}


def profile(path):
    rows = [json.loads(l) for l in open(path, encoding="utf-8")]
    runs = [r for r in rows if r.get("kind") == "run"]
    if not runs:
        print(path, "no runs"); return
    n = len(runs); ok = [r for r in runs if r["status"] == "ok"]
    print(f"\n== {path}: {n} runs, ok {len(ok)}, wins {sum(r['won'] for r in runs)}, mean ante {sum(r['ante'] for r in runs) / n:.2f}, "
          f"mean clears {sum(r['clears'] for r in runs) / n:.2f}, mean fitness {sum(r['fitness'] for r in runs) / n:.3f}, "
          f"s/run {sum(r.get('wall_s') or 0 for r in runs) / n:.2f}")
    print("status", dict(Counter(r["status"] for r in runs)))
    lost = [r for r in ok if not r["won"]]
    print("ante | died (share of runs; recorded players) | Small/Big/Boss | median scored/needed | <0.5 | >=0.85 | median $ | mean jokers | 0 scorers | 0 xMult | free slot (<6)")
    for a in sorted({r["ante"] for r in lost}):
        g = [r for r in lost if r["ante"] == a]
        k = Counter("Small" if r["lost_to"] == "bl_small" else "Big" if r["lost_to"] == "bl_big" else "Boss" for r in g)
        rat = sorted((r["lost_scored"] or 0) / r["lost_needed"] for r in g if r.get("lost_needed"))
        cls = [[jclass(j) for j in (r.get("jokers") or [])] for r in g]
        ms = sorted(r.get("money") or 0 for r in g)
        print(f"{a} | {len(g)} ({100 * len(g) / n:.0f}%; {100 * REF_DIE.get(a, 0):.0f}%) | {k['Small']}/{k['Big']}/{k['Boss']} | "
              f"{rat[len(rat) // 2] if rat else float('nan'):.2f} | {sum(x < 0.5 for x in rat)} | {sum(x >= 0.85 for x in rat)} | {ms[len(ms) // 2]} | "
              f"{sum(len(c) for c in cls) / len(g):.2f} | {sum(not any(x in SC for x in c) for c in cls)} | {sum(not any(x in XM for x in c) for c in cls)} | {sum(len(c) < 6 for c in cls)}")
    reach = Counter()
    for r in runs:
        for a in range(1, r["ante"] + 1): reach[a] += 1
    print("reach ante (share):", {a: f"{100 * reach[a] / n:.0f}%" for a in sorted(reach)}, "| recorded players: 2: 92%, 3: 79%, 4: 58%, 5: 36%, 6: 14%")
    bosses = Counter(r["lost_to"] for r in lost if r["lost_to"] not in ("bl_small", "bl_big"))
    print("lost to boss:", bosses.most_common(12))
    rich = [r for r in lost if (r.get("money") or 0) >= 10]
    print(f"died holding $10+: {len(rich)}/{len(lost)}; died holding $5+ with a free slot: "
          f"{sum(1 for r in lost if (r.get('money') or 0) >= 5 and len(r.get('jokers') or []) < 6)}/{len(lost)}")
    jc = Counter(j for r in lost for j in (r.get("jokers") or []))
    print("most held at death:", jc.most_common(12))
    errs = Counter((r.get("error") or "")[:90] for r in runs if r["status"] != "ok")
    if errs: print("errors:", errs.most_common(5))


if __name__ == "__main__":
    for p in sys.argv[1:]:
        profile(p)
