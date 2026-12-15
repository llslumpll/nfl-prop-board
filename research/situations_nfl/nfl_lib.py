"""Shared loaders for the weekly NFL research (read-only on site data).

long(games_csv): one row per team-game since 2010 with no-vig price p, price paid (vig) q, rest, streak, prev/next game.
NOTE trap.py used F.div, which pandas reads as the DataFrame.div METHOD, so its div_road and look_div rows were
always empty. Here the column is called isdiv.
"""
import numpy as np, pandas as pd
WEST = {"SEA", "SF", "LA", "LAC", "LV", "OAK", "SD", "ARI", "DEN"}


def ip(ml):
    return np.where(ml < 0, -ml / (-ml + 100), 100 / (ml + 100))


def games(path):
    g = pd.read_csv(path, low_memory=False)
    g = g[(g.season >= 2010) & (g.game_type == "REG")].copy()
    g["gameday"] = pd.to_datetime(g.gameday)
    g["qh"], g["qa"] = ip(g.home_moneyline), ip(g.away_moneyline)
    s = g.qh + g.qa
    g["ph"], g["pa"] = g.qh / s, g.qa / s
    return g


def long(path):
    g = games(path)
    fr = []
    for side, o, sg in (("home", "away", 1), ("away", "home", -1)):
        fr.append(pd.DataFrame(dict(
            game_id=g.game_id, season=g.season, week=g.week, day=g.gameday, time=g.gametime, weekday=g.weekday,
            team=g[f"{side}_team"], opp=g[f"{o}_team"], home=side == "home", pf=g[f"{side}_score"],
            pag=g[f"{o}_score"], p=g[f"p{side[0]}"], q=g[f"q{side[0]}"], spread=sg * g.spread_line,
            rest=g[f"{side}_rest"], orest=g[f"{o}_rest"], isdiv=g.div_game == 1, qb=g[f"{side}_qb_id"],
            oqb=g[f"{o}_qb_id"], total_line=g.total_line, total=g.total)))
    t = pd.concat(fr).sort_values(["team", "day"]).reset_index(drop=True)
    t["done"] = t.pf.notna()
    t["margin"] = t.pf - t.pag
    t["win"] = np.where(t.done, (t.margin > 0) + 0.5 * (t.margin == 0), np.nan)
    t["cover"] = np.where(t.done & (t.margin != t.spread), (t.margin > t.spread).astype(float), np.nan)
    t["roi"] = np.where(t.done, np.where(t.margin > 0, 1 / t.q - 1, np.where(t.margin == 0, 0, -1)), np.nan)
    b = t.groupby(["team", "season"])
    t["prev_margin"] = b.margin.shift(1)
    for c in ("opp", "isdiv", "weekday", "time"):
        t["next_" + c] = b[c].shift(-1)
    st, wb, gp = [], [], []
    for _, x in b:
        s = w = n = 0
        for d, v in zip(x.done, x.win):
            st.append((x.index[n], s, w / n if n else np.nan)); n += 1
            if d:
                w += v; s = s + 1 if v == 1 else 0
    a = pd.DataFrame(st, columns=["i", "streak", "wpct"]).set_index("i")
    t = t.join(a)
    # record of the next opponent BEFORE this week's games (no look-ahead)
    w = t[["season", "week", "team", "wpct"]].copy()
    allw = {(r.season, r.team): [] for r in w.itertuples()}
    for r in w.itertuples():
        allw[(r.season, r.team)].append((r.week, r.wpct))
    def rec(season, team, wk):
        v = [p for k, p in allw.get((season, team), []) if k <= wk]
        return v[-1] if v else np.nan
    t["next_opp_wpct"] = [rec(r.season, r.next_opp, r.week) if isinstance(r.next_opp, str) else np.nan for r in t.itertuples()]
    o = t[["game_id", "team", "prev_margin"]].rename(columns={"team": "opp", "prev_margin": "opp_prev_margin"})
    t = t.merge(o, on=["game_id", "opp"])
    return t


def factors(F):
    """Site definitions (scripts/trapspots_nfl.py) + opponent off a 21+ loss."""
    prime = F.next_weekday.isin(["Thursday", "Monday"]) | (F.next_time.fillna("") >= "20:00")
    divbig = (F.next_isdiv == True) & ~F.isdiv & (F.next_opp_wpct >= .6)  # noqa: E712
    return {
        "short_rest": F.rest < F.orest - 2, "opp_bye": (F.orest >= 13) & (F.rest < 13), "letdown": F.prev_margin >= 21,
        "lookahead": prime | divbig, "look_div only": divbig,
        "west_1pm": ~F.home & F.team.isin(WEST) & ~F.opp.isin(WEST) & (F.time <= "13:05"),
        "div_road": F.isdiv & ~F.home, "streak4": F.streak >= 4, "opp_big_loss": F.opp_prev_margin <= -21,
    }


def line(m):
    m = m[m.done & m.p.notna()]
    if not len(m):
        return "n=   0"
    e = 100 * (m.win.mean() - m.p.mean())
    return (f"n={len(m):4d} won {m.win.mean():.1%} vs {m.p.mean():.1%} no-vig ({e:+.1f}) | vs price paid "
            f"{100 * (m.win.mean() - m.q.mean()):+.1f} | ROI {m.roi.mean():+.1%} | ATS {m.cover.mean():.1%} (n {m.cover.notna().sum()})")


def halves(m, w0=14):
    for lab, k in (("2010-17", m.season <= 2017), ("2018-25", m.season.between(2018, 2025)),
                   ("2026 w1-13", (m.season == 2026) & (m.week < w0)), (f"2026 w{w0}+ OOS", (m.season == 2026) & (m.week >= w0))):
        print(f"   {lab:13s} {line(m[k])}")
