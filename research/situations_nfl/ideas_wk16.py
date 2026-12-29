"""New ideas, week 16: (1) referee crews (walk-forward over/under and home ATS), (2) late-season bad teams (weeks 15-18),
(3) Kalshi rung moves in the last 2 hours, halves weeks 12-14 vs 15-16. python3 ideas_wk16.py games.csv snap.parquet"""
import sys
import numpy as np, pandas as pd
from nfl_lib import long, halves
from settle import load, results

dec = lambda ml: np.where(ml < 0, 1 + 100 / -ml, 1 + ml / 100)
g = pd.read_csv(sys.argv[1], low_memory=False); g = g[(g.season >= 2010) & (g.game_type == "REG")].copy()
g["ov"] = np.where(g.total.isna() | (g.total == g.total_line), np.nan, (g.total > g.total_line).astype(float))
m = g.result - g.spread_line  # home margin minus the home spread
g["hc"] = np.where(g.result.isna() | (m == 0), np.nan, (m > 0).astype(float))
g["qo"], g["qu"] = 1 / dec(g.over_odds), 1 / dec(g.under_odds)
g["qhs"], g["qas"] = 1 / dec(g.home_spread_odds), 1 / dec(g.away_spread_odds)

def rep(z, won, q, l):
    z = z[z[won].notna() & z[q].notna()]
    if not len(z): print(f"   {l:10s} n=0"); return
    r = z[won] - z[q]
    print(f"   {l:10s} n={len(z):4d} {z[won].mean():.1%} vs price {z[q].mean():.1%} ({100*r.mean():+.1f}) ROI {(z[won]/z[q]-1).mean():+.1%}")

print("(1) REFEREES, walk-forward: tag from all earlier seasons (ref with 32+ earlier games)")
rows = []
for s in range(2012, 2027):
    h = g[(g.season < s) & g.referee.notna()]; c = g[(g.season == s) & g.referee.notna()].copy()
    st = h.groupby("referee").agg(n=("ov", "count"), ov=("ov", "mean"), hc=("hc", "mean"))
    c = c.join(st, on="referee", rsuffix="_h"); rows.append(c[c.n >= 32])
R = pd.concat(rows)
for lab, k in (("2012-17", R.season <= 2017), ("2018-25", R.season.between(2018, 2025)), ("2026", R.season == 2026)):
    z = R[k]
    print(f"  {lab}")
    rep(z[z.ov_h >= .54].assign(w=z.ov), "w", "qo", "OVER ref (hist over >= 54%), bet OVER")
    rep(z[z.ov_h <= .46].assign(w=1 - z.ov), "w", "qu", "UNDER ref (hist over <= 46%), bet UNDER")
    rep(z[z.hc_h >= .54].assign(w=z.hc), "w", "qhs", "HOME ref (hist home ATS >= 54%), bet home ATS")
    rep(z[z.hc_h <= .46].assign(w=1 - z.hc), "w", "qas", "ROAD ref (hist home ATS <= 46%), bet road ATS")
# correlation of a ref's over rate between the two halves (stability)
a = g[g.season <= 2017].groupby("referee").ov.agg(["mean", "count"]); b = g[g.season.between(2018, 2025)].groupby("referee").ov.agg(["mean", "count"])
j = a.join(b, lsuffix="1", rsuffix="2", how="inner"); j = j[(j.count1 >= 60) & (j.count2 >= 60)]
print(f"  refs with 60+ games in both halves: {len(j)}; corr of over rate {j.mean1.corr(j.mean2):+.2f}")
a = g[g.season <= 2017].groupby("referee").hc.agg(["mean", "count"]); b = g[g.season.between(2018, 2025)].groupby("referee").hc.agg(["mean", "count"])
j = a.join(b, lsuffix="1", rsuffix="2", how="inner"); j = j[(j.count1 >= 60) & (j.count2 >= 60)]
print(f"  same for home ATS: {len(j)} refs, corr {j.mean1.corr(j.mean2):+.2f}")

print("\n(2) LATE SEASON (weeks 15+), bad team = win% <= .35 before the game")
t = long(sys.argv[1]); loc = g.set_index("game_id").location.to_dict(); t = t[t.game_id.map(loc) != "Neutral"]
ow = t[["game_id", "team", "wpct"]].rename(columns={"team": "opp", "wpct": "owpct"}); t = t.merge(ow, on=["game_id", "opp"])
L = t[t.week >= 15]
for l, mk in (("favorite vs a bad team", (L.p > .5) & (L.owpct <= .35) & (L.wpct > .35)),
              ("bad-team underdog vs a good (.60+) team", (L.p < .5) & (L.wpct <= .35) & (L.owpct >= .6)),
              ("bad team at home, underdog", (L.p < .5) & (L.wpct <= .35) & L.home),
              ("bad team vs bad team, favorite", (L.p > .5) & (L.wpct <= .35) & (L.owpct <= .35)),
              ("weeks 1-14 control: favorite vs a bad team", None)):
    if mk is None:
        E = t[(t.week < 15) & (t.week >= 6)]; mk = (E.p > .5) & (E.owpct <= .35) & (E.wpct > .35); print(l); halves(E[mk]); continue
    print(l); halves(L[mk])

print("\n(3) KALSHI RUNGS: mid move over the last 2 hours before kickoff, halves weeks 12-14 / 15-16")
x = load(sys.argv[2]); x = x[(x.t < x.kick) & (x.t >= x.kick - pd.Timedelta("3h"))].sort_values("t")
a = x[x.t <= x.kick - pd.Timedelta("2h")].groupby("ticker").last(); b = x.groupby("ticker").last()
b = b[(b.kick - b.t) <= pd.Timedelta("45min")]
d = b.join(a[["ask", "bid"]].rename(columns={"ask": "ask0", "bid": "bid0"}), how="inner").reset_index()
d = results(d); d = d[d.res.notna() & d.ask.notna() & d.bid.notna() & d.ask0.notna() & d.bid0.notna() & (d.bid > 0)]
d["mid"], d["mid0"] = (d.ask + d.bid) / 2, (d.ask0 + d.bid0) / 2; d["mv"] = 100 * (d.mid - d.mid0); d["gid"] = d.event.str.split("-").str[1]
d = d[d.mid.between(.05, .95) & ((d.ask - d.bid) <= .06)]
print("   rungs", len(d), "games by week", d.groupby("week").gid.nunique().to_dict())
def kr(z, side, l):
    out = []
    for nme, k in (("wk 12-14", z.week <= 14), ("wk 15-16", z.week >= 15), ("all", z.week > 0)):
        y = z[k]
        if not len(y): out.append(f"{nme} n=0"); continue
        q = y.ask if side == "YES" else 1 - y.bid; w = y.res if side == "YES" else 1 - y.res; r = w - q
        se = np.sqrt((r.groupby(y.gid).sum() ** 2).sum()) / len(y)
        out.append(f"{nme} n={len(y)} {100 * r.mean():+.1f} +/-{196 * se:.1f}")
    print(f"   {l:12s} {side:3s} " + " | ".join(out))
for l, mk in (("up 3c+", d.mv >= 3), ("up 5c+", d.mv >= 5), ("down 3c+", d.mv <= -3), ("down 5c+", d.mv <= -5), ("flat (<1c)", d.mv.abs() < 1)):
    for s in ("YES", "NO"): kr(d[mk], s, l)
