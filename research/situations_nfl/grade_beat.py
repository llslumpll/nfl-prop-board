"""Beat-reporter timing: first OUT/inactive post per player-week vs when the site first listed him (data/news.json) and
what Kalshi rungs did after the post. python3 grade_beat.py snap.parquet"""
import json, sys
import numpy as np, pandas as pd
from settle import load, results, nm
D = "../../data/"
x = load(sys.argv[1]); x["mid"] = (x.ask + x.bid) / 2
x = x[x.week >= 13]
TM = set("ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAC KC LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS".split())
u = x[["ticker", "event", "player"]].drop_duplicates("ticker"); tmap = {}
for tk, ev in zip(u.ticker, u.event):
    c, w = ev.split("-")[1][7:], tk.split("-")[2]
    k = next(k for k in (2, 3) if c[:k] in TM and c[k:] in TM)
    tmap[tk] = c[:k] if w.startswith(c[:k]) else c[k:]
x["team"] = x.ticker.map(tmap); x["pn"] = x.player.map({p: nm(p) for p in u.player.unique()})
P = pd.DataFrame(json.load(open(D + "beatnews.json"))["posts"]); P["posted"] = pd.to_datetime(P.posted, utc=True, format="mixed")
inj = pd.read_parquet(D + "injuries_2026.parquet"); sk = inj[inj.position.isin(["QB", "RB", "WR", "TE"])]
ps = pd.read_parquet(D + "player_stats_2026.parquet"); pos = {nm(a): b for a, b in zip(ps.player_display_name.fillna(""), ps.position)}
news = json.load(open(D + "news.json"))
K2 = {"LA": "LAR", "JAX": "JAC"}
kick = x.groupby(["week", "team"]).kick.first()
o = P[P.status.isin(["out", "inactive"])].sort_values("posted").groupby(["week", "player"]).first().reset_index()
print("posts through", P.posted.max(), "| OUT/inactive player-weeks", len(o)); rows = []
last = x.sort_values("t")
for r in o.itertuples():
    T = K2.get(r.team, r.team); ko = kick.get((r.week, T)); ps_ = pos.get(nm(r.player))
    if ko is None or ps_ not in ("QB", "RB", "WR", "TE"): continue
    if r.posted >= ko: print(f"  in-game, skipped: w{r.week} {r.player}"); continue
    seen = next((v["seen"] for k, v in news.get(str(r.week), {}).items() if nm(k.split("|")[0]) == nm(r.player)), None)
    lead = (pd.to_datetime(seen.replace(" UTC", ""), utc=True) - r.posted).total_seconds() / 3600 if seen else np.nan
    st = inj[(inj.week == r.week) & (inj.full_name.fillna('').map(nm) == nm(r.player))].report_status.tolist()
    g = last[(last.week == r.week) & (last.t < ko)]
    tm = g[(g.team == T) & (g.pn != nm(r.player))]; own = g[(g.team == T) & (g.pn == nm(r.player))]
    ctl = g[(g.team != T) & (g.t < g.kick)]
    def snap(d, t): return d[d.t <= t].groupby("ticker").last()
    b = snap(tm, r.posted); cb = snap(ctl, r.posted); b = b[b.mid.between(.1, .9)]; cb = cb[cb.mid.between(.1, .9)]
    out = dict(week=r.week, player=r.player, pos=ps_, hrs_to_kick=(ko - r.posted).total_seconds() / 3600, site_lag_h=lead, injury_report=st, n=len(b), own_rungs=len(snap(own, r.posted)))
    for lab, t in (("1h", r.posted + pd.Timedelta("1h")), ("4h", r.posted + pd.Timedelta("4h")), ("close", ko)):
        a, ca = snap(tm, t), snap(ctl, t)
        out["d" + lab] = 100 * (a.mid.reindex(b.index) - b.mid).mean(); out["c" + lab] = 100 * (ca.mid.reindex(cb.index) - cb.mid).mean()
    pre = snap(tm, r.posted - pd.Timedelta("24h")); out["pre24h"] = 100 * (b.mid - pre.mid.reindex(b.index)).mean()
    rows.append(out)
    f = tm[(tm.t > r.posted)].groupby("ticker").first().reset_index(); f = results(f); f = f[f.res.notna() & f.ask.between(.1, .9)]
    rows[-1].update(buy_n=len(f), buy_edge=100 * (f.res - f.ask).mean() if len(f) else np.nan)
R = pd.DataFrame(rows).round(2); pd.set_option("display.width", 250); print(R.to_string())
m = R[R.n > 0]; w = m.n / m.n.sum()
print("mean over players: teammates' rungs, cents: before(24h)", m.pre24h.mean().round(2), {k: (m["d" + k].mean().round(2), "control", m["c" + k].mean().round(2)) for k in ("1h", "4h", "close")})
v = R[R.buy_n > 0]; print("buy every teammate YES (10-90c) at first ask after the post: n", v.buy_n.sum(), "edge", round((v.buy_edge * v.buy_n).sum() / max(v.buy_n.sum(), 1), 2), "players", len(v))
