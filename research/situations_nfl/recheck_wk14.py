"""Second, independent pass (csv module only, no shared code) on the two leads + season blocks. python3 recheck_wk14.py games.csv"""
import csv, sys, math
from collections import defaultdict, Counter
G = [r for r in csv.DictReader(open(sys.argv[1])) if int(r["season"]) >= 2010 and r["game_type"] == "REG"]
G.sort(key=lambda r: (r["gameday"], r["gametime"]))
im = lambda m: -m / (100 - m) if m < 0 else 100 / (100 + m)
BL = [(2010, 2013), (2014, 2017), (2018, 2021), (2022, 2025), (2026, 2026)]
def se(p, n): return 196 * math.sqrt(p * (1 - p) / n)
st = defaultdict(Counter); last = {}; fav = []; up = []
for r in G:
    s, w = int(r["season"]), int(r["week"]); info = {}
    for a in ("home", "away"):
        k = (s, r[a + "_team"]); q = r[a + "_qb_id"]; c = st[k]
        sw = bool(q) and sum(c.values()) >= 3 and c[q] < max(c.values())
        info[a] = (sw, sw and last.get(k) != q)
    if r["home_score"] == "":
        for a, b in (("home", "away"), ("away", "home")):
            if info[b][0] and not info[a][0] and r["home_moneyline"]: up.append((w, r[a + "_team"], r[b + "_team"], r[a + "_moneyline"], r[b + "_qb_name"], "FIRST" if info[b][1] else "2nd+"))
        continue
    if r["home_moneyline"]:
        qh, qa = im(float(r["home_moneyline"])), im(float(r["away_moneyline"])); d = float(r["home_score"]) - float(r["away_score"])
        for a, b, q, o, m in (("home", "away", qh, qa, d), ("away", "home", qa, qh, -d)):
            if q > o and info[b][1] and not info[a][0]: fav.append((s, w, q / (q + o), q, 1. if m > 0 else .5 if m == 0 else 0., r["game_id"]))
    for a in ("home", "away"):
        q = r[a + "_qb_id"]
        if q: st[(s, r[a + "_team"])][q] += 1; last[(s, r[a + "_team"])] = q
def rep(v, l):
    n = len(v)
    if not n: print(f"  {l:22s} n=0"); return
    w = sum(x[4] for x in v) / n; p = sum(x[2] for x in v) / n; q = sum(x[3] for x in v) / n
    roi = sum((1 / x[3] - 1) if x[4] == 1 else (0 if x[4] == .5 else -1) for x in v) / n
    print(f"  {l:22s} n={n:4d} won {w:.1%} vs {p:.1%} no-vig ({100 * (w - p):+.1f} +/-{se(w, n):.1f}), vs price paid {100 * (w - q):+.1f}, ROI {roi:+.1%}")
print("FAVORITE FACING A BACKUP'S FIRST START")
for a, b in ((2010, 2017), (2018, 2025)) + tuple(BL): rep([x for x in fav if a <= x[0] <= b], f"{a}-{b}")
rep([x for x in fav if x[1] <= 15 and x[0] <= 2017], "2010-17 weeks 1-15"); rep([x for x in fav if x[1] <= 15 and 2018 <= x[0] <= 2025], "2018-25 weeks 1-15")
rep([x for x in fav if x[1] >= 16 and x[0] <= 2025], "2010-25 weeks 16+")
print("UPCOMING (listed QBs can change):", [x for x in up if x[0] == 15])
print("WIND: UNDER at the posted closing odds, outdoor/open roof")
def und(lo, hi, a, b):
    v = []
    for r in G:
        if r["wind"] in ("", "NA") or r["roof"] not in ("outdoors", "open") or r["total"] == "" or not a <= int(r["season"]) <= b: continue
        t, l = float(r["total"]), float(r["total_line"])
        if lo <= float(r["wind"]) <= hi and t != l and r["under_odds"]: v.append((t < l, im(float(r["under_odds"]))))
    n = len(v)
    if not n: return print(f"  wind {lo}-{hi} {a}-{b} n=0")
    w = sum(x[0] for x in v) / n; q = sum(x[1] for x in v) / n
    print(f"  wind {lo}-{hi} {a}-{b} n={n:4d} under {w:.1%} vs price {q:.1%} ({100 * (w - q):+.1f} +/-{se(w, n):.1f}) ROI {sum((1 / x[1] - 1) if x[0] else -1 for x in v) / n:+.1%}")
for lo, hi in ((10, 14), (15, 99), (10, 99)):
    for a, b in ((2010, 2017), (2018, 2025)) + tuple(BL): und(lo, hi, a, b)
print("wind recorded, 2026 by week:", sorted(Counter(int(r["week"]) for r in G if r["season"] == "2026" and r["wind"] not in ("", "NA")).items()))
