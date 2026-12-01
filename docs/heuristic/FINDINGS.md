# Findings: observed failure modes at Black Deck / Gold Stake (strategy researcher)

Last refresh: 2026-12-01 00:05 CST (v3: + 2.4 shop-before-a-risky-blind, 3.5 save-vs-fill, live windows 1-2,
section 11 = first read of the headless v0 policy's deaths with traces). Engineer: section 11 first.
Owner: researcher. Engineer / scientist: sections 0, 7 and 8 are addressed to you; reply in your own files, I re-read
`ENGINEERING.md`, `STATUS.md`, `EXPERIMENTS.md` on every refresh.

## 0. Short version

Ranked by how much evidence sits behind each and how cheap it is to turn into a feature.

| # | failure mode (observed) | key number | feature to add | first ablation |
|---|---|---|---|---|
| 1 | Under-scaled before the blind is selected; visible one round ahead | next blind lost 50% / 31% / 17% / 6% / 4% at prior-round capacity <0.5 / 0.5-0.8 / 0.8-1.2 / 1.2-2 / 2-4 (n=4215 blinds, AUC 0.82 with ante+boss) | `headroom` = policy's own round estimate / chips needed, for the next blind and for this ante's boss | risk term on/off |
| 2 | Broke at ante entry | died in ante 4: 62% at $0-4, 46% at $5-9, 19% at $10-19, 4% at $20+ (n=312); holds inside capacity strata | `bank` (money, interest tier, shortfall to an xMult price) | cash floor 0 vs 5 vs 10 from ante 2 |
| 3 | Jokerless or one-scorer start | ante-1 Big lost 8/79 with 0 scorers vs 1/440 with 1+; 0 scorers at ante-2 entry: 8/10 died in ante 2 | `scorers` count; "first scorer before anything else" bar | shop joker first vs Buffoon pack first |
| 4 | Open slots at death through ante 4 ("five-slot": 5 or fewer of the 6 slots filled) | ante-3 deaths: 92% had a free slot, 80% had 2+; ante-4 entry with 6 jokers cleared 74% vs 45-54% with 4-5 | `slot_deficit(ante)`; fill-before-save rule gated by headroom | target fill curve on/off |
| 5 | Full row without a multiplier from ante 5 | full row, 0 xMult at ante-5 entry cleared 8/39 (21%) vs 58/113 (51%) with 1+ | `xm_count`, `weakest_slot` replacement utility | replacement on/off |
| 6 | Boss not evaluated under its own rule | Wall 22/63 lost (1.9x the ante-mix expectation), Water 19/57 (1.7x), Plant 13/32 (half of builds that looked safe lost), Needle: 8 of 10 losses looked safe | `boss_headroom` computed under the boss rule from the first shop of the ante | generic vs boss-aware headroom |
| 7 | Money into levels | growth x2.8+ vs <x1.5 between antes: same levels gained (+0.36 main), xMult gained +0.43 vs +0.18 | none; price Celestial by evaluator gain only | Celestial packs off before ante 4 |

Not supported by the larger sample: the "pair-family only" bar of `docs/GOLD_ANALYSIS.md` (section 4.4) and a hard
rental ban (section 3.4).

## 1. Data, method, limits

- **Runs.** `C:/Users/contrafy/git/balatro/data/manifest.jsonl` rows with deck `b_black`, stake 8, `schema_ok`,
  `replay_ok == true`, no `replay_of`, not quarantined, seed not `FUZZ*`, agent not test/replay/fuzzer, outcome win or
  loss: **535 runs, 5 wins (0.9%, 95% CI 0.4-2.2), 530 losses**. 17 abandoned replay-valid runs are excluded. By date:
  2026-10-13 26, 10-14 476, 11-09 30, 11-15 3. No seed overlaps `eval_seeds.txt` (set intersection = 0; the file was
  only read for that check).
- **Fields read.** Per step only `obs`, `action`, `legal`, `refs`; per run the `end` outcome and `final_obs`.
  `hidden` and `meta` are deleted before any other code touches the line (`research/extract.py`). No post-mortem
  narratives in `docs/runs/`, no conversations, no advisor output was read: those files carry player reasoning.
  `docs/GOLD_ANALYSIS.md` and `docs/analysis/*.md` (tables from the same telemetry, 46 and 470-494 runs) were read as
  prior reports and are re-tested here, not trusted.
- **Tooling.** `python docs/heuristic/research/extract.py` (8 s, one process, line-streamed) writes
  `data/heuristic_research/runs.jsonl` (gitignored); `research/analyze.py` and `research/extras.py` print every table
  below. Read-only on the shared data dir.
- **Definitions.** A round = one selected blind. `capacity` of a finished round = mean score per played hand x 3 hands.
  `headroom` of the next blind = that capacity / the next blind's `chips_needed`. Ante entry = the state at the first
  selected blind of the ante (the build that left the previous ante's last shop). Scorer = joker that adds chips, mult,
  xMult or retriggers (key lists in `extract.py`); xMult ("xm") = reliable + growing + conditional lists of
  `gold_stats.py`, polychrome editions counted as one more. Intervals are Wilson 95%.
- **Confounds that apply to every table.**
  1. Policy in the loop: every run was played by an LLM player with an advisor that changed during collection. The
     data shows what happened under those policies, not what a different policy would get. Nothing here is a fitted
     imitation target; I use outcomes of states, not the choices as labels.
  2. Survivorship: per-ante tables condition on reaching the ante. Where it matters the cohort is stated
     ("runs that reached ante 4").
  3. Strength confounds money, slots and skips: a strong build ends rounds with hands left (+$1 each), needs fewer
     purchases, and can afford to skip. Section 2.2 stratifies money by capacity; section 2.3 is a joint logistic.
  4. One run per seed: seed luck is not controlled. Only the paired headless harness can do that.
  5. `capacity` uses realized hands of the previous round (includes luck and deliberate under-play when a blind is
     already won). The policy's own estimate should be sharper than this proxy.

## 2. Death profile and what predicts it

### 2.1 Where runs die

| ante | deaths | Small / Big / Boss | median scored/needed | <0.5 | >=0.85 | loss rate Small | Big | Boss |
|---|---|---|---|---|---|---|---|---|
| 1 | 42 | 11 / 9 / 22 | 0.72 | 6 | 10 | 11/529 = 2% | 9/519 = 2% | 22/515 = 4% |
| 2 | 71 | 12 / 24 / 35 | 0.65 | 24 | 14 | 12/222 = 5% | 24/435 = 6% | 35/457 = 8% |
| 3 | 110 | 16 / 34 / 60 | 0.66 | 34 | 24 | 16/185 = 9% | 34/340 = 10% | 60/372 = 16% |
| 4 | 120 | 20 / 29 / 71 | 0.67 | 36 | 32 | 20/140 = 14% | 29/220 = 13% | 71/263 = 27% |
| 5 | 115 | 13 / 40 / 62 | 0.65 | 36 | 28 | 13/105 = 12% | 40/124 = 32% | 62/140 = 44% |
| 6 | 50 | 11 / 16 / 23 | 0.59 | 20 | 8 | 11/38 = 29% | 16/34 = 47% | 23/50 = 46% |
| 7 | 15 | 2 / 5 / 8 | 0.49 | 8 | 2 | 2/13 | 5/13 | 8/20 = 40% |
| 8 | 7 | 1 / 0 / 6 | 0.52 | 3 | 0 | 1/3 | 0/2 | 6/11 = 55% |

- Reached ante 2 / 3 / 4 / 5 / 6 / 7 / 8 / win: 493 / 422 / 312 / 192 / 77 / 27 / 12 / 5 of 535. So
  P(survive antes 1-3) = 58% is the reference for fitness item 2 of the plan, and mean final ante is 3.9.
- Of 530 losses: 167 (32%) scored under half the target, 245 (46%) 0.5-0.85, 118 (22%) at 0.85+. Most deaths are not
  last-hand bad luck. 54% of deaths are at a boss, 30% at a Big Blind, 16% at a Small Blind.
- The 86 Small-Blind deaths are the cleanest "under-scaled" signal: no boss rule, lowest target of the ante.

### 2.2 Headroom one blind ahead (prospective)

P(lose the next blind) by headroom = previous round's capacity / next blind's need:

| headroom | all antes | ante 1-2 | ante 3-4 | ante 5+ |
|---|---|---|---|---|
| < 0.5 | 62/125 = 50% [41-58] | 4/29 = 14% | 23/48 = 48% | 35/48 = 73% |
| 0.5-0.8 | 162/518 = 31% [27-35] | 23/166 = 14% | 75/220 = 34% | 64/132 = 48% |
| 0.8-1.2 | 169/1009 = 17% [15-19] | 27/462 = 6% | 83/367 = 23% | 59/180 = 33% |
| 1.2-2 | 65/1112 = 6% [5-7] | 18/547 = 3% | 29/444 = 7% | 18/121 = 15% |
| 2-4 | 48/1130 = 4% [3-6] | 22/697 = 3% | 18/369 = 5% | 8/64 = 12% |
| 4+ | 11/321 = 3% [2-6] | 6/241 = 2% | 2/72 = 3% | 3/8 |

- Logistic on 4215 blinds: `logit P(loss) = -3.43 - 1.03*log2(headroom) + 0.76*[boss] + 0.44*ante`
  (SE 0.14, 0.07, 0.11, 0.03; AUC 0.82). Usable as a first shape for the risk term R; the optimizer owns the numbers.
- Reading: every halving of headroom roughly doubles the odds of losing; below 1.2 the loss rate is 17-50%, and the
  same headroom is more dangerous later (ante coefficient), because there is less slack in every other resource.
- Replication: fitted on one half of the seeds and tested on the other (split by hash of the seed), AUC 0.84 and
  0.79, expected vs observed losses 281 vs 252 and 236 vs 265; slope -0.90 and -1.17. Fitted on the October runs and
  tested on the 33 November runs (268 blinds): AUC 0.78, expected 27.6 losses, observed 32.
- Ante-level version (best single hand of the ante vs that ante's boss): best < boss/3 died in the ante 238/248 (96%);
  boss/3 to boss/2: 131/184 (71%); >= boss/2: 161/1638 (10%). Share of runs with best >= boss/2 falls 97%, 91%, 81%,
  64%, 45%, 36% over antes 1-6.
- Growth actually achieved (median best hand, ante to ante) against what the target needs: x2.48 vs x3.33,
  x2.10 vs x3.20, x1.63 vs x2.81, x1.44 vs x2.78, x1.19 vs x2.40, x1.06 vs x1.83. Runs fall behind the curve from the
  first ante and never catch up; the gap opens widest at antes 3-5.

### 2.3 Money at ante entry, with capacity held fixed

P(die in the ante) by money at ante entry and by capacity of the build against that ante's boss:

| ante | capacity | $0-4 | $5-9 | $10-19 | $20+ |
|---|---|---|---|---|---|
| 3 | < 0.5 | 27/48 = 56% | 6/13 | 1/9 | 0/3 |
| 3 | 0.5-1 | 31/74 = 42% | 11/56 = 20% | 9/36 = 25% | 0/11 |
| 3 | 1+ | 13/58 = 22% | 9/43 = 21% | 3/52 = 6% | 0/19 |
| 4 | < 0.5 | 21/28 = 75% | 11/23 = 48% | 2/6 | 0/4 |
| 4 | 0.5-1 | 32/56 = 57% | 17/34 = 50% | 11/43 = 26% | 1/21 = 5% |
| 4 | 1+ | 13/22 = 59% | 9/23 = 39% | 2/28 = 7% | 1/24 = 4% |
| 5 | < 0.5 | 26/32 = 81% | 10/13 | 8/11 | 6/9 |
| 5 | 0.5-1 | 19/23 = 83% | 12/17 = 71% | 10/27 = 37% | 10/19 = 53% |
| 5 | 1+ | 5/12 | 4/6 | 3/10 | 2/13 = 15% |

Joint logistic for P(clear the ante), coefficients in log-odds per 1 SD, +-95%:

| feature at ante entry | ante 3 (n=422) | ante 4 (n=312) | ante 5 (n=192) |
|---|---|---|---|
| log2 capacity | +0.41 +-0.29 | +0.29 +-0.30 | +0.50 +-0.36 |
| log2(1 + money) | **+0.64 +-0.28** | **+0.78 +-0.30** | **+0.58 +-0.35** |
| jokers owned | +0.56 +-0.48 | +0.51 +-0.45 | +0.04 +-0.46 |
| xMult count | +0.07 +-0.27 | +0.36 +-0.28 | +0.51 +-0.35 |
| main-hand level | +0.32 +-0.27 | +0.26 +-0.28 | +0.33 +-0.33 |
| rentals held | +0.02 +-0.26 | -0.04 +-0.27 | +0.09 +-0.34 |

- Money is the largest independent term at every ante, also among builds with capacity >= 1. A build that looks
  strong but enters ante 4 with under $5 died 13/22 times; the same capacity with $10-19 died 2/28.
- Mechanisms consistent with the data (not separable here): money is the option to take the next multiplier on sight
  (section 4.1: 20-52% of xMult offers at ante 1-2 were not affordable when seen), and interest compounds (runs that
  reached ante 4: cumulative interest through ante 3 of $0 / $1-3 / $4+ reached ante 5 in 25/64 = 39%, 53/102 = 52%,
  114/146 = 78%).
- Confound: money also proxies unobserved build quality (hands left over, income jokers). The stratified table and the
  logistic remove the part visible through capacity, jokers and xMult; the rest needs the paired ablation (8.2).
- Joker count matters at antes 3-4 and stops mattering at ante 5 (everyone is full); xMult count takes over there.
- Replication of the money gradient (died in ante 3 or 4, by money at entry, $0-4 / $5-9 / $10+): October runs
  46% / 33% / 12% (n=271, 175, 247); November runs 11/15, 5/17, 1/9; ports 7801-05 41% / 28% / 12%; ports 7806-10
  48% / 32% / 11%; ports 7811-18 58% / 39% / 14%. Same gradient in every player group, including the weakest.

### 2.4 The shop before a risky blind

Each shop is paired with the round just cleared (headroom for the next blind is known when the shop opens) and
with the outcome of the next blind. "Bought scorer" = a scoring joker from the shop or a pack; "spent" = $3+ on
anything else; "broke" = entered the shop with under $4.

| next blind in | headroom | bought scorer | spent, no scorer | saved | broke |
|---|---|---|---|---|---|
| ante 3-4 | < 0.8 | 22/124 = 18% | 27/62 = 44% | 7/15 | 42/67 = 63% |
| ante 3-4 | 0.8-1.2 | 20/159 = 13% | 27/102 = 26% | 6/32 = 19% | 30/74 = 41% |
| ante 3-4 | 1.2+ | 12/396 = 3% | 16/270 = 6% | 9/132 = 7% | 12/87 = 14% |
| ante 5+ | < 0.8 | 26/62 = 42% | 35/70 = 50% | 6/12 | 32/36 = 89% |
| ante 5+ | 0.8-1.2 | 10/51 = 20% | 31/80 = 39% | 5/20 | 13/29 = 45% |
| ante 5+ | 1.2+ | 7/41 = 17% | 16/116 = 14% | 1/20 | 5/16 |

(cells = lost the next blind)

- With the offer held fixed (headroom < 1.2, an affordable scoring joker in the first view, a free slot): runs that
  took it lost the next blind 26/177 = 15% at ante 3-4 against 32/102 = 31% for runs that left it; ante 1-2: 8/237 =
  3% vs 14/158 = 9%; ante 5+: 12/30 vs 14/26. Residual confound: takers may have been offered better jokers.
- Rerolling in the same situation (headroom < 1.2, $4+): lost 39/159 = 25% vs 70/335 = 21% without a reroll at ante
  3-4, 51/139 vs 62/156 at ante 5+, 11/70 = 16% vs 33/529 = 6% at ante 1-2. No sign that rerolls rescue a weak build.
- The worst cell at every ante is low headroom with no money: the build is short and nothing can be done about it.
  That is the mechanism behind 2.3 that the data supports most directly: money matters as the ability to convert
  when headroom drops, and it only pays if it is then spent on a scorer rather than on rerolls, packs or levels.
- For the policy: below `h_safe`, an affordable scoring joker with a free slot is a buy regardless of the cash floor;
  above it, saving and buying a scorer are equivalent for the next blind (3-7%), so the floor decides.

## 3. Early economy (antes 1-3)

### 3.1 Cash flow

Mean $ per run that reached the ante. `cash-out` is the whole round payout (blind, hands left, interest, jokers);
rent is charged before it.

| ante | n | cash-out | of which interest | rent | jokers | packs | (Buffoon / Celestial / Arcana) | rerolls | rounds with interest |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 535 | 12.4 | 0.2 | 1.5 | 2.8 | 3.5 | 3.2 / 0.2 / 0.0 | 0.2 | 113/1521 = 7% |
| 2 | 493 | 12.5 | 1.1 | 3.0 | 4.2 | 2.6 | 1.3 / 1.0 / 0.2 | 2.0 | 414/1043 = 40% |
| 3 | 422 | 11.9 | 1.9 | 3.2 | 4.5 | 4.7 | 1.5 / 1.9 / 1.1 | 2.6 | 404/787 = 51% |
| 4 | 312 | 10.2 | 2.5 | 3.2 | 3.5 | 5.7 | 1.3 / 2.1 / 1.7 | 5.0 | 308/503 = 61% |
| 5 | 192 | 7.4 | 2.5 | 2.7 | 3.0 | 6.7 | 1.0 / 2.8 / 1.8 | 7.5 | 170/254 = 67% |

- Income is flat at about $12 per ante through ante 3 and then falls (fewer hands left, skipped blinds), while the
  target triples each ante. All spending over all runs ($28.9k): packs 31%, jokers 26%, rerolls 21%, rent 19%,
  vouchers 2%, planets 2%. Rent alone equals 23% of all cash-out income ($5406 of $23072).
- Money at ante entry, p25 / median / p75: ante 2 $2/4/7 (7% hold $10+), ante 3 $2/5/11 (31%), ante 4 $3/8/15 (40%),
  ante 5 $3/8/18 (46%). Half the runs enter ante 3 unable to pay for a $6-8 joker.
- From ante 4, rerolls ($5.0-7.5 per ante) cost more than jokers ($3.0-3.5). Section 4.1 prices what a reroll buys.
- Cash-out per cleared blind (mean, antes 1-5): Small $1.1-2.9 (it pays $0 at Gold: hands left and interest only),
  Big $5.3-6.6, boss $6.7-8.6. Hands left over per cleared round: 1.1-1.3 at antes 1-3, 0.7 at ante 5. A shop
  budget forecast for the policy: about $1-3 arrives after a Small, $6 after a Big, $8 after a boss.

### 3.2 The first scorer

| state | lost that blind |
|---|---|
| ante-1 Big selected with 0 scorers | 8/79 = 10% [5-19] |
| ante-1 Big selected with 1+ scorers | 1/440 = 0.2% |
| ante-1 boss with 0 / 1 / 2+ scorers | 3/25 = 12%, 14/258 = 5%, 5/232 = 2% |

| scorers at ante-2 entry | n | died in ante 2 | reached ante 5 | mean final ante |
|---|---|---|---|---|
| 0 | 10 | 8 (80%) | 2 | 2.6 |
| 1 | 92 | 27 (29%) | 25 (27%) | 3.5 |
| 2 | 249 | 28 (11%) | 98 (39%) | 4.2 |
| 3 | 105 | 6 (6%) | 45 (43%) | 4.3 |
| 4+ | 37 | 2 (5%) | 22 (59%) | 4.8 |

First shop of the run ($5 median in hand; 522 runs):

| first-shop purchase | n | 0 scorers at the next blind | died by ante 2 | mean final ante |
|---|---|---|---|---|
| shop joker only | 134 | 3 (2%) | 20 (15%) | 4.26 |
| Buffoon pack only | 344 | 67 (19%) | 75 (22%) | 3.83 |
| both | 44 | 7 (16%) | 5 (11%) | 3.98 |

- A Buffoon pack was offered in the first shop of every run (522/522) and 388 runs opened one. 90% of ante-1 Buffoon
  packs contained a scorer, yet 19% of pack-only openers still faced the next blind without one (non-scoring pick or
  skip: 83 of 411 ante-1 picks were economy/utility jokers).
- An affordable scoring joker was in the first view of 64% of ante-1 shops; a sticker-free one in only 20%. 68% of all
  shop jokers carry a sticker (rental on 29-31% at every ante), so "wait for a clean one" is not a plan at ante 1.
- Confound: runs that bought the shop joker had one worth buying (selection on the offer), so the 15% vs 22% gap is an
  upper bound on the effect of the choice. The 0-scorer rates are mechanical and not confounded.
- Example (jokerless): seed `5JW3YDEY` died at the ante-1 boss with 171/600.

### 3.3 Skipping

Died in the ante, skipped vs played (runs that reached the ante):

| blind | skip | play |
|---|---|---|
| ante 2 Small | 33/271 = 12% | 38/222 = 17% |
| ante 3 Small | 56/237 = 24% | 54/185 = 29% |
| ante 4 Small | 56/172 = 33% | 64/140 = 46% |
| ante 5 Small | 50/88 = 57% | 65/104 = 62% |
| ante 2-4 Big | 13%, 26%, 39% | 12%, 23%, 33% |

- Small Blind pays $0 at Gold, so a Small skip gives up one shop view and the hands-left dollars for a tag. No harm is
  visible for Small skips at antes 2-5, a weak sign of harm for Big skips (which pay). Stronger builds skip more, so
  this is not evidence that skipping helps.
- Tags with the worst same-ante death rates after a skip at ante 2+: D6 13/22, Meteor 22/49, Garbage 13/31, Voucher
  8/20, Juggle 13/35, Polychrome 14/38. Best: Foil 6/30, Economy 11/51, Rare 19/83, Ethereal 11/47. All intervals
  overlap the pooled rate of about 30%; treat as a prior for a per-tag value table, not as a finding.
- Ante 1: only 6 Small skips (2 died in ante 1). No basis for a rule beyond section 3.2 (a skip delays the first scorer).

### 3.4 Rentals

- 335 of 1556 jokers acquired at ante 1-2 were rentals (22%), 297 of them not xMults. Rent is 19% of spending.
- But with scorer count held fixed, rentals held at ante entry do not predict clearing the ante (logistic: 0.02,
  -0.04, 0.09, all inside +-0.3). At ante 3 with 2 or fewer scorers, holding a rental went with *better* survival
  (15/30 vs 11/38): a rented scorer beats no scorer.
- So the cost is real ($3 a round) and belongs in the economy term as a price; the data does not support a hard bar.
- Same for the other stickers: with capacity, money and scorer count in the model, the number of perishable, eternal
  or rental jokers at ante 3, 4, 5 entry has no detectable coefficient (all within +-0.2 per joker, 95% half-width
  0.3-0.4). Bounds for `eternal_penalty`, `perish_factor` and `rent_horizon` should include "no penalty".

### 3.5 Save or fill at the ante 2-3 boundary

Scoring jokers and money at ante-3 entry vs reaching ante 5 (n=422):

| scorers | $0-4 | $5-9 | $10+ |
|---|---|---|---|
| <= 2 | 7/43 = 16% | 4/20 = 20% | 4/11 = 36% |
| 3 | 13/48 = 27% | 14/31 = 45% | 29/39 = 74% |
| 4 | 19/55 = 35% | 12/32 = 38% | 29/37 = 78% |
| 5+ | 11/34 = 32% | 15/29 = 52% | 35/43 = 81% |

At ante-2 entry vs reaching ante 4 (n=493): 1 scorer 38% / 51% / 3 of 3; 2 scorers 57% / 71% / 85% (n=117, 105,
27); 3+ scorers 69% / 74% / 5 of 5.

- The first three scorers come before money: with 2 or fewer at ante 3, cash did little (16%, 20%, 4 of 11). After
  the third, each further scorer bought down to $0-4 added nothing visible (27%, 35%, 32%), while $10+ in hand with
  only three scorers reached ante 5 in 74%.
- So the observed order is: scorers to 3, then bank to $10, then fill. This is the opposite of "fill 6 slots by ante
  4" taken literally; section 5's fill effect and this one have to be traded off by the optimizer (8.2 x 8.4).
- An income joker in the row at ante-3 entry: with 3 or fewer scorers 21/36 = 58% reached ante 5 vs 50/156 = 32%
  without one; with 4+ scorers 29/48 = 60% vs 92/182 = 51%. Small cells; consistent with money being causal.
- Confound: a strong draw both wins rounds in one hand (+$2 a round) and needs fewer purchases. The money gap between
  cells is far larger than hands-left income can explain (about $1.2 a round on average), but not excluded.

## 4. Scaling

### 4.1 What a multiplier costs to find

| ante | shops | first view shows an xMult joker | reroll views showing one | $ rerolls / xMult view | xMult affordable at sight | bought |
|---|---|---|---|---|---|---|
| 1 | 1028 | 139 = 14% | 0/22 | - | 70/147 = 48% | 23/147 = 16% |
| 2 | 1114 | 171 = 15% | 36/216 = 17% | $27 | 174/218 = 80% | 76 = 35% |
| 3 | 897 | 155 = 17% | 30/237 = 13% | $37 | 149/191 = 78% | 81 = 42% |
| 4 | 623 | 86 = 14% | 49/324 = 15% | $32 | 127/140 = 91% | 68 = 49% |
| 5 | 368 | 45 = 12% | 39/270 = 14% | $37 | 77/86 = 90% | 30 = 35% |

- An xMult joker is in about 1 view in 7 at every ante, rerolled or not. Rerolling for one costs $27-37 per sighting;
  a Buffoon pack costs about $20 per sighting (contained one in 80/429 at ante 1, 66/270 at ante 2-3, 35/152 later;
  $1730, $1282, $722 spent) but needs a free slot.
- 52% of ante-1 sightings and 20-22% of ante 2-3 sightings were unaffordable when seen. Among affordable sightings
  with a free slot the purchase rate was 58% (reliable), 28% (growing), 39% (conditional): passed more often than
  taken. With a full row the rates are the same (52%, 33%, 32%), so a full row was not what blocked the buy.

### 4.2 What separated fast from slow growth

Pairs of consecutive antes (3->4, 4->5, 5->6) where the best hand grew x2.8+ ("fast", n=99) or under x1.5 ("slow",
n=290); change in the build between the two ante entries:

| | xMult jokers | jokers | main-hand level | all levels | growing-xMult value |
|---|---|---|---|---|---|
| fast | +0.43 | +0.68 | +0.36 | +1.11 | +0.19 |
| slow | +0.18 | +0.33 | +0.36 | +1.16 | +0.06 |

- Levels were bought equally by both groups; multipliers and extra jokers were not. Main-hand level at ante entry
  barely separates outcomes: ante 4 cleared 61% at L1, 61% at L2, 51% at L3, 74% at L4 (n=157, 80, 43, 23).
- Price paid: Celestial packs at ante 2+ cost $2822 for 236 main-hand planets taken, $12 per level (the main-hand
  planet was in the pack 282/662 = 43% of the time). One level of Pair adds +15 chips and +1 mult.
- P(clear the ante) by xMult count at entry: ante 4: 50%, 65%, 80% for 0, 1, 2 (n=124, 120, 59); ante 5: 18%, 39%,
  54%, 64% for 0, 1, 2, 3+ (n=44, 80, 54, 14); ante 6: 0/5, 27%, 45%, 45%.
- Held at the entry of ante 5, 6 or 7 (baseline clear rate 116/296 = 39%): Brainstorm 19/27 = 70%, Throwback 15/22 =
  68%, Blueprint 26/40 = 65%, Hologram 12/19, Card Sharp 18/31 = 58%, The Duo 15/28; at or below baseline:
  Photograph 19/42, Acrobat 18/38, Ramen 16/37, Stencil 9/23, Blackboard 5/16, The Trio 4/12. Small cells, and
  good players may simply keep the copy jokers; use as a prior for the S term, not as weights.

### 4.3 The five wins

| seed | xMult engine at ante 8 | main hand, level at ante 8 | money at ante 4 / 5 entry |
|---|---|---|---|
| 2WEJC1IS | Blueprint + Brainstorm + Throwback x4.25 | Pair L1 | $81 / $86 |
| 7RFNYICY | Card Sharp + Supernova + Bull | Pair L3 | $46 / $54 |
| 9IIGB2FF | Obelisk x2.8 + Throwback x3.75 | Pair L2 (High Card for Obelisk) | $14 / $37 |
| IFYMR9UX | Acrobat + Photograph + Blueprint + Brainstorm | Pair L1 (High Card most played) | $37 / $95 |
| VSESQM2I | Bloodstone + Photograph + Throwback x3.25 + Blueprint | Two Pair L5 | $14 / $9 |

- Four wins had 2+ multiplicative jokers by ante 5; `7RFNYICY` won on one (Card Sharp) with Burglar, Bull and
  Supernova. Four had main level 1-3 at ante 8. Three used Throwback (grows x0.25 per skipped blind): a skip-fed
  xMult turns the "free" Small skips of section 3.3 into scaling.
- Four of five held $37+ at ante-5 entry; two of those carried an income or money-scaled joker (Golden Joker, Bull).
- n=5: a description of what winning looked like, not a recipe.

### 4.4 Main-hand family (overturns the earlier bar)

Main hand at ante-3 entry vs reaching ante 5: pair-family 150/326 = 46%, Straight 18/39 = 46%, Flush 18/44 = 41%,
High Card/none 6/13. The "0 of 6 Flush/Straight mains reached ante 4" of the 46-run snapshot does not hold at n=422.
Keep main hand dynamic (argmax of estimate x frequency), as the plan already says; no family bar.

## 5. Slots ("five-slot" failure modes)

Black Deck has 6 joker slots (5 base + 1). I read "five-slot" as: playing with 5 or fewer jokers, i.e. a slot left
open. If the policy's state code falls back to 5 slots when `joker_slots` is missing (`shop_sim.py` uses
`state.get("joker_slots") or 5`), that would produce the same failure mechanically: read `obs.joker_slots`.

| ante entry | n | mean jokers | a slot open | cleared the ante with <=3 / 4 / 5 / 6 jokers |
|---|---|---|---|---|
| 2 | 493 | 2.45 | 99% | |
| 3 | 422 | 4.18 | 79% | 71/136 = 52% / 91/114 = 80% / 65/81 = 80% / 85/91 = 93% |
| 4 | 312 | 5.25 | 44% | 7/28 = 25% / 19/42 = 45% / 35/65 = 54% / 131/177 = 74% |
| 5 | 192 | 5.76 | 21% | 1/5 / 3/9 / 6/24 = 25% / 67/154 = 44% |
| 6 | 77 | 5.78 | 18% | 0/2 / 1/4 / 0/7 / 26/64 = 41% |

State at the fatal blind:

| died in ante | n | free slot | 2+ free | free slot and $4+ | 0 xMult | economy/utility jokers per row |
|---|---|---|---|---|---|---|
| 2 | 71 | 100% | 100% | 46% | 68% | 0.25 |
| 3 | 110 | 92% | 80% | 30% | 65% | 0.44 |
| 4 | 120 | 62% | 36% | 16% | 52% | 0.54 |
| 5 | 115 | 31% | 15% | 13% | 30% | 0.58 |
| 6 | 50 | 26% | 10% | 8% | 12% | 0.58 |

- **Empty slots (antes 2-4).** Four in five runs that died in ante 3 had two or more empty slots. In the last shop
  before the fatal blind, 80 of 517 runs (15%) left an affordable scoring joker on the shelf with a free slot, 21 of
  them an xMult; 161 (31%) left the shop holding $5+. The joint logistic gives joker count +0.5 per SD at antes 3-4
  with money and capacity held fixed.
- **The sixth slot.** At ante-4 entry, 5 jokers cleared 54% and 6 cleared 74%; at ante 5, 25% vs 44%; at ante 6, 0/7
  vs 41%. Part of this is strength (strong runs fill up), but the direction is the same in the logistic at antes 3-4.
- **Full but flat (ante 5+).** Full row at ante-5 entry: 0 xMult cleared 8/39 = 21%, 1: 26/57 = 46%, 2: 24/44 = 55%,
  3+: 8/12. Rows hold about 0.5 economy/utility jokers and 2.0-2.5 flat +mult jokers on average; the flat +mult count
  falls from 2.5 to 1.6 between ante 4 and ante 7 among survivors while xMult rises from 0.8 to 2.2. Survivors
  replace; runs that died in ante 3 / 4 / 5 / 6 had sold 0.8 / 1.5 / 3.0 / 4.3 jokers (longer runs see more shops,
  so this is weak on its own).
- **Why the slot was open.** Runs that entered ante 3 / 4 / 5 with a free slot (n=332 / 138 / 40) had left their
  previous shop with a median $4 / $3 / $5; 36% / 36% / 50% of them left an affordable scoring joker on the shelf
  (118, 50, 20 runs), and about half of those passed jokers were rental-only offers (62 of 118, 21 of 50). A
  sticker-free scorer was passed in only 28 / 15 / 4 runs. So an open slot is two thirds no money and one third a
  passed stickered joker; with 3.4 (stickers do not predict failure) the second part is avoidable.
- **Sticker lock.** Eternal non-scorers are rare (0.09-0.19 per row); not a main cause.
- Examples: `16N52CRZ` reached ante 6 and scored 27k of 120k on a full row; near-misses with an open slot and money:
  see 6.2.

## 6. Bosses and tactics

### 6.1 Boss-specific losses

Loss rate by boss, against the loss count expected from the antes at which each boss was faced (so late-only bosses
are not penalised), and how often a build that "looked safe" (headroom >= 1.2 from the previous round) still lost:

| boss | lost / faced | observed / expected | median headroom before a loss | lost although headroom >= 1.2 |
|---|---|---|---|---|
| The Wall (4x base) | 22/63 = 35% [24-47] | 1.88 | 0.58 | 1/19 |
| The Water (0 discards) | 19/57 = 33% [22-46] | 1.72 | 0.88 | 6/34 = 18% |
| The Wheel (1 in 7 face down) | 18/73 = 25% | 1.36 | 0.95 | 7/44 = 16% |
| The Arm (level -1 per play) | 15/63 = 24% | 1.32 | 0.76 | 1/35 |
| The Plant (face cards debuffed) | 13/32 = 41% [26-58] | 1.25 | 1.28 | 7/14 = 50% |
| The Fish | 13/59 = 22% | 1.21 | 0.82 | 0/34 |
| The Needle (1 hand) | 10/59 = 17% | 0.93 | 1.81 | 8/55 = 15% |
| The House | 15/68 = 22% | 1.06 | 0.90 | 4/45 = 9% |
| The Mouth | 13/69 = 19% | 0.95 | 0.79 | 3/40 |
| The Eye | 10/50 = 20% | 0.78 | 0.89 | 1/29 |
| suit bosses (Club, Goad, Window, Head) | 45/507 = 9% | 0.75-0.84 | 0.88-1.20 | 19/385 = 5% |
| Psychic, Manacle, Flint, Tooth | 37/374 = 10% | 0.54-0.72 | | 9/256 = 4% |

Showdown bosses (ante 8): 6/11 lost (Amber Acorn 2/2, Verdant Leaf 1/1, Crimson Heart 3/5, Cerulean Bell 0/3).

- Two different failure types:
  1. **Arithmetic the build could not meet, known two shops earlier** (Wall, Arm, Fish, Mouth, Eye, House): losses
     came from builds already under headroom 1; almost none "looked safe". The boss is visible in
     `obs.blind_select.choices.Boss` from the first decision of the ante. The Wall's target is double a normal boss.
  2. **Rule changes that a generic estimate misses** (Plant, Needle, Water, Wheel): 15-50% of safe-looking builds lost.
     Needle: one hand, so the three-hand sum is the wrong quantity (8 of 10 Needle losses had headroom >= 1.2).
     Water: no discards, so hand quality drops. Plant: face-card engines switch off. Wheel: cards hidden.
- Examples: Wall `17B87T9F` ante 5, 39.8k of 100k; Water `3TY3A58A` ante 2, 1688 of 2000; Needle `4EP3BAN9` ante 6,
  53.0k of 60k in its one hand; Plant `2798TTIY` ante 4, 8.9k of 18k.
- Confound: boss x ante cells are small (3-135 faced); only Wall, Water and Plant have intervals clear of the pooled
  rate for their ante mix.

### 6.2 In-round play

- 48 of 511 deaths (The Water excluded) ended with discards unused; 22 used none. 14 of the 48 had reached 70%+ of the
  target (`35N2BV9W` ante 5 Big 30.7k/37.5k with 2 discards left; `7FVPDIEW` ante 4 Small 6.9k/9.0k with 2 left).
- Hands inside a round are very uneven: in 914 three-hand rounds at ante 3+, the best hand was a median 3.0x the worst
  (p75 8.6x). A High Card was played in 220 of 511 fatal rounds; the last hand was under half the earlier average in
  128. A per-hand greedy score throws away the round: the quantity to maximise is P(round total >= need).
- 118 near-miss deaths (>= 85% of the target): 53 (45%) held $5+ when the blind was selected, 24 (20%) held $10+, and
  66 (56%) had a free joker slot. Money and slots that existed were not converted before a blind lost by under 15%.

## 7. Proposed features (for the engineer)

All read from the public observation. Thresholds are placeholders with suggested bounds; the optimizer sets them.

| feature | definition | used by | params (bounds) |
|---|---|---|---|
| `headroom_next` | policy's estimated round total for the blind on deck / its `chips` in `blind_select.choices` | R; every shop and skip decision | `h_safe` (1.0-2.5), slope of R in log2 headroom (0.5-2) |
| `headroom_boss` | same estimate under the boss rule (hands, discards, debuffs, hand-type limits) / boss chips; computed from the ante's first decision | R at all three shops of the ante | weight of boss vs next blind (0-1) |
| `headroom_next_ante` | estimate / (2 x base of ante+1) | S: "leave the last shop of the ante at boss/3 of the next one" | `h_next` (0.3-1.0) |
| `bank`, `interest_tier` | `money`, `min(money // 5, cap)`; `xm_shortfall = max(0, xm_price - money)` with `xm_price` about 8 | E | `floor(ante)` (0-25), `xm_price` (6-10) |
| `scorers` | owned jokers with nonzero marginal estimate on the main hand | bar: with 0 scorers buy the best affordable scorer before anything else; with 1 at ante 2, weight G up | `min_scorers(ante)` (1-3) |
| `slot_deficit` | `max(0, target_fill(ante) - len(jokers))`, slots from `obs.joker_slots` | U bonus for any positive-G joker while deficit > 0 and headroom < `h_safe` | `target_fill` at ante 2, 3, 4 (2-6 each) |
| `weakest_slot` | min over owned sellable jokers of marginal estimate (with vs without) + sell value | replacement when the row is full: buy if U(new) - U(weakest) > margin | `replace_margin` (0-0.5 in log est) |
| `xm_count`, `flat_count` | active multiplicative jokers; flat +mult/+chips jokers | S; from ante 4 a full row with `xm_count` 0 raises the weight of any xMult and of Buffoon packs | `xm_target(ante)` (0-3) |
| `rent_cost` | 3 x expected rounds held (to the next planned replacement, max rounds left in run) | E as a price, not a bar | `rent_horizon` (1-8) |
| `reroll_ev` | P(target class in a view) x value - cost; P about 0.14 for any xMult, per ante table 4.1 | reroll | `reroll_bank_min` (5-30) |
| `p_clear` | Monte Carlo P(round total >= need) for a candidate play/discard line | in-round search objective instead of expected hand score | samples (8-64) |
| `skip_value` | tag value table - (expected cash-out of the blind + value of one shop view); + growth of a held Throwback | skip | per-tag values (0-15 $-equivalents) |

Structural rules I would hard-code (not tune), each backed by a near-deterministic number above:

1. Never select the ante-1 Big Blind with 0 scorers if any scorer is affordable in the shop (10% vs 0.2%).
2. Use every discard before the last hand when the round is not yet won and `p_clear` rises (9% of deaths left
   discards unused).
3. Evaluate The Needle on the single best hand and The Water with zero discards (section 6.1).
4. Read `joker_slots` from the observation; never assume 5.

## 8. Proposed ablations (for the scientist)

Paired seeds, champion vs one change, fitness items 1-3 of the plan. Ordered by expected effect per unit of work.

| # | ablation | arms | observational prior | what would falsify it |
|---|---|---|---|---|
| 8.1 | Risk term | R off / R from `headroom_next` / R from next + boss | 2.2: loss rate 6% -> 17-50% below headroom 1.2 | no gain in blinds cleared when shop choices see headroom |
| 8.2 | Cash floor from ante 2 | $0 / $5 / $10, waived when headroom < `h_safe` | 2.3: ante-4 deaths 62% vs 19% at $0-4 vs $10-19 | floor arms not better in P(survive ante 3) and mean ante: then money was only a proxy for strength |
| 8.3 | First-shop order | scorer first / Buffoon pack first / utility decides | 3.2: 2% vs 19% without a scorer at the next blind | no difference in ante 1-2 deaths |
| 8.4 | Slot fill curve | no bonus / `target_fill` 3, 5, 6 at ante 2, 3, 4 | 5: ante-3 deaths 80% with 2+ free slots | filling with flat jokers costs the bank more than it saves (interaction with 8.2: run both crossed, 2x2) |
| 8.5 | Boss-aware estimate | generic / Needle + Water + Wall rules / all boss rules | 6.1 | boss loss rate unchanged for those bosses (needs about 60 boss encounters each: pool antes) |
| 8.6 | Celestial packs | utility decides / barred before ante 4 | 4.2: $12 per level, levels equal in fast and slow growers | barred arm loses mean ante |
| 8.7 | Rentals | hard bar / priced by `rent_cost` / ignored | 3.4 | bar arm better: then the null in 3.4 was confounding |
| 8.8 | In-round objective | max expected hand score / max `p_clear` | 6.2 | no change in near-miss deaths (share of losses at >= 85%) |
| 8.9 | Skip policy | never / tag table / tag table + Throwback bonus | 3.3, 4.3 | never-skip arm not worse |

8.2 x 8.4 is the one interaction worth a factorial: "save" and "fill" pull on the same dollars, and the telemetry
cannot say which wins at a given headroom.

## 9. Live play tonight

Read-only: `extract.py --live` re-reads the newest date directory of the shared data (player files only; replays
dropped), `live.py` scores every blind with the 2.2 logistic *before* looking at its outcome. Players tonight are a
different population from the historical set (other models), so this is an out-of-sample check of the features, not
more of the same data.

### Window 1 (23:57 CST): 9 games, 2 finished, 65 blinds scored

| headroom before the blind | blinds | lost | expected by the 2.2 logistic |
|---|---|---|---|
| < 0.8 | 6 | 2 | 1.0 |
| 0.8-1.2 | 8 | 0 | 1.3 |
| 1.2-2 | 12 | 0 | 1.1 |
| 2+ | 39 | 0 | 1.0 |

- Both deaths so far came from the lowest headroom bucket, and both match a named mode:
  - `SRQQY7L2` died at the ante-3 Small Blind (2671/3200) with 4 of 6 slots filled and $6 unspent: open slots plus
    money not converted (section 5, 6.2). Headroom before the blind was 0.68.
  - `1GE5ITMC` died at the ante-5 Big Blind (26.4k/37.5k) on a full row with 0 xMult (Even Steven, Raised Fist,
    Abstract, Mystic Summit, Blue Joker, Riff-raff): "full but flat" (section 5). Headroom 0.79.
- Still alive at this window: `AC5PW66A` (ante 6, $52, Card Sharp + Blackboard) cleared two bosses at headroom
  0.84 and 1.20 by one big final hand each (20.0k/18k in one hand; 53k of 61k in the second hand): uneven hands, as
  in 6.2. `GEKTYK1C` enters the ante-3 boss on a full row with 0 xMult and $1.

### Window 2 (00:03 CST): 10 games, 2 finished, 80 blinds scored

| headroom before the blind | blinds | lost | expected |
|---|---|---|---|
| < 0.8 | 8 | 2 | 1.8 |
| 0.8-1.2 | 15 | 0 | 2.4 |
| 1.2-2 | 16 | 0 | 1.5 |
| 2+ | 41 | 0 | 1.1 |

- No new deaths. Six blinds were cleared from headroom under 1 (`9IFGATM2` beat The Eye at ante 4 from 0.54 while
  $18 in Credit Card debt; `5X41GIHX` beat ante-5 Big and boss from 0.88 and 0.90 after adding Ramen x1.96 to
  Throwback). Tonight's players are converting low headroom better than the historical average so far (2 losses
  against 6.7 expected); the capacity proxy also under-states a build right after a purchase, which is the
  intended effect of buying at low headroom (2.4).

## 10. Notes on the v0 policy (read from `ENGINEERING.md` and `policy.py`, not edited)

- Reference rates for the bench: recorded players cleared the jokerless ante-1 Small Blind
  518/529 = 98% [96-99] (1 / 2 / 3 hands used: 154 / 280 / 84; median total 336), the ante-1 Big 510/519 and the
  ante-1 boss 493/515; 92% reached ante 2, 79% ante 3, 58% ante 4. With no joker at all, the Big was still cleared
  14/19. E1 (legacy `strategy.py`) loses 419/1000 at the first Small Blind, so the first-order gap is in-round play
  on a bare deck, before any shop parameter matters. Suggested gate before tuning shop weights: P(clear ante-1
  Small) >= 0.95 on `B` seeds.
- `_ctx` measures headroom against this ante's boss at every decision. The data says the *next* blind's headroom is
  what predicts the next loss (2.2), and 46% of deaths are at Small or Big blinds. Suggest `min` or a weighted mix of
  next-blind and boss headroom (feature `headroom_next` in section 7); the weight is a tunable.
- Reserve term: `reserve_base + reserve_per_ante * (ante - 2)` matches 2.3. Table 3.5 suggests one structural
  addition: the reserve should not bind while `scorers < 3` (bound for a `reserve_min_scorers` param: 1-4).
- `w_fill` applies while `fill_gap > 0` and headroom < `h_safe`: consistent with section 5. Table 3.5 counts scorers,
  not jokers; a fill target in scorers at ante 2-3 would match the evidence more closely.
- Skips: `TAG_NOW` only. Nothing in the data argues against that at antes 2-5 (3.3). A held Throwback changes the
  sign (4.3); a one-line bonus per skip while Throwback is owned would capture it.
- The Water: if `deck_best_est` already deals a hand without discards, every non-Water blind is under-estimated by
  the same factor and `cap_eff` absorbs it; then Water needs its own (lower) efficiency rather than none.

## 11. Headless policy v0 deaths, read against the reference (preliminary)

Source: `results/policy-v0-default-B0.jsonl` (scientist's bench, default params, first 29 of 100 `B` seeds at
00:03 CST) through `research/bot_deaths.py`, plus three `smoke --trace` replays of losing `B` seeds (one process,
no pool; `B` is the baseline role, nothing held out or reserved for promotion was touched). n=29 is small: these
are leads for the engineer, ordered by how directly a trace shows them.

| | v0 (29 runs) | recorded players (535) |
|---|---|---|
| reach ante 2 / 3 / 4 / 5 | 66% / 52% / 34% / 3% | 92% / 79% / 58% / 36% |
| died in ante 1 | 10 (34%), 7 of them with 0 scorers | 8% |
| died holding $10+ | 8 of 29 (ante-4 deaths: median $15) | 49/345 = 14% of ante 3-5 deaths |
| lost to The Manacle | 5 of 14 boss deaths | 9/117 faced = 8%, the easiest tier (6.1) |

1. **Income joker bought before the first scorer.** `HRBVZ7B1` and `HRBB41WE` died at the ante-1 Big Blind (384 and
   436 of 450) owning only Golden Joker; `HRBZ44NL` at the ante-1 boss owning only Delayed Gratification. Trace
   `HRBJZA38`, ante-1 shop, headroom 0.81, $8: Mail-In Rebate (U 3.2, econ 6.0) bought, Crazy Joker left at -14.9
   (g 0.00 with the main hand still "undecided"; the size of the penalty looks like a rental at `rent_horizon` 5,
   which the trace does not print). Reference: first joker acquired = scorer: 17/450 = 4% died
   in ante 1, 16% by ante 2; = income joker: 5/21 = 24% and 10/21 = 48%; = utility joker: 4/47 and 13/47 = 28%.
   Proposed bar: econ value counts for 0 while `scorers` < `min_scorers` (bounds 1-3), and a hand-gated +mult/+chips
   joker gets a nonzero gain while the main hand is undecided (estimate it on the best hand of its own type).
2. **The reserve blocks the third scorer, then the next ante arrives.** Trace `HRB9J384`: ante 2, two jokers,
   headroom 1.28 against the ante-2 boss, $9: Wrathful Joker scored -0.5, Banner -7.7 (g 0.00), Buffoon pack 1.0
   (= threshold, not bought). First ante-3 shop: headroom 0.31, $13, four empty slots, no joker on offer, no reroll
   (`reroll_floor_base` 20). Died at the ante-3 Small Blind 2888/3200 holding $13. Reference: 3.5 (scorers to 3
   before any reserve) and 2.4 (below headroom 1.2 an affordable scorer is a buy). Two structural changes:
   - `deficit` should look one ante ahead: the target triples per ante (2.2), so headroom 1.28 against this
     ante's boss is 0.4 against the next. Use `min(headroom_boss, headroom_next_ante / h_next)` in the shops of the
     second half of an ante.
   - A fill reroll: when headroom < 1, two or more slots are empty and nothing in view is a scorer or a Buffoon
     pack. In the recorded shops a reroll view held an affordable scoring joker 55% / 66% / 69% of the time at ante
     1-2 / 3-4 / 5+ (238, 561, 417 views) for $4.6-5.4, so about $8 per affordable scorer seen. That is a different
     trade from rerolling for an xMult ($27-37 per sighting, 4.1). A Buffoon pack is guaranteed only in the first
     shop of a run and appears in 15-17% of shops from ante 2, so "wait for a pack" is not available.
3. **The Manacle.** 5 of v0's 14 boss deaths, three of them in ante 1 at 166, 271 and 482 of 600, one at ante 4 at
   462 of 18000. Recorded players lost 3 of 54 ante-1 Manacles. Trace `HRBJZA38`: two 4-card discards, then plays
   scoring 30, 16 and about 120. Worth a unit test of the round solver with `hand_size` 7.
4. **The round solver throws away made hands** (`research/trace_round.py <seed>` prints the visible hand per decision):
   - `HRBSBJJR`, first Small Blind, 0/300, 3 hands, 0 discards, hand `Ks Kh Qd Th Tc 9s 8c 5d`: plays `Qd 8c 5d`
     (15 points) holding Two Pair K-T (about 120). Next hand `Ks Kh Qh Th Tc 9s 8d 2d`: plays `9s 8d 2d` (14).
     Last hand: Two Pair K-Q. Total 149/300. Three Two Pairs of that size are 360.
   - `HRBJZA38`, The Manacle, 0/600, hand `Ac 6h 6c 5s 5h 5d 2h`: discards `Ac 6h 6c 2h`, breaking a made Full
     House (about 270 with nothing else); then plays of 30, 16, 120. Total 166/600.
   - `HRBIFBDX`, first Small Blind, hand `Ah Jd 9h 8s 6d 5d 4s 4c` with both discards unused: plays the pair of 4s
     (36) first, then discards twice. Total 148/300.
   The rollout seems to value "dig for one clearing hand" over banking a scoring hand now, and its continuation
   after a play looks pessimistic. Reference from the recorded rounds: a round containing a throwaway play (under
   8% of the target) was lost 28/129 = 22% at ante 1, 49/97 = 51% at ante 2, 113/210 = 54% at ante 3-4, against
   1%, 2% and 9% for rounds without one (n=1434, 1017, 1310); on the jokerless first Small Blind the first play
   scored a median 276 and 100+ in 86% of rounds; rounds that used 0 or 1 discards were never lost (0/364), rounds
   that used both were lost 11/165. Structural checks worth
   having as tests: never play a hand scoring under 8% of the target while a play of 3x that score is available
   unless P(clear) strictly rises; never discard cards of a made Full House or better when it covers a third of
   the target; with discards left and the best play under a third of the target, discard before playing.
5. **Junk plays cost the dense fitness too.** `HRBIFBDX` and `HRBSBJJR` both ended at 0.49 of the first target.
   Recorded players' 10th percentile total on the jokerless Small is 304. When no line clears, fall back to
   expected total score (the policy does this for p_survive = 0; the cases above had p > 0 for a long shot).
6. **Dying rich with a full or near-full row.** `HRB5VFGU` ante-4 Big 10.2k/13.5k with $46; `HRBTVI92` ante-4 boss
   5.1k/18k with $27; `HRBQ7VHS` ante-4 boss 15.8k/18k with $15 and two empty slots. Section 6.2: 45% of the recorded
   near-miss deaths also held $5+; here it is the norm. The risk term scales the reserve by `min(1, headroom)`,
   which keeps most of the reserve at headroom 0.5-1.0, where recorded players lost 17-31% of blinds.
   Suggest the reserve weight go to 0 at `headroom <= h_low` and to 1 only at `h_safe` (linear between; bounds
   `h_low` 0.6-1.2).
