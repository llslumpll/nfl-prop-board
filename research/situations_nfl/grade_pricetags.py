"""Does "WON / HITS above price" (scripts/pricehits_nfl.py) predict anything? Walk-forward: the tag for a row uses only
earlier seasons (moneylines) or earlier weeks (Kalshi), with the site's own window rules, then we grade the row itself.
python3 grade_pricetags.py snap.parquet games.csv"""
import bisect, json, sys
import numpy as np, pandas as pd
sys.path.insert(0, "../../scripts")
import pricehits_nfl as ph
from nfl_lib import games
from settle import load, results


class Hist:
    def __init__(self, pts, kind):
        pts = sorted(pts); self.k = np.array([a for a, _ in pts]); self.c = np.concatenate([[0], np.cumsum([b for _, b in pts])])
        self.s = np.concatenate([[0], np.cumsum(self.k)]); self.kind = kind; self.m = {}

    def tag(self, q):  # same rules as pricehits_nfl.lookup
        q = round(float(q), 3)
        if q in self.m: return self.m[q]
        r = None
        if .02 <= q <= .98 and len(self.k):
            w = ph.WIN[self.kind]
            while True:
                lo, hi = bisect.bisect_left(self.k, q - w), bisect.bisect_right(self.k, q + w); n = hi - lo
                if n >= ph.MIN_N[self.kind] or w >= ph.MAX_WIN: break
                w += .01
            if n >= 30:
                h = int(self.c[hi] - self.c[lo]); e = (self.s[hi] - self.s[lo]) / n; a, b = ph._wilson(h, n)
                r = (h / n - e, "good" if a > e else "bad" if b < e else "even")
        self.m[q] = r
        return r


def show(d, lab, g="gid"):
    """actual - price with a game-clustered standard error, and ROI per $ staked at the price"""
    print(" ", lab)
    for nme, m in (("history beat price", d.edge > 0), ("history did not", d.edge <= 0), ("tag GOOD", d.sig == "good"),
                   ("tag EVEN", d.sig == "even"), ("tag BAD", d.sig == "bad")):
        x = d[m]
        if len(x) < 5: print(f"    {nme:19s} n={len(x)}"); continue
        r = x.won - x.q; se = np.sqrt((r.groupby(x[g]).sum() ** 2).sum()) / len(x)
        print(f"    {nme:19s} n={len(x):6d} hit {x.won.mean():.1%} vs {x.q.mean():.1%} ({100 * r.mean():+.1f} +/-{196 * se:.1f})  flat-stake ROI {(x.won / x.q - 1).mean():+.1%}")


def score(test, hist):
    t = [hist.tag(q) for q in test.q]
    test = test.assign(edge=[a[0] if a else np.nan for a in t], sig=[a[1] if a else None for a in t])
    return test[test.edge.notna()]


# --- moneylines
g = games(sys.argv[2]); g = g[g.home_score.notna() & g.home_moneyline.notna() & (g.home_score != g.away_score)]
hw = g.home_score > g.away_score
m = pd.concat([pd.DataFrame(dict(gid=g.game_id, s=g.season, w=g.week, q=g.qh, won=hw.astype(float))),
               pd.DataFrame(dict(gid=g.game_id, s=g.season, w=g.week, q=g.qa, won=(~hw).astype(float)))])
pts = lambda d: list(zip(d.q.round(3), d.won))
print("MONEYLINES (price = implied incl. vig)")
wf = pd.concat([score(m[m.s == s], Hist(pts(m[m.s < s]), "ml")) for s in range(2013, 2026)])
show(wf[wf.s <= 2017], "walk-forward 2013-17"); show(wf[wf.s >= 2018], "walk-forward 2018-25")
h = Hist(pts(m[m.s < 2026]), "ml")
show(score(m[(m.s == 2026) & (m.w < 14)], h), "2026 weeks 1-13 (history to 2025)")
show(score(m[(m.s == 2026) & (m.w >= 14)], Hist(pts(m[(m.s < 2026) | (m.w < 14)]), "ml")), "OOS 2026 week 14+")

# --- Kalshi
mk = pd.DataFrame([dict(v, ticker=k) for k, v in json.load(open("../../data/kalshi_history_nfl.json"))["markets"].items()])
def sides(d):
    y = d[d.ask.notna() & (d.ask > 0)]; n = d[d.bid.notna() & (d.bid > 0)]
    return pd.concat([pd.DataFrame(dict(gid=y.event.str.split("-").str[1], w=y.week, stat=y.stat, q=y.ask, won=(y.result == "yes").astype(float), side="YES")),
                      pd.DataFrame(dict(gid=n.event.str.split("-").str[1], w=n.week, stat=n.stat, q=(1 - n.bid).round(3), won=(n.result == "no").astype(float), side="NO"))])
k = sides(mk)
x = load(sys.argv[1]); b = x[x.t < x.kick].sort_values("t").groupby("ticker").last().reset_index()
b = b[((b.kick - b.t).dt.total_seconds() <= 45 * 60) & (b.week >= 14)]
b = b[~b.week.isin(mk.week.unique())]          # weeks already in the history file come from there
if len(b):
    b = results(b); b = b[b.res.notna()]
    b["result"] = np.where(b.res == 1, "yes", "no")
    print("weeks graded from box scores:", sorted(b.week.unique()), "games", b.event.str.split("-").str[1].nunique(), "rungs", len(b))
    k = pd.concat([k, sides(b)])
def fold(w):
    out = []
    for st, d in k[k.w == w].groupby("stat"):
        out.append(score(d, Hist(list(zip(*k[(k.w < w) & (k.stat == st)][["q", "won"]].values.T)), "prop")))
    return pd.concat(out)
F = pd.concat([fold(w) for w in sorted(k.w.unique()) if w >= 4])
print("KALSHI RUNGS (YES at ask, NO at 1-bid; before fees)")
show(F[F.w <= 8], "walk-forward weeks 4-8"); show(F[F.w.between(9, 13)], "walk-forward weeks 9-13"); show(F[F.w >= 14], "OOS week 14+")
print("  tag GOOD by stat/side, weeks 4-13 | week 14+")
for (st, sd), d in F[F.sig == "good"].groupby(["stat", "side"]):
    a, c = d[d.w < 14], d[d.w >= 14]
    f = lambda z: f"n={len(z):5d} {100 * (z.won - z.q).mean():+.1f}" if len(z) else "n=    0"
    print(f"    {st:7s}{sd:4s} {f(a)} | {f(c)}")
