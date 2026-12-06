"""
Trap-game tags for NFL favorites (nfl-update-25, Dec 6 2026). Information only, like the NBA site's update 116.

From the "Serie A trap week" idea: a favorite with a situational reason to underperform. For each game this week,
the favorite (lower moneyline in data/schedules_2026.parquet) gets the tags that apply:

  short_rest   2+ fewer days of rest than the opponent
  opp_bye      opponent coming off a bye (13+ days), favorite isn't
  letdown      favorite won its last game by 21+
  lookahead    favorite's next game is primetime (Thu/Mon/Sun night) or a divisional game vs a .600+ team
  west_early   west-coast/mountain team playing a 1 PM ET road game in the east
  div_road     divisional road game
  streak       favorite on a 4+ game win streak

Tested on every NFL favorite with a closing moneyline 2010-2026 (~4,300, research in claude/trap-games-test.md):
none of these beat the price in both 2010-17 and 2018-25 (favorites overall 66.5% vs 66.5% priced). So the box
says what the spot is and that books price it; it changes no pick.
"""

from __future__ import annotations

from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
WEST = {"SEA", "SF", "LA", "LAC", "LV", "ARI", "DEN"}
NOTE = {
    "short_rest": "Short rest: {d} fewer days off than {opp}.",
    "opp_bye": "{opp} are coming off a bye.",
    "letdown": "Won last game by {m}: a possible letdown spot.",
    "lookahead": "Next: {nxt}. A possible lookahead spot.",
    "west_early": "West-coast team at a 1 PM ET road kickoff.",
    "div_road": "Divisional road game.",
    "streak": "On a {s}-game win streak.",
}
LABEL = {"short_rest": "SHORT REST", "opp_bye": "OPP OFF BYE", "letdown": "LETDOWN", "lookahead": "LOOKAHEAD",
         "west_early": "WEST COAST 1PM", "div_road": "DIV ROAD", "streak": "WIN STREAK"}
TESTED = ("Tested on every NFL favorite since 2010: none of these spots beat the moneyline in both 2010-17 and "
          "2018-25, so books already price them. Information only.")


def _implied(ml):
    try:
        ml = float(ml)
    except (TypeError, ValueError):
        return None
    if ml != ml or abs(ml) < 100:
        return None
    return -ml / (-ml + 100) if ml < 0 else 100 / (ml + 100)


def build(week: int) -> dict:
    """{'AWAY@HOME': {'fav', 'p', 'tags': [{'key','label','note'}]}} for every game of `week` with a moneyline."""
    try:
        import pandas as pd
        s = pd.read_parquet(DATA / "schedules_2026.parquet")
    except Exception:  # noqa: BLE001
        return {}
    s = s[s.game_type == "REG"].sort_values(["gameday", "gametime"])
    rows = []
    for r in s.itertuples():
        for side in ("home", "away"):
            o = "away" if side == "home" else "home"
            rows.append({"week": r.week, "team": getattr(r, f"{side}_team"), "opp": getattr(r, f"{o}_team"),
                         "home": side == "home", "pf": getattr(r, f"{side}_score"), "pa": getattr(r, f"{o}_score"),
                         "rest": getattr(r, f"{side}_rest"), "orest": getattr(r, f"{o}_rest"),
                         "div": bool(r.div_game), "weekday": r.weekday, "time": r.gametime})
    by_team: dict[str, list] = {}
    for x in rows:
        by_team.setdefault(x["team"], []).append(x)

    def wpct(team, wk):
        g = [x for x in by_team.get(team, []) if x["week"] < wk and x["pf"] == x["pf"] and x["pf"] is not None]
        if not g:
            return None
        return sum((x["pf"] > x["pa"]) + 0.5 * (x["pf"] == x["pa"]) for x in g) / len(g)

    out = {}
    for r in s[s.week == week].itertuples():
        ph, pa = _implied(r.home_moneyline), _implied(r.away_moneyline)
        if ph is None or pa is None or abs(ph - pa) < 1e-9:
            continue
        fav_home = ph > pa
        fav, opp = (r.home_team, r.away_team) if fav_home else (r.away_team, r.home_team)
        g = by_team[fav]
        i = next(k for k, x in enumerate(g) if x["week"] == week)
        me = g[i]
        prev = [x for x in g[:i] if x["pf"] == x["pf"] and x["pf"] is not None]
        nxt = g[i + 1] if i + 1 < len(g) else None
        tags = []
        if me["rest"] == me["rest"] and me["orest"] == me["orest"] and me["rest"] < me["orest"] - 2:
            tags.append(("short_rest", {"d": int(me["orest"] - me["rest"]), "opp": opp}))
        if me["orest"] == me["orest"] and me["orest"] >= 13 and me["rest"] < 13:
            tags.append(("opp_bye", {"opp": opp}))
        if prev and prev[-1]["pf"] - prev[-1]["pa"] >= 21:
            tags.append(("letdown", {"m": int(prev[-1]["pf"] - prev[-1]["pa"])}))
        if nxt:
            prime = nxt["weekday"] in ("Thursday", "Monday") or (nxt["time"] or "") >= "20:00"
            nw = wpct(nxt["opp"], week + 1)
            divbig = nxt["div"] and not me["div"] and nw is not None and nw >= 0.6
            if prime or divbig:
                when = {"Thursday": "Thursday night", "Monday": "Monday night"}.get(nxt["weekday"], "Sunday night" if prime else "")
                txt = f"{'@ ' if not nxt['home'] else 'vs '}{nxt['opp']}" + (f" on {when}" if when else " (division)")
                tags.append(("lookahead", {"nxt": txt}))
        if not me["home"] and fav in WEST and opp not in WEST and (me["time"] or "99") <= "13:05":
            tags.append(("west_early", {}))
        if me["div"] and not me["home"]:
            tags.append(("div_road", {}))
        st = 0
        for x in reversed(prev):
            if x["pf"] > x["pa"]:
                st += 1
            else:
                break
        if st >= 4:
            tags.append(("streak", {"s": st}))
        out[f"{r.away_team}@{r.home_team}"] = {
            "fav": fav, "p": round(max(ph, pa) * 100),
            "tags": [{"key": k, "label": LABEL[k], "note": NOTE[k].format(**kw)} for k, kw in tags]}
    return out


if __name__ == "__main__":
    import json
    import sys
    print(json.dumps(build(int(sys.argv[1]) if len(sys.argv) > 1 else 13), indent=1))
