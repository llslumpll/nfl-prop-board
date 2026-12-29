"""Week-16 OOS summary for trap factors: n, won vs no-vig, vs paid, ROI, ATS, plus 2-week blocks. python3 oos_wk16.py games.csv"""
import sys
from nfl_lib import long, factors
t = long(sys.argv[1]); F = t[t.p > .5].copy(); fx = factors(F); fx = {"ALL": F.p > 0, **fx}
x = (F.season == 2026) & (F.week >= 14) & F.done
for k, m in fx.items():
    z = F[m.fillna(False) & x]
    if not len(z): print(f"{k:14s} n=0"); continue
    b = " ".join(f"w{a}-{a+1}:{100*(z[z.week.between(a,a+1)].win.mean()-z[z.week.between(a,a+1)].p.mean()):+.1f}(n{len(z[z.week.between(a,a+1)])})" for a in (14, 16))
    print(f"{k:14s} n={len(z):3d} won {z.win.mean():.1%} vs {z.p.mean():.1%} ({100*(z.win.mean()-z.p.mean()):+.1f}) paid {100*(z.win.mean()-z.q.mean()):+.1f} ROI {z.roi.mean():+.1%} ATS {int(z.cover.sum())}-{int((z.cover==0).sum())} | {b}")
