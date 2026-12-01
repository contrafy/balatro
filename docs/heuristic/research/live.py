"""Tonight's games (read-only): per-blind headroom scored with the logistic fitted on the historical 535 runs.

    python docs/heuristic/research/extract.py --live && python docs/heuristic/research/live.py

Out-of-sample check of FINDINGS 2.2: logit P(loss) = -3.43 - 1.03*log2(headroom) + 0.76*[boss] + 0.44*ante.
"""

from __future__ import annotations

import json
import math
import sys

sys.path.insert(0, "docs/heuristic/research")
from analyze import mean, nx, poly, XM, SCORER  # noqa: E402


def p_loss(h, boss, ante):
    return 1 / (1 + math.exp(-(-3.428 - 1.025 * math.log2(max(h, 1e-3)) + 0.762 * boss + 0.436 * ante)))


def main():
    runs = [json.loads(l) for l in open("data/heuristic_research/live.jsonl", encoding="utf-8")]
    n = 0; exp = 0.0; obs = 0; buckets = {}
    for r in runs:
        xs = [x for x in r["rounds"] if x["won"] is not None]
        state = (r["end"] or {}).get("outcome") or "live"
        last = r["rounds"][-1] if r["rounds"] else None
        cur = r.get("live") or (r["end"] or {}).get("final") or {}
        js = cur.get("jokers") or []
        print(f"{r['header']['seed']} port {r['header']['port']} {state} ante {r['max_ante']} steps {r['steps']} ${cur.get('money')} "
              f"jokers {len(js)}/{cur.get('slots')} xm {nx(js, XM) + poly(js)} main {cur.get('main')} L{cur.get('mlvl')}")
        print("   row:", ", ".join((j.get("k") or "?")[2:] + ("*" + j["s"] if j.get("s") else "") + (f" x{j['x']}" if j.get("x") else "") for j in js))
        for p, q in zip(xs, xs[1:]):
            if not p["plays"] or not q["need"]: continue
            h = mean([pl[0] for pl in p["plays"]]) * 3 / q["need"]; pl = p_loss(h, q["kind"] == "Boss", q["ante"])
            n += 1; exp += pl; obs += q["won"] is False
            b = "<0.8" if h < 0.8 else "0.8-1.2" if h < 1.2 else "1.2-2" if h < 2 else "2+"
            c = buckets.setdefault(b, [0, 0, 0.0]); c[1] += 1; c[0] += q["won"] is False; c[2] += pl
            flag = "LOST" if q["won"] is False else ""
            if pl >= 0.25 or flag:
                print(f"   a{q['ante']} {q['kind']:5s} {q['key']:14s} headroom {h:5.2f} p_loss {pl:.2f} ${q['money']:>3} jokers {len(q['jokers'])} "
                      f"scored {q['total']}/{q['need']} {flag}")
        if last and last["won"] is None and xs and xs[-1]["plays"] and last["need"]:
            h = mean([pl[0] for pl in xs[-1]["plays"]]) * 3 / last["need"]
            print(f"   NOW a{last['ante']} {last['kind']} {last['key']} headroom {h:.2f} p_loss {p_loss(h, last['kind'] == 'Boss', last['ante']):.2f} "
                  f"${last['money']} jokers {len(last['jokers'])} (prediction made before the outcome)")
    print(f"\nblinds scored {n}: expected losses {exp:.1f}, observed {obs}")
    for b in ("<0.8", "0.8-1.2", "1.2-2", "2+"):
        if b in buckets: print(f"  headroom {b}: lost {buckets[b][0]}/{buckets[b][1]}, expected {buckets[b][2]:.1f}")
    fin = [r for r in runs if r["end"] and r["end"].get("outcome") in ("win", "loss")]
    print("finished", len(fin), [(r["header"]["seed"], r["end"]["outcome"], r["end"]["ante"]) for r in fin])


if __name__ == "__main__":
    main()
