"""New ideas, week 15: (1) Thursday-night underdogs, (2) divisional rematches, (3) travel distance; plus OOS for
backup-QB first starts (idea from week 14). python3 ideas_wk15.py games.csv"""
import sys
import numpy as np, pandas as pd
from nfl_lib import long, halves, miles

g = pd.read_csv(sys.argv[1], low_memory=False)
t = long(sys.argv[1])
loc = g.set_index("game_id").location.to_dict()
t["neutral"] = t.game_id.map(loc).eq("Neutral")
t = t[~t.neutral].copy()

print("(1) THURSDAY GAMES (moneyline vs price; ATS)")
th = t[t.weekday == "Thursday"]
for l, m in (("Thursday underdog", th.p < .5), ("Thursday road underdog", (th.p < .5) & ~th.home), ("Thursday home underdog", (th.p < .5) & th.home),
             ("Thursday dog, both on short week", (th.p < .5) & (th.rest <= 4) & (th.orest <= 4))):
    print(l); halves(th[m])

print("\n(2) DIVISIONAL REMATCH (2nd meeting of the season)")
t = t.sort_values(["team", "day"])
t["meet"] = t.groupby(["team", "season", "opp"]).cumcount() + 1
first = t[t.meet == 1][["team", "season", "opp", "margin"]].rename(columns={"margin": "m1"})
r = t[(t.meet == 2) & t.isdiv].merge(first, on=["team", "season", "opp"])
for l, m in (("lost 1st meeting", r.m1 < 0), ("lost 1st meeting by 14+", r.m1 <= -14), ("lost 1st meeting, underdog now", (r.m1 < 0) & (r.p < .5)),
             ("lost 1st meeting, favorite now", (r.m1 < 0) & (r.p > .5)), ("won 1st meeting, favorite now", (r.m1 > 0) & (r.p > .5))):
    print(l); halves(r[m])

print("\n(3) TRAVEL (road team, miles from home stadium to the game)")
rd = t[~t.home].copy(); rd["mi"] = [miles(a, b) for a, b in zip(rd.team, rd.opp)]
for l, m in (("road team 2000+ mi", rd.mi >= 2000), ("road team 2000+ mi, underdog", (rd.mi >= 2000) & (rd.p < .5)),
             ("road team 2000+ mi, favorite", (rd.mi >= 2000) & (rd.p > .5)), ("road team < 300 mi", rd.mi < 300)):
    print(l); halves(rd[m])
# the home side of long-trip games
hm = t[t.home].merge(rd[["game_id", "mi"]], on="game_id")
print("home team vs a 2000+ mi traveler"); halves(hm[hm.mi >= 2000])

print("\n(4) OOS: favorite facing a backup QB's first start (week-14 definition)")
t = t.sort_values(["team", "season", "week"]); lab, first_ = [], []
for _, x in t.groupby(["team", "season"], sort=False):
    c = {}; pv = None
    for q, w in zip(x.qb, x.done):
        top = max(c.values()) if c else 0; n = sum(c.values())
        b = n >= 3 and isinstance(q, str) and c.get(q, 0) < top
        lab.append(b); first_.append(b and q != pv)
        if isinstance(q, str) and w: c[q] = c.get(q, 0) + 1; pv = q
t["bk"], t["bk1"] = lab, first_
o = t[["game_id", "team", "bk", "bk1"]].rename(columns={"team": "opp", "bk": "obk", "bk1": "obk1"})
t = t.merge(o, on=["game_id", "opp"])
F = t[t.obk1 & ~t.bk & (t.p > .5)]; halves(F)
print(F[(F.season == 2026) & (F.week >= 14)][["week", "team", "opp", "p", "pf", "pag"]].to_string())
