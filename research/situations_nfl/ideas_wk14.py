"""New ideas, week 14: (1) backup QB starts, (2) wind vs totals, (3) Kalshi rung moves in the last 2 hours.
python3 ideas_wk14.py games.csv snap.parquet"""
import sys
import numpy as np, pandas as pd
from nfl_lib import long, games, halves
from settle import load, results

t = long(sys.argv[1]).sort_values(["team", "season", "week"])
# (1) backup = not the QB with most starts for this team so far this season (3+ games played); season's games only, known pre-kick
lab, first = [], []
for _, x in t.groupby(["team", "season"], sort=False):
    c = {}; pv = None
    for q, w in zip(x.qb, x.done):
        top = max(c.values()) if c else 0; n = sum(c.values())
        b = n >= 3 and isinstance(q, str) and c.get(q, 0) < top
        lab.append(b); first.append(b and q != pv)
        if isinstance(q, str) and w: c[q] = c.get(q, 0) + 1; pv = q
t["bk"], t["bk1"] = lab, first
o = t[["game_id", "team", "bk", "bk1"]].rename(columns={"team": "opp", "bk": "obk", "bk1": "obk1"})
t = t.merge(o, on=["game_id", "opp"])
print("(1) BACKUP QB STARTS")
for l, m in (("team starts a backup", t.bk & ~t.obk), ("  first start of the switch", t.bk1 & ~t.obk), ("  2nd+ start in a row", t.bk & ~t.bk1 & ~t.obk),
             ("  backup, underdog", t.bk & ~t.obk & (t.p < .5)), ("  backup, home", t.bk & ~t.obk & t.home),
             ("FAVORITE facing a backup", t.obk & ~t.bk & (t.p > .5)), ("FAVORITE facing a backup's first start", t.obk1 & ~t.bk & (t.p > .5))):
    print(l); halves(t[m])
g = games(sys.argv[1]); g = g[g.total.notna() & g.total_line.notna()]
dec = lambda ml: np.where(ml < 0, 1 + 100 / -ml, 1 + ml / 100)
g["u"] = np.where(g.total == g.total_line, np.nan, (g.total < g.total_line).astype(float))
def tot(m, l):
    print("  " + l)
    for nme, k in (("2010-17", m.season <= 2017), ("2018-25", m.season.between(2018, 2025)), ("2026", m.season == 2026)):
        z = m[k & m.u.notna()]
        if not len(z): print(f"   {nme:8s} n=0"); continue
        y = z[z.under_odds.notna()]; q = 1 / dec(y.under_odds)
        print(f"   {nme:8s} n={len(z):4d} UNDER {z.u.mean():.1%} (52.4% breaks even at -110) avg total {z.total.mean():.1f} vs line {z.total_line.mean():.1f}"
              + (f" | with posted odds n={len(y)} {100 * (y.u.mean() - q.mean()):+.1f} vs price, ROI {(y.u / q - 1).mean():+.1%}" if len(y) else ""))
bk = t[t.bk].game_id.unique()
tot(g[g.game_id.isin(bk)], "totals when a backup starts")
print("\n(2) WIND (outdoor games, nflverse game-time wind)"); od = g[g.roof.isin(["outdoors", "open"])]
print("   wind known:", od.assign(k=od.wind.notna()).groupby("season").k.mean().round(2).to_dict())
for lo, hi in ((0, 9), (10, 14), (15, 99), (20, 99)): tot(od[od.wind.between(lo, hi)], f"wind {lo}-{hi} mph")
tot(od[od.temp <= 32], "temp <= 32F"); tot(od[(od.wind >= 15) & (od.total_line >= 42)], "wind 15+, line 42+")

print("\n(3) KALSHI RUNGS: move over the last 2 hours before kickoff (weeks 12-14)")
x = load(sys.argv[2]); x = x[(x.t < x.kick) & (x.t >= x.kick - pd.Timedelta("3h"))].sort_values("t")
a = x[x.t <= x.kick - pd.Timedelta("2h")].groupby("ticker").last(); b = x.groupby("ticker").last()
b = b[(b.kick - b.t) <= pd.Timedelta("45min")]
d = b.join(a[["ask", "bid"]].rename(columns={"ask": "ask0", "bid": "bid0"}), how="inner").reset_index()
d = results(d); d = d[d.res.notna() & d.ask.notna() & d.bid.notna() & d.ask0.notna() & d.bid0.notna() & (d.bid > 0)]
d["mid"], d["mid0"] = (d.ask + d.bid) / 2, (d.ask0 + d.bid0) / 2; d["mv"] = 100 * (d.mid - d.mid0); d["gid"] = d.event.str.split("-").str[1]
d = d[d.mid.between(.05, .95) & ((d.ask - d.bid) <= .06)]
print("   rungs", len(d), "games", d.groupby("week").gid.nunique().to_dict())
def rep(z, side, l):
    out = []
    for nme, k in (("wk 12", z.week == 12), ("wk 13", z.week == 13), ("wk 14", z.week == 14), ("all", z.week > 0)):
        y = z[k]
        if not len(y): out.append(f"{nme} n=0"); continue
        q = y.ask if side == "YES" else 1 - y.bid; w = y.res if side == "YES" else 1 - y.res; r = w - q
        se = np.sqrt((r.groupby(y.gid).sum() ** 2).sum()) / len(y)
        out.append(f"{nme} n={len(y)} {w.mean():.1%} vs {q.mean():.1%} ({100 * r.mean():+.1f} +/-{196 * se:.1f})")
    print(f"   {l:34s} {side:3s} " + " | ".join(out))
for l, m in (("up 3c+", d.mv >= 3), ("up 5c+", d.mv >= 5), ("down 3c+", d.mv <= -3), ("down 5c+", d.mv <= -5), ("flat (<1c)", d.mv.abs() < 1)):
    for s in ("YES", "NO"): rep(d[m], s, l)
d[["ticker", "week", "player", "stat", "rung", "mid0", "mid", "mv", "res"]].to_csv(sys.argv[2].replace("snap", "moves").replace(".parquet", ".csv"), index=False)
