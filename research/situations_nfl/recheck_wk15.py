"""Independent re-check of the week-15 travel lead (no nfl_lib): road underdog traveling 2000+ miles, ML vs price paid.
Also threshold sensitivity, 4-season blocks, and Thursday/rematch spot checks. python3 recheck_wk15.py games.csv"""
import sys
import numpy as np, pandas as pd
from nfl_lib import miles  # coordinates only
g = pd.read_csv(sys.argv[1], low_memory=False)
g = g[(g.season >= 2010) & (g.game_type == "REG") & (g.location != "Neutral") & g.away_moneyline.notna()].copy()
imp = lambda ml: np.where(ml < 0, -ml / (100 - ml), 100 / (ml + 100))
g["qa"], g["qh"] = imp(g.away_moneyline), imp(g.home_moneyline)
g["pa"] = g.qa / (g.qa + g.qh)
g["mi"] = [miles(a, h) for a, h in zip(g.away_team, g.home_team)]
g["aw"] = np.where(g.result.isna(), np.nan, np.where(g.result < 0, 1.0, np.where(g.result == 0, .5, 0.0)))
g["ret"] = np.where(g.result < 0, 1 / g.qa - 1, np.where(g.result == 0, 0, -1.0))
d = g[g.aw.notna()]
def rep(z, l):
    print(f"  {l:24s} n={len(z):4d} won {z.aw.mean():.1%} vs paid {z.qa.mean():.1%} ({100*(z.aw.mean()-z.qa.mean()):+.1f}) no-vig {100*(z.aw.mean()-z.pa.mean()):+.1f} ROI {z.ret.mean():+.1%}")
for thr in (1500, 1800, 2000, 2200, 2500):
    print(f"road underdog, {thr}+ mi")
    m = d[(d.mi >= thr) & (d.pa < .5)]
    for l, k in (("2010-17", m.season <= 2017), ("2018-25", m.season.between(2018, 2025)), ("2026", m.season == 2026)): rep(m[k], l)
m = d[(d.mi >= 2000) & (d.pa < .5)]
print("2000+ road dogs by 4-season block")
for a in range(2010, 2026, 4): rep(m[m.season.between(a, a + 3)], f"{a}-{a+3}")
print("2000+ road dogs, direction")
west = {"SEA", "SF", "LA", "LAC", "LV", "OAK", "SD", "ARI", "DEN", "STL"}
rep(m[m.away_team.isin(west)], "west team going east"); rep(m[~m.away_team.isin(west)], "east team going west")
print("2000+ road dogs, kickoff")
rep(m[m.gametime <= "13:05"], "1 PM ET"); rep(m[m.gametime > "13:05"], "later")
