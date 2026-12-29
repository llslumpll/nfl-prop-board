"""Independent re-check of week-16 ideas with separate code. python3 recheck_wk16.py games.csv snap.parquet
(a) Kalshi: rung mid rose 3c+ between the last quote at/before kickoff-2h and the last quote (within 45 min of kickoff); buy YES at that last ask.
    By week, with Kalshi's taker fee (0.07*p*(1-p), rounded up to the cent), settled from kalshi_history_nfl.json only.
(b) referee and late-season favorites recomputed from games.csv directly."""
import json, math, sys
import numpy as np, pandas as pd
sys.path.insert(0, "../../scripts")
from kalshi_history_nfl import event_kickoff
x = pd.read_parquet(sys.argv[2]); ev = {e: event_kickoff(e) for e in x.event.unique()}
x["kick"] = pd.to_datetime(x.event.map(lambda e: ev[e][0] if ev[e] else None), utc=True); x["week"] = x.event.map(lambda e: ev[e][1] if ev[e] else None)
x = x[x.kick.notna() & x.ask.notna() & x.bid.notna() & (x.bid > 0) & (x.t < x.kick)]
mk = json.load(open("../../data/kalshi_history_nfl.json"))["markets"]
res = {k: 1.0 if v.get("result") == "yes" else 0.0 for k, v in mk.items() if v.get("result") in ("yes", "no")}
x = x.sort_values("t"); out = []
for tk, z in x.groupby("ticker"):
    if tk not in res: continue
    k = z.kick.iloc[0]; e = z[z.t <= k - pd.Timedelta("2h")]; l = z.iloc[-1]
    if not len(e) or (k - l.t) > pd.Timedelta("45min"): continue
    e = e.iloc[-1]; m0, m1 = (e.ask + e.bid) / 2, (l.ask + l.bid) / 2
    if (e.t < k - pd.Timedelta("3h")) or not (.05 <= m1 <= .95) or (l.ask - l.bid) > .06: continue
    out.append((tk, l.week, l.event.split("-")[1], 100 * (m1 - m0), l.ask, l.bid, res[tk]))
d = pd.DataFrame(out, columns="tk week gid mv ask bid res".split())
fee = lambda p: np.ceil(100 * 0.07 * p * (1 - p) - 1e-9) / 100
print("rungs", len(d))
for lab, m in (("up 3c+", d.mv >= 3), ("up 5c+", d.mv >= 5), ("down 3c+", d.mv <= -3)):
    z = d[m]
    for w in sorted(z.week.unique()):
        y = z[z.week == w]; print(f"  {lab} YES wk{w:.0f} n={len(y):4d} {100*(y.res-y.ask).mean():+.1f}  after fee {100*(y.res-y.ask-fee(y.ask)).mean():+.1f}")
    for nme, k in (("wk12-14", z.week <= 14), ("wk15-16", z.week >= 15), ("all", z.week > 0)):
        y = z[k]; print(f"  {lab} YES {nme} n={len(y):4d} {100*(y.res-y.ask).mean():+.1f}  after fee {100*(y.res-y.ask-fee(y.ask)).mean():+.1f}  games {y.gid.nunique()}  mean ask {y.ask.mean():.2f}")
z = d[d.mv >= 3]
print("  up 3c+ by ask band:", {f"{a:.1f}-{a+.2:.1f}": (len(y), round(100 * (y.res - y.ask).mean(), 1)) for a in (0, .2, .4, .6, .8) for y in [z[(z.ask >= a) & (z.ask < a + .2)]]})
print("  2-week blocks:", {b: round(100 * (y.res - y.ask).mean(), 1) for b, y in z.groupby((z.week - 12) // 2 * 2 + 12)})
g = pd.read_csv(sys.argv[1], low_memory=False); g = g[(g.season >= 2010) & (g.game_type == "REG")]
ov = g.total > g.total_line
print("(b) overall OVER rate 2010-17", round(ov[g.season <= 2017][g.total != g.total_line].mean(), 3), "2018-25", round(ov[g.season.between(2018, 2025)][g.total != g.total_line].mean(), 3))
