"""Last pre-kickoff quote from the snapshots + result (Kalshi's own when the history file has the market, else the box score).
Box-score results only for games whose stats are in player_stats_2026 and players with a box-score line (others dropped)."""
import json, re, sys, unicodedata
import pandas as pd, numpy as np
sys.path.insert(0, "../../scripts")
D = "../../data/"
COL = {"recyd": ["receiving_yards"], "rushyd": ["rushing_yards"], "passyd": ["passing_yards"], "rec": ["receptions"],
       "rr": ["rushing_yards", "receiving_yards"], "td": ["rushing_tds", "receiving_tds"], "td2": ["rushing_tds", "receiving_tds"]}


def nm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+(jr|sr|ii|iii|iv|v)$", "", re.sub(r"[.'\-]", "", s).strip())


def load(snap):
    from kalshi_history_nfl import event_kickoff
    x = pd.read_parquet(snap)
    ko = {e: event_kickoff(e) for e in x.event.unique()}
    x["kick"] = pd.to_datetime(x.event.map(lambda e: ko[e][0] if ko[e] else None), utc=True)
    x["week"] = x.event.map(lambda e: ko[e][1] if ko[e] else np.nan)
    return x[x.kick.notna()]


def results(tk):
    """tk: one row per ticker (ticker, stat, player, event, rung, week) -> adds box (0/1/nan), kal (0/1/nan), res."""
    mk = json.load(open(D + "kalshi_history_nfl.json"))["markets"]
    tk["kal"] = tk.ticker.map(lambda t: {"yes": 1.0, "no": 0.0}.get((mk.get(t) or {}).get("result"), np.nan))
    p = pd.read_parquet(D + "player_stats_2026.parquet")
    val = {}
    for r in p[p.player_display_name.notna()].itertuples():
        K = {"LA": "LAR", "JAX": "JAC"}.get(r.team, r.team)
        val[(r.week, K, nm(r.player_display_name))] = r
    def box(r):
        code = r.event.split("-")[1][7:]
        for (a, b) in ((code[:2], code[2:]), (code[:3], code[3:])):
            for T in (a, b):
                v = val.get((r.week, T, nm(r.player)))
                if v is not None:
                    return float(sum((getattr(v, c) or 0) for c in COL[r.stat]) > r.rung)
        return np.nan
    tk["box"] = [box(r) for r in tk.itertuples()]
    # no box line in a game whose stats are in = did not play / no touch: Kalshi settled those NO (98% in weeks 12-13)
    have = {(r.week, {"LA": "LAR", "JAX": "JAC"}.get(r.team, r.team)) for r in p[["week", "team"]].drop_duplicates().itertuples()}
    ok = [any((w, e.split("-")[1][7:][:k]) in have and (w, e.split("-")[1][7:][k:]) in have for k in (2, 3)) for w, e in zip(tk.week, tk.event)]
    tk["res"] = tk.kal.fillna(tk.box).where(tk.kal.notna() | tk.box.notna() | ~np.array(ok), 0.0)
    return tk


if __name__ == "__main__":
    x = load(sys.argv[1])
    b = x[x.t < x.kick].sort_values("t").groupby("ticker").last().reset_index()
    b = results(b)
    for w in (12, 13, 14):
        y = b[b.week == w]; z = y[y.kal.notna() & y.box.notna()]
        print(w, len(y), "kal", y.kal.notna().sum(), "box", y.box.notna().sum(), "both", len(z), "agree", (z.kal == z.box).mean())
    z = b[b.kal.notna() & b.box.isna()]; print("settled without box line: n", len(z), "yes rate", z.kal.mean(), "mean ask", z.ask.mean())
    z = b[b.kal.notna() & b.box.notna() & (b.kal != b.box)]; print(z[["week", "player", "stat", "rung", "ask", "kal", "box"]].head(20).to_string())
    print(((b.kick - b.t).dt.total_seconds() / 60).describe())
    mk = json.load(open(D + "kalshi_history_nfl.json"))["markets"]
    h = b[b.ticker.isin(mk)]; a = h.ticker.map(lambda t: mk[t]["ask"]); d = h.ask - a
    print("snapshot ask vs history ask: n", d.notna().sum(), "mean diff", d.mean(), "abs", d.abs().mean(), "missing", h.ask.isna().mean(), a.isna().mean())
