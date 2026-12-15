"""Weekly: trap factors out of sample. python3 grade_trap.py path/to/games.csv"""
import sys
from nfl_lib import long, factors, halves
t = long(sys.argv[1]); F = t[t.p > .5].copy()
print("ALL FAVORITES"); halves(F)
for k, m in factors(F).items():
    print(k); halves(F[m.fillna(False)])
x = F[(F.season == 2026) & (F.week >= 14) & F.done]
fx = {k: m.reindex(x.index).fillna(False) for k, m in factors(F).items()}
print("\nOOS favorites:")
for i, r in x.sort_values(["week", "day"]).iterrows():
    print(f"  w{r.week} {r.team:3s} {'vs' if r.home else '@'} {r.opp:3s} {r.p:.0%} {r.pf:.0f}-{r.pag:.0f} cover={r.cover} {[k for k in fx if fx[k][i]]}")
