"""
Static site builder for the NFL Prop Edge Board.

Run this to (re)generate docs/*.html from live nflreadpy data. This is
what a scheduled GitHub Actions job runs automatically -- see
.github/workflows/build.yml. No server runs at request time; GitHub
Pages just serves whatever this script last wrote to docs/.

Usage:
    python scripts/build.py            # refresh data from nflreadpy, then build
    python scripts/build.py --no-fetch # rebuild from the cached parquet only
    python scripts/build.py --pull-oddsapi              # + pull FanDuel moneylines AND props (uses credits)
    python scripts/build.py --pull-oddsapi-moneylines   # + pull FanDuel moneylines only (1 credit)
"""

import argparse
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import dataio  # noqa: E402
import kalshi_client  # noqa: E402
import prizepicks_client  # noqa: E402
import oddsapi_client  # noqa: E402
import team_predictions  # noqa: E402
import best5  # noqa: E402
import predictions  # noqa: E402
import calibrate  # noqa: E402
import grade  # noqa: E402
import pipeline_health  # noqa: E402
import coverage_log  # noqa: E402
import line_movement_log  # noqa: E402
import line_attach  # noqa: E402
import projection_error  # noqa: E402
import best5_vs_rest  # noqa: E402
import history_views  # noqa: E402
import svgchart  # noqa: E402

from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "docs"
TEMPLATES = Path(__file__).parent / "templates"
DATA_DIR = ROOT / "data"

NAV_PAGES = [
    ("home", "Home", "index.html"),
    ("games", "Games", "games.html"),
    ("picks", "Picks", "picks.html"),
    ("touchdowns", "Touchdowns", "touchdowns.html"),
    ("parlays", "Parlays", "parlays.html"),
    ("players", "Players", "players.html"),
    ("tipsters", "Tipsters", "tipsters.html"),
    ("history", "History", "history.html"),
]
COMING_SOON: list[str] = []
ML_MODEL_W = 0.25  # moneyline: weight on our own win probability vs FanDuel's no-vig price (see _freeze_team_predictions)


def refresh_data():
    """Pull a fresh live snapshot from nflreadpy. Requires real internet
    access (GitHub Actions runners have it; some sandboxes don't)."""
    import nflreadpy as nfl

    print("Fetching live player stats...")
    nfl.load_player_stats([2026]).write_parquet(DATA_DIR / "player_stats_2026.parquet")
    print("Fetching live injuries...")
    nfl.load_injuries([2026]).write_parquet(DATA_DIR / "injuries_2026.parquet")
    print("Fetching live schedule...")
    nfl.load_schedules([2026]).write_parquet(DATA_DIR / "schedules_2026.parquet")
    try:  # snap counts: lets the Tipsters page tell "played, 0 catches" from "didn't play" (nfl-update-18)
        print("Fetching snap counts...")
        nfl.load_snap_counts([2026]).write_parquet(DATA_DIR / "snap_counts_2026.parquet")
    except Exception as e:  # noqa: BLE001
        print(f"Snap counts failed (kept the old file): {e}")
    # Historical stats (for Teams/Matchups) change slowly -- only refetch
    # if we don't already have a cached copy, to save a bigger pull on
    # every scheduled run.
    hist_path = DATA_DIR / "player_stats_historical.parquet"
    if not hist_path.exists():
        print("Fetching historical player stats (2023-2025, one-time pull)...")
        nfl.load_player_stats([2023, 2024, 2025]).write_parquet(hist_path)


STAT_SHORT = {"passing_yards": "PASS YDS", "rushing_yards": "RUSH YDS", "receiving_yards": "REC YDS", "receptions": "REC",
              "any_td": "ANY TD"}
STAT_PAGE = {"passing_yards": "picks.html#passing", "rushing_yards": "picks.html#rushing",
             "receiving_yards": "picks.html#receiving", "receptions": "picks.html#receptions", "any_td": "touchdowns.html"}


def _games_page(fd_games) -> dict:
    import polars as pl
    sched = dataio.load_schedule()
    open_weeks = sched.filter(pl.col("result").is_null())["week"].to_list()
    if not open_weeks:
        return {"week": None, "games": []}
    week = min(open_weeks)
    inj = dataio.load_injuries()
    team_col = "team" if "team" in inj.columns else "club_code"
    out_by_team = {}
    if inj.height:
        latest = inj.filter(pl.col("week") == inj["week"].max())
        for r in latest.filter(pl.col("report_status").is_in(["Out", "Doubtful"])).iter_rows(named=True):
            out_by_team.setdefault(r[team_col], []).append(
                {"name": r.get("full_name") or r.get("player_name") or "?", "pos": r.get("position"),
                 "status": r.get("report_status")})
    preds = [p for p in predictions.load_predictions().values() if p["week"] == week]
    games = []
    for row in sched.filter(pl.col("week") == week).sort(["gameday", "gametime"]).iter_rows(named=True):
        home, away = row["home_team"], row["away_team"]
        props = []
        for p in preds:
            if p["team"] not in (home, away) or p.get("market_line") is None or p.get("call") not in ("OVER", "UNDER"):
                continue
            props.append({**p, "short": STAT_SHORT.get(p["stat"], p["stat"]), "page": STAT_PAGE.get(p["stat"], "index.html"),
                          "best5": bool(p.get("best5_tags")),
                          "gap": abs((p.get("projected") or 0) - p["market_line"]) / max(1.0, p["market_line"])})
        props.sort(key=lambda p: (not p["best5"], -p["gap"]))
        final = row.get("result") is not None
        games.append({
            "home": home, "away": away, "home_badge": dataio.team_badge(home), "away_badge": dataio.team_badge(away),
            "start_str": dataio.format_game_time(row.get("gameday"), row.get("gametime")),
            "final": final, "home_score": row.get("home_score"), "away_score": row.get("away_score"),
            "proj": dataio.project_matchup(home, away),
            "odds": oddsapi_client.odds_for_game(fd_games, home, away) or {},
            "picks": team_predictions.predictions_for_game(home, away, week),
            "injuries": {t: out_by_team.get(t, []) for t in (away, home)},
            "props": props, "roof": (row.get("roof") or ""),
        })
    try:
        import news_nfl
        news = news_nfl.page(week)
    except Exception:  # noqa: BLE001
        news = None
    return {"week": week, "games": games, "news": news,
            "track": {m: team_predictions.track_record(m) for m in team_predictions.MARKETS}}


def build(oddsapi_mode: str | None = None):
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)))
    env.globals["line_chart"] = svgchart.line_chart
    env.globals["bar_chart_with_threshold"] = svgchart.bar_chart_with_threshold
    try:  # honest numbers for the cards: real hit rate by stat & side, and how lines moved after our picks
        env.globals["pick_rec"] = grade.pick_records()
        env.globals["clv"] = grade.clv_summary()
    except Exception as e:  # noqa: BLE001
        print(f"Pick records failed: {e}")
        env.globals["pick_rec"], env.globals["clv"] = {}, None
    try:  # nfl-update-25: "-154 = 61% · WON 60%" price-vs-history tags, and trap-spot tags on game cards
        import pricehits_nfl
        pricehits_nfl.load()
        env.globals["ph"] = pricehits_nfl.lookup
    except Exception as e:  # noqa: BLE001
        print(f"Price hits failed: {e}")
        env.globals["ph"] = lambda *a, **k: None
    build_time = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    # A URL-safe, ever-changing value tied to this exact build -- used
    # as a query-string cache-buster on static/style.css so every real
    # rebuild forces browsers to fetch the new CSS instead of reusing a
    # cached older one. Unix timestamp is simplest and always increases.
    cache_bust = str(int(datetime.now(timezone.utc).timestamp()))

    common = {
        "nav_pages": NAV_PAGES,
        "coming_soon": COMING_SOON,
        "build_time": build_time,
        "cache_bust": cache_bust,
    }

    DOCS.mkdir(exist_ok=True)
    (DOCS / ".nojekyll").touch()  # tell GitHub Pages not to run Jekyll on this

    # Remove stale pages that are no longer part of the site (e.g. kicking,
    # dropped as unreliable to project honestly) so they don't linger as
    # orphaned, unlinked URLs.
    stale = (DOCS / "kicking.html",)
    for f in stale:
        if f.exists():
            f.unlink()
            print(f"removed stale {f.name}")

    # Kalshi: real public API, scoped to touchdown + game-level props only
    # (player yardage props are PrizePicks' lane -- see prizepicks_client.py
    # once that's added). Fails soft -- see kalshi_client.py docstring.
    print("Fetching Kalshi touchdown/game props...")
    kalshi_data = kalshi_client.fetch_nfl_touchdown_and_game_props()
    if kalshi_data["error"]:
        print(f"WARNING: Kalshi fetch failed ({kalshi_data['error']}); site builds without it.")
    else:
        diag = kalshi_data["diagnostics"]
        print(f"Kalshi: found {diag.get('total_touchdown_props_found', 0)} TD props, "
              f"{diag.get('total_game_props_found', 0)} game props "
              f"(showing top {len(kalshi_data['touchdown_props'])}/{len(kalshi_data['game_props'])} by volume).")
        print(f"Kalshi quoted markets: {diag.get('touchdown_props_with_a_quote', 0)} TD, "
              f"{diag.get('game_props_with_a_quote', 0)} game (out of the totals above -- "
              f"the rest are real listed markets with no price quoted yet).")
    print(f"Kalshi per-series results: {kalshi_data['diagnostics']['per_series']}")
    import json
    (DATA_DIR / "kalshi_raw.json").write_text(json.dumps(kalshi_data, indent=2))
    # nfl-update-19: every open Kalshi player rung (yards, receptions, rush+rec, TDs) for the 3x slip / Best 5 on Kalshi
    kalshi_ladders = kalshi_client.fetch_nfl_player_ladders()
    print(f"Kalshi player ladders: {len(kalshi_ladders['legs'])} rungs {kalshi_ladders['per_series']}")
    if kalshi_ladders["legs"] or not (DATA_DIR / "kalshi_ladders_nfl.json").exists():
        (DATA_DIR / "kalshi_ladders_nfl.json").write_text(json.dumps(kalshi_ladders, separators=(",", ":")))

    # Known Kalshi <-> nflreadpy team-code mismatches. Defined here
    # (right after kalshi_data exists) rather than near its first use,
    # since it's needed by two separate places later in this function:
    # the existing per-game Matchups loop, and the new Moneyline page.
    KALSHI_TEAM_ALIAS = {"LA": "LAR"}

    def kalshi_moneyline_for_game(home_team: str, away_team: str) -> dict | None:
        """
        Real Kalshi KXNFLGAME (moneyline) prices for one specific game,
        matched by real ticker substring + suffix (e.g.
        'KXNFLGAME-26SEP14DENKC-KC' -> this record is for KC winning).
        Independent of FanDuel entirely -- returns None honestly if
        Kalshi hasn't listed or quoted this market for this game yet.
        """
        away_code = KALSHI_TEAM_ALIAS.get(away_team, away_team)
        home_code = KALSHI_TEAM_ALIAS.get(home_team, home_team)
        by_team = {}
        for m in kalshi_data["game_props"]:
            if m.get("series_ticker") != "KXNFLGAME":
                continue
            ticker = m.get("ticker") or ""
            if away_code not in ticker or home_code not in ticker:
                continue
            team_suffix = ticker.rsplit("-", 1)[-1]
            if team_suffix == home_code:
                by_team["home"] = m
            elif team_suffix == away_code:
                by_team["away"] = m
        if not by_team:
            return None
        home_m, away_m = by_team.get("home"), by_team.get("away")
        return {
            "home_price_pct": home_m["implied_pct"] if home_m else None,
            "away_price_pct": away_m["implied_pct"] if away_m else None,
            "home_decimal_odds": home_m.get("decimal_odds") if home_m else None,
            "away_decimal_odds": away_m.get("decimal_odds") if away_m else None,
            "home_volume": home_m.get("volume") if home_m else None,
            "away_volume": away_m.get("volume") if away_m else None,
        }

    # PrizePicks: unofficial, no key needed, but a documented risk of
    # datacenter-IP blocking (see prizepicks_client.py docstring). Fails
    # soft exactly like Kalshi. Matched against our OWN known 2026
    # roster rather than trusting an unverified league_id.
    print("Fetching PrizePicks player props...")
    pp_data = prizepicks_client.fetch_nfl_player_props()
    _pp_now = datetime.now(timezone.utc)
    if pp_data["error"] or not pp_data["props"]:
        # PrizePicks sometimes doesn't answer GitHub's servers for a build or two ("no leagues returned"). Don't let
        # one bad fetch blank every pick card: keep using the last good lines if they're under 36 hours old.
        print(f"WARNING: PrizePicks fetch failed ({pp_data['error'] or 'no props'}).")
        try:
            _last = json.loads((DATA_DIR / "prizepicks_raw.json").read_text())
            _at = _last.get("fetched_at")
            _age = (_pp_now - datetime.fromisoformat(_at)).total_seconds() / 3600 if _at else 0
            if _last.get("props") and not _last.get("error") and _age < 36:
                print(f"Using the last good PrizePicks lines ({_at or 'previous build'}, {_age:.1f}h old).")
                pp_data = _last
        except Exception as e:  # noqa: BLE001
            print(f"No usable earlier PrizePicks lines: {e}")
    else:
        pp_data["fetched_at"] = _pp_now.isoformat()
        print(f"PrizePicks diagnostics: {pp_data['diagnostics']}")
    if pp_data.get("fetched_at"):   # only good pulls overwrite the saved lines
        (DATA_DIR / "prizepicks_raw.json").write_text(json.dumps(pp_data, indent=2))
    pp_props = pp_data["props"]
    pp_error = pp_data["error"]

    # --- FanDuel lines via The Odds API (moneylines + player props) ---
    # A licensed aggregator on a 500-credit/month free plan, so this is
    # NOT fetched on every build. oddsapi_mode is set only by the scheduled
    # weekly workflows:
    #   "all"        -> moneylines (1 credit) + player props (~4 credits per game)
    #   "moneylines" -> moneylines only (1 credit)
    #   None         -> no API call at all; render from the last cached pull.
    # That last case covers the every-20-minutes odds refresh, which is why
    # cached data lives in data/ and is drawn from here on every build.
    # A failed or empty pull never overwrites the last good cached data.
    ML_PATH = DATA_DIR / "oddsapi_moneylines.json"
    PROPS_PATH = DATA_DIR / "oddsapi_props.json"

    def _load_cached_json(path):
        try:
            return json.loads(path.read_text()) if path.exists() else None
        except Exception:
            return None

    if oddsapi_mode:
        print("Pulling FanDuel moneylines from The Odds API (1 credit)...")
        ml_pull = oddsapi_client.fetch_moneylines()
        if ml_pull["error"]:
            print(f"WARNING: FanDuel moneyline pull failed ({ml_pull['error']}); keeping last cached data, "
                  "and skipping the player-props pull rather than risk spending credits on a broken key/quota.")
        else:
            ML_PATH.write_text(json.dumps(ml_pull, indent=2))
            d = ml_pull["diagnostics"]
            print(f"FanDuel moneylines: {d['games_with_fanduel_line']}/{d['games_returned']} upcoming games have a "
                  f"FanDuel line (book mode: {ml_pull['book_mode']}).")

            if oddsapi_mode == "all":
                usage = d.get("usage") or {}
                print("Pulling FanDuel player props from The Odds API (real per-game credit cost)...")
                props_pull = oddsapi_client.fetch_player_props(
                    book_mode=ml_pull["book_mode"], remaining_credits=usage.get("requests_remaining"))
                pd_ = props_pull["diagnostics"]
                print(f"FanDuel props diagnostics: {pd_}")
                if props_pull["error"]:
                    print(f"WARNING: FanDuel player-props pull failed ({props_pull['error']}); keeping last cached data.")
                elif not props_pull["lines"]:
                    print("FanDuel has no player props posted for the upcoming games yet; keeping last cached data.")
                else:
                    PROPS_PATH.write_text(json.dumps(props_pull, indent=2))
        latest = oddsapi_client.current_usage()
        if latest:
            print(f"The Odds API credits: {latest['requests_used']} used, {latest['requests_remaining']} remaining this month.")

    ml_cache = _load_cached_json(ML_PATH)
    props_cache = _load_cached_json(PROPS_PATH)
    # Drop anything whose game has already kicked off, so a cached line from
    # last week can never be displayed against this week's game.
    fd_games = oddsapi_client.upcoming_only((ml_cache or {}).get("games", []))

    # --- Real team-market predictions (moneyline, spread, total). Scope
    # is every real unplayed schedule game that FanDuel actually has data
    # for right now -- NOT "next unplayed week" by itself, which can be
    # stale (a game whose real kickoff has passed but whose real
    # schedule `result` hasn't posted yet still counts as "unplayed" by
    # that field alone; gating on real FanDuel data naturally excludes
    # it, the same honest behavior as the player-prop side of the site).
    def _freeze_team_predictions():
        sched_unplayed = dataio.load_schedule().filter(pl.col("result").is_null())
        frozen = 0
        for row in sched_unplayed.iter_rows(named=True):
            home, away, week = row["home_team"], row["away_team"], row["week"]
            odds = oddsapi_client.odds_for_game(fd_games, home, away)
            if not odds:
                continue
            proj = dataio.project_matchup(home, away)
            signals = dataio.team_matchup_signals(home, away, gameday=row.get("gameday"), week=week)
            reason = dataio.team_reason_text(home, away, None, proj, signals)

            if odds.get("moneyline"):
                fd_home_prob = oddsapi_client.no_vig_pair(
                    odds["moneyline"]["home_price"], odds["moneyline"]["away_price"])[0]
                # Blended with FanDuel's no-vig price (Nov 6 2026): when the model alone disagreed with the
                # betting favorite it was right 4 of 18 times; 25% model / 75% market went 45/73 (61.6%) on the
                # graded weeks vs 37/73 for the model alone. Same lesson as the NBA site: the price knows a lot.
                win_p = (round(ML_MODEL_W * proj["home_win_prob"] + (1 - ML_MODEL_W) * 100 * fd_home_prob, 1)
                         if fd_home_prob is not None else proj["home_win_prob"])
                our_call = "HOME" if win_p >= 50 else "AWAY"
                if team_predictions.freeze_team_prediction(
                    away, home, week, "team_moneyline", our_call, win_p,
                    round(fd_home_prob * 100, 1) if fd_home_prob is not None else None,
                    "fanduel", signals, reason=reason,
                ):
                    frozen += 1

            if odds.get("spread"):
                # FIXED Nov 6 2026: the call used to ignore the line (HOME whenever we had the home team winning,
                # even when it was giving 11.5). Home covers when margin + home spread > 0, so we take HOME when
                # our projected margin beats the spread. Re-checked on the graded weeks: 37/72 vs 30/74.
                # Jan 1 2027: the side comes from the EPA spread margin (dataio.project_matchup docstring).
                our_call = "HOME" if proj["spread_margin"] + odds["spread"]["home_point"] > 0 else "AWAY"
                spread_reason = (f"EPA/play spread model projects a {proj['spread_margin']:+.1f}-point home margin "
                                 f"(points model: {proj['projected_margin']:+.1f}). {reason}")
                key_note = dataio.spread_key_number_flag(odds["spread"]["home_point"])
                if key_note:
                    spread_reason = f"{reason} FanDuel's real line is {key_note}."
                if team_predictions.freeze_team_prediction(
                    away, home, week, "team_spread", our_call, proj["spread_margin"],
                    odds["spread"]["home_point"], "fanduel", signals, reason=spread_reason,
                    extra={"pts_margin": proj["projected_margin"], "spread_model": proj["spread_model"],
                           "pts_call": "HOME" if proj["projected_margin"] + odds["spread"]["home_point"] > 0 else "AWAY"},
                ):
                    frozen += 1

            if odds.get("total"):
                our_call = "OVER" if proj["projected_total"] >= odds["total"]["point"] else "UNDER"
                if team_predictions.freeze_team_prediction(
                    away, home, week, "team_total", our_call, proj["projected_total"],
                    odds["total"]["point"], "fanduel", signals, reason=reason,
                ):
                    frozen += 1
        return frozen

    import polars as pl  # noqa: E402 (local import: build.py doesn't otherwise touch polars directly)
    n_team_frozen = _freeze_team_predictions()
    try:  # open picks frozen under the old spread / moneyline rules get the fixed rule, before kickoff only
        _sched_fix, _now_fix = dataio.load_schedule(), datetime.now(timezone.utc)

        def _started(p):
            ko = line_attach._kickoff_utc(p["home_team"], p["week"], _sched_fix)
            return ko is None or _now_fix >= ko
        print(f"Game-pick rule fix: {team_predictions.apply_rule_fix(_started, ML_MODEL_W)} open pick(s) re-decided")
        print(f"Spread EPA switch: {team_predictions.apply_spread_epa(_started, dataio.project_matchup)} open spread pick(s) re-decided")
    except Exception as e:  # noqa: BLE001
        print(f"Game-pick rule fix failed: {e}")
    print(f"Froze {n_team_frozen} new team-market prediction(s) this build "
          f"({len(team_predictions.load_team_predictions())} total on file).")

    team_grade_result = team_predictions.grade_all(dataio.load_schedule())
    print(f"Team-market grading: {team_grade_result['newly_graded']} newly graded, "
          f"{team_grade_result['still_pending']} still pending a final score.")
    team_track = {m: team_predictions.track_record(m) for m in team_predictions.MARKETS}
    print(f"Team-market track record so far: {team_track}")
    team_signal_effectiveness = team_predictions.signal_effectiveness()
    print(f"Team-market signal effectiveness: {team_signal_effectiveness}")
    team_best_picks = team_predictions.best_picks_by_market(limit_per_market=3)
    team_market_history = {m: team_predictions.market_track_record(m) for m in team_predictions.MARKETS}

    # --- Dedicated Moneyline page: every real unplayed schedule game
    # with a real moneyline from FanDuel and/or Kalshi, side by side.
    # Independent sources -- a game missing one still shows the other,
    # never a fabricated stand-in for whichever side is silent.
    moneyline_games = []
    for row in dataio.load_schedule().filter(pl.col("result").is_null()).sort(["gameday", "gametime"]).iter_rows(named=True):
        home, away = row["home_team"], row["away_team"]
        fd = oddsapi_client.odds_for_game(fd_games, home, away)
        fd_ml = fd["moneyline"] if fd else None
        kalshi_ml = kalshi_moneyline_for_game(home, away)
        our_pick = team_predictions.predictions_for_game(home, away, row["week"]).get("team_moneyline")
        if not fd_ml and not kalshi_ml:
            continue
        moneyline_games.append({
            "home_team": home, "away_team": away, "week": row["week"],
            "home_badge": dataio.team_badge(home), "away_badge": dataio.team_badge(away),
            "gameday": row.get("gameday"), "gametime": row.get("gametime"),
            "start_str": dataio.format_game_time(row.get("gameday"), row.get("gametime")),
            "fanduel": fd_ml, "kalshi": kalshi_ml, "our_pick": our_pick,
        })
    print(f"Moneyline page: {len(moneyline_games)} real game(s) with a real FanDuel and/or Kalshi moneyline.")

    # --- Games page (ported from the NBA site, Nov 2026): one card per game this week -- our projected
    # score, FanDuel's lines, our three game picks, injuries, and every player pick in that game.
    games_page = _games_page(fd_games)
    try:
        import trapspots_nfl
        _traps = trapspots_nfl.build(games_page["week"])
        for _g in games_page["games"]:
            _g["trap"] = _traps.get(f"{_g['away']}@{_g['home']}")
        games_page["trap_tested"] = trapspots_nfl.TESTED
    except Exception as e:  # noqa: BLE001
        print(f"Trap spots failed: {e}")
    print(f"Games page: week {games_page['week']}, {len(games_page['games'])} game(s).")
    # NBA-style tabs: game picks with chances + price checks, Edges (Kalshi vs FanDuel), live tracker
    try:
        import edges_nfl
        import games_nfl
        _sched = dataio.load_schedule()
        _ng = edges_nfl.grade(_sched)
        games_page["x"] = games_nfl.build(games_page, fd_games, _sched,
                                          kalshi_data.get("game_all") or kalshi_data.get("game_props") or [])
        _ed = games_page["x"]["edges"]
        print(f"Edges: {len(_ed.get('edges', []))} +EV, {len(_ed.get('arbs', []))} arbitrage, "
              f"{len(_ed.get('middles', []))} middles ({_ed.get('checked', 0)} checked, {_ed.get('stale_fd', 0)} games with old "
              f"FanDuel prices skipped); {_ed.get('recorded_new', 0)} newly recorded, {_ng} graded.")
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        games_page["x"] = None
    # Player Lab (nfl-update-22): one page per player with a pick or a Kalshi rung this week
    try:
        import players_nfl
        players_lab = players_nfl.build(games_page["week"])
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        players_lab = None
    # header search (every page): this week's players -> their Player Lab page (else their game card on the Games tab)
    _pslug = {p["name"]: (p["slug"], p["team"]) for p in (players_lab or {}).get("pages", [])}
    _idx = {(p["player"], f"games.html#g-{g['away']}-{g['home']}", p["team"])
            for g in games_page["games"] for p in g["props"] if p["player"] not in _pslug}
    _idx |= {(n, s, t) for n, (s, t) in _pslug.items()}
    _idx = sorted(_idx)
    import json as _pjson
    (DOCS / "static" / "players.js").write_text("window.PE_PLAYERS=" + _pjson.dumps([list(x) for x in _idx], separators=(",", ":")) + ";\n")

    fd_lines = oddsapi_client.upcoming_only((props_cache or {}).get("lines", []))
    known_player_names = (
        set(dataio.load_stats()["player_display_name"].to_list())
        | set(dataio.load_historical_stats()["player_display_name"].to_list())
    )
    fanduel_props, fd_name_stats = oddsapi_client.canonicalize_props(
        oddsapi_client.lines_to_props(fd_lines), known_player_names)
    fanduel_prices, _ = oddsapi_client.canonicalize_props(
        oddsapi_client.lines_to_prices(fd_lines), known_player_names)

    def _pulled_label(ts):
        try:
            return datetime.strptime(ts, "%Y-%m-%d %H:%M UTC").strftime("%a %-m/%-d")
        except Exception:
            return None

    fanduel_pulled_label = _pulled_label((props_cache or {}).get("pulled_at"))
    oddsapi_status = {
        "has_moneyline_cache": ml_cache is not None,
        "moneyline_pulled_label": _pulled_label((ml_cache or {}).get("pulled_at")),
        "has_props_cache": props_cache is not None,
    }
    print(f"FanDuel (cached): {len(fd_games)} upcoming moneyline game(s), {len(fd_lines)} prop line(s) "
          f"for {len(fanduel_props)} player(s); name matching {fd_name_stats}.")

    # --- Matchups: single next date, with per-game Kalshi props attached ---
    matchups_data = dataio.matchups_for_next_date()
    standings = dataio.team_standings()
    full_team_stats = dataio.team_full_stats()

    def kalshi_props_for_game(game: dict) -> list[dict]:
        """Filters the full Kalshi game_props list down to just the two
        teams in this specific game, matching by ticker substring (e.g.
        'KXNFLGAME-26SEP14DENKC-KC' contains both 'DENKC' concatenated
        and the single-team suffix). Uses each game's Kalshi-aliased team
        codes so the known LA/LAR mismatch doesn't silently drop matches.

        Also classifies each KXNFLTOTAL record as a combined "game" total
        or a specific "team" total -- Kalshi bundles both under the same
        series/event (e.g. "Over 44.5 points scored" alongside "Houston
        over 21.5 points scored"), and the only reliable way to tell them
        apart is that a team-total market's title names a specific city,
        while the combined one doesn't."""
        away, home = game["kalshi_away_code"], game["kalshi_home_code"]
        away_city = dataio.TEAM_CITY.get(game["away_team"], game["away_team"])
        home_city = dataio.TEAM_CITY.get(game["home_team"], game["home_team"])
        out = []
        for m in kalshi_data["game_props"]:
            ticker = m.get("ticker") or ""
            if away not in ticker or home not in ticker:
                continue
            record = dict(m)
            if record.get("series_ticker") == "KXNFLTOTAL":
                title = record.get("market_title") or ""
                if away_city in title or home_city in title:
                    record["total_scope"] = "team"
                else:
                    record["total_scope"] = "game"
            out.append(record)
        return out

    # Known Kalshi <-> nflreadpy team-code mismatches -- same alias
    # dataio.matchups_for_next_date() uses internally, needed again here
    # since this builds its own game dicts for the dedicated Moneyline
    # page (which covers every real upcoming game, not just the single
    # next date matchups_data is scoped to).
    for g in matchups_data["games"]:
        g["kalshi_props"] = kalshi_props_for_game(g)
        # Real FanDuel moneyline for this exact game, or None -- shown
        # honestly as "no line" rather than ever being estimated.
        g["fanduel_odds"] = oddsapi_client.odds_for_game(fd_games, g["home_team"], g["away_team"])
        # Real frozen predictions for this specific game (per-game "Our
        # Pick" display) -- read from what team-market freezing already
        # wrote above, never recomputed here.
        g["our_picks"] = team_predictions.predictions_for_game(g["home_team"], g["away_team"], g["week"])

    # --- Vegas-implied game environment: real Kalshi Team Total markets,
    # where quoted, feeding a final adjustment layer onto every
    # projection. Applied to both the Matchups page's players AND the
    # individual stat pages' "next game" projections (see below, after
    # the leader rows are computed), using the SAME implied totals so
    # every page agrees with every other page.
    import re

    def extract_implied_team_total(kalshi_props_for_game_, team_city):
        """Finds the threshold whose implied probability is closest to
        50% among this team's real Kalshi Team Total markets -- that
        threshold IS the market's implied point total, the same
        convention a sportsbook's own total line uses."""
        candidates = []
        for m in kalshi_props_for_game_:
            if m.get("total_scope") != "team":
                continue
            if team_city not in (m.get("market_title") or ""):
                continue
            if m.get("implied_pct") is None:
                continue
            match = re.search(r"(\d+\.?\d*)", m.get("market_title") or "")
            if not match:
                continue
            candidates.append((abs(m["implied_pct"] - 50), float(match.group(1))))
        if not candidates:
            return None
        candidates.sort(key=lambda c: c[0])
        return candidates[0][1]

    league_avg_points = dataio.league_avg_team_points_per_game()
    implied_team_totals: dict[str, float] = {}
    implied_total_source: dict[str, str] = {}
    for g in matchups_data["games"]:
        away_city = dataio.TEAM_CITY.get(g["away_team"], g["away_team"])
        home_city = dataio.TEAM_CITY.get(g["home_team"], g["home_team"])
        implied_team_totals[g["away_team"]] = extract_implied_team_total(g["kalshi_props"], away_city)
        implied_team_totals[g["home_team"]] = extract_implied_team_total(g["kalshi_props"], home_city)
        for _t in (g["away_team"], g["home_team"]):
            if implied_team_totals[_t] is not None:
                implied_total_source[_t] = "kalshi"
        # Fallback: FanDuel's real spread + total imply each team's score.
        # One source per team (Kalshi wins when it has a real quote), so the
        # two never stack; the source is recorded for later effectiveness checks.
        _fd = g.get("fanduel_odds") or {}
        _sp, _tot = (_fd.get("spread") or {}), (_fd.get("total") or {})
        _derived = dataio.implied_team_totals_from_lines(_sp.get("home_point"), _tot.get("point"))
        if _derived is not None:
            if implied_team_totals[g["home_team"]] is None:
                implied_team_totals[g["home_team"]] = _derived[0]
                implied_total_source[g["home_team"]] = "fanduel_derived"
            if implied_team_totals[g["away_team"]] is None:
                implied_team_totals[g["away_team"]] = _derived[1]
                implied_total_source[g["away_team"]] = "fanduel_derived"
        for p in g["players"]:
            env_factor = dataio.environment_factor(implied_team_totals.get(p["team"]), league_avg_points)
            env_factor["source"] = implied_total_source.get(p["team"])
            p["projection"]["environment_factor"] = env_factor
            p["projection"]["projected"] = round(p["projection"]["projected"] * env_factor["factor"], 1)

    # The matchups loop above only covers the single nearest date, but the
    # stat pages project every team's next game. Cover every other unplayed
    # game that has a real FanDuel spread + total too, still never overriding
    # a team that already has a real Kalshi quote (one source per team).
    for _row in dataio.load_schedule().filter(pl.col("result").is_null()).sort(["gameday"]).iter_rows(named=True):
        _h, _a = _row["home_team"], _row["away_team"]
        if implied_team_totals.get(_h) is not None and implied_team_totals.get(_a) is not None:
            continue
        _fd = oddsapi_client.odds_for_game(fd_games, _h, _a) or {}
        _derived = dataio.implied_team_totals_from_lines(
            (_fd.get("spread") or {}).get("home_point"), (_fd.get("total") or {}).get("point"))
        if _derived is None:
            continue
        if implied_team_totals.get(_h) is None:
            implied_team_totals[_h] = _derived[0]
            implied_total_source[_h] = "fanduel_derived"
        if implied_team_totals.get(_a) is None:
            implied_team_totals[_a] = _derived[1]
            implied_total_source[_a] = "fanduel_derived"

    quoted_environments = sum(1 for v in implied_team_totals.values() if v is not None)
    _n_k = sum(1 for s in implied_total_source.values() if s == "kalshi")
    _n_f = sum(1 for s in implied_total_source.values() if s == "fanduel_derived")
    print(f"Vegas-implied game environment: {quoted_environments}/{len(implied_team_totals)} team(s) covered ({_n_k} real Kalshi Team Total, {_n_f} derived from FanDuel spread+total).")

    # --- Freeze real predictions (one per player/stat/week, never
    # overwritten) using the real PrizePicks line as the market side.
    # This is what makes the History page's grading meaningful -- a
    # prediction with no real market line gets frozen too (so we can
    # still show the projection), but never gets a call/edge, since
    # there's nothing real to grade it against.
    STAT_TO_POSITION = {"passing_yards": "QB", "rushing_yards": "RB", "receiving_yards": "WR", "receptions": "WR"}

    def _signals_snapshot(projection: dict, row: dict | None = None) -> dict:
        """Real snapshot of which context signals were active at freeze
        time, from whatever the projection (and now, the matchups player
        row itself) carries -- used later by grade.py to check whether
        picks tagged with a given signal actually hit more or less often
        than picks without it."""
        snap = {}
        inj = projection.get("injury_factor") or {}
        if inj.get("status"):
            snap["injury_flagged"] = inj["status"]
        rf = projection.get("opponent_recent_form")
        if rf:
            snap["opponent_recent_form"] = rf["direction"]
        if row:
            ut = row.get("usage_trend")
            if ut:
                snap["usage_trend"] = ut["direction"]
            tst = row.get("target_share_trend")
            if tst:
                snap["target_share_trend"] = tst["direction"]
            if row.get("opportunity_signal"):
                snap["opportunity_signal"] = True
        return snap

    def _pick_line(player: str, stat: str):
        """(line, source): PrizePicks first, FanDuel only when PrizePicks has
        none, so the two are never mixed within one pick."""
        pp = pp_props.get(player, {}).get(stat)
        if pp is not None:
            return pp, "prizepicks"
        fd = fanduel_props.get(player, {}).get(stat)
        if fd is not None:
            return fd, "fanduel"
        return None, None

    frozen_count = 0
    for g in matchups_data["games"]:
        for p in g["players"]:
            market_line, line_source = _pick_line(p["player"], p["stat_col"])
            m_prob = None
            if market_line is not None:
                std_dev = dataio.player_std_dev(p["player"], p["stat_col"], STAT_TO_POSITION.get(p["stat_col"], "WR"))
                m_prob = dataio.model_prob_over(p["projection"]["projected"], market_line, std_dev)
            wrote = predictions.freeze_prediction(
                player=p["player"], team=p["team"], opponent=p["opponent"],
                week=g["week"],
                stat=p["stat_col"], projected=p["projection"]["projected"],
                tier_label=p["projection"]["tier"]["label"],
                market_line=market_line,
                market_source=line_source,
                model_prob=m_prob,
                signals=_signals_snapshot(p["projection"], p),
            )
            if wrote:
                frozen_count += 1
    print(f"Froze {frozen_count} new prediction(s) this build.")
    matched_count = sum(
        1 for g in matchups_data["games"] for p in g["players"]
        if pp_props.get(p["player"], {}).get(p["stat_col"]) is not None
    )
    total_this_build = sum(len(g["players"]) for g in matchups_data["games"])
    pipeline_health.log_health(total_this_build, matched_count, len(predictions.load_predictions()))

    # Real, live 2026 cushion-based coverage-tendency proxy, logged
    # once per team per week -- not verified yet (real 2026 man/zone
    # charting isn't released by nflverse, checked and confirmed), but
    # gives an honest trail to check it against once that real data
    # does land.
    n_logged = coverage_log.log_all_teams(list(dataio.TEAM_CONFERENCE.keys()), dataio.team_cushion_profile_2026)
    print(f"Logged coverage proxy for {n_logged} team(s) this build.")

    # --- Grade any predictions whose games have now finished ---
    migrated = predictions.migrate_stale_tiers()
    if migrated:
        print(f"Migrated {migrated} prediction(s) from the old flat tier label to real career-based tiers.")
    grade_result = grade.grade_all()
    print(f"Grading: {grade_result['newly_graded']} newly graded, "
          f"{grade_result['total_pending']} still pending a final score.")
    accuracy = grade.accuracy_summary()

    # --- Recalibrate from graded history for the NEXT build to use.
    # Same lag-by-one-cycle pattern as the MLB site's run_daily.py: THIS
    # build's projections already used whatever calibration.json existed
    # from the previous build (project_stat() reads it at call time,
    # earlier in this same build, before fresh grading happened) --
    # recalibrating now, after fresh grading, produces the corrected
    # file the NEXT build will read. Gated by MIN_SAMPLE the same way
    # everywhere else on this site is; "insufficient data" is a real,
    # honest, expected status early in a season, not a bug. ---
    calibration_result = calibrate.run()
    active_bias_tiers = sum(
        1 for stat_cal in calibration_result["bias"].values()
        for tier_cal in stat_cal.values() if tier_cal.get("status") == "active"
    )
    print(f"Calibration: {active_bias_tiers} stat/tier combination(s) have enough graded "
          f"history (MIN_SAMPLE={dataio.MIN_SAMPLE}) to apply a real bias correction.")

    # --- Best 5: real edge between our projections and real market lines ---
    passing_rows = dataio.passing_leaders()
    receiving_rows = dataio.receiving_leaders()
    receptions_rows = dataio.receptions_leaders()
    rushing_rows = dataio.rushing_leaders()
    touchdown_rows = dataio.touchdown_leaders()

    fd_row_hits = sum(
        1 for rows_, stat_ in ((passing_rows, 'passing_yards'), (receiving_rows, 'receiving_yards'),
                               (receptions_rows, 'receptions'), (rushing_rows, 'rushing_yards'))
        for r_ in rows_ if fanduel_props.get(r_['player'], {}).get(stat_) is not None
    )
    fd_row_total = len(passing_rows) + len(receiving_rows) + len(receptions_rows) + len(rushing_rows)
    print(f"FanDuel line matched for {fd_row_hits}/{fd_row_total} stat-page rows.")

    # Why did the rest not match? Separate "FanDuel doesn't price this stat for
    # him" from "FanDuel doesn't list him at all" from a likely name mismatch,
    # so a naming bug can be told apart from simple lack of coverage.
    def _name_key(n):
        parts = (n or "").lower().replace(".", "").split()
        return (parts[0][:1] if parts else "", parts[-1] if parts else "")

    _fd_by_key = {}
    for _n in fanduel_props:
        _fd_by_key.setdefault(_name_key(_n), []).append(_n)

    fd_unmatched = []
    for rows_, stat_ in ((passing_rows, 'passing_yards'), (receiving_rows, 'receiving_yards'),
                         (receptions_rows, 'receptions'), (rushing_rows, 'rushing_yards')):
        for r_ in rows_:
            if fanduel_props.get(r_['player'], {}).get(stat_) is not None:
                continue
            if r_['player'] in fanduel_props:
                why = "FanDuel prices this player, but not this stat"
            else:
                near = [n for n in _fd_by_key.get(_name_key(r_['player']), []) if n != r_['player']]
                why = (f"possible name mismatch: FanDuel has '{near[0]}'" if near
                       else "FanDuel lists no props for this player")
            fd_unmatched.append({"player": r_['player'], "team": r_.get('team'), "stat": stat_, "why": why})
    _why_counts = {}
    for u in fd_unmatched:
        _k = u["why"].split(":")[0]
        _why_counts[_k] = _why_counts.get(_k, 0) + 1
    print(f"FanDuel unmatched breakdown: {_why_counts}")
    for u in fd_unmatched:
        print(f"  FD unmatched | {u['player']} ({u['team']}) | {u['stat']} | {u['why']}")
    import json as _json
    (DATA_DIR / "fanduel_unmatched.json").write_text(_json.dumps(fd_unmatched, indent=2))

    # Real line-movement logging -- records the real current PrizePicks
    # line for every player with real next-game data this build, so
    # movement (current vs. real opening line) can be computed honestly
    # once enough real observations exist to compare.
    _lm_players = []
    for rows, stat_col in [
        (passing_rows, "passing_yards"), (receiving_rows, "receiving_yards"),
        (receptions_rows, "receptions"), (rushing_rows, "rushing_yards"),
    ]:
        for r in rows:
            ng = r.get("next_game")
            if ng:
                _lm_players.append((r["player"], stat_col, ng["week"]))
    n_lines_logged = line_movement_log.log_all(pp_props, _lm_players)
    print(f"Logged {n_lines_logged} real line observation(s) this build.")

    try:  # injury-news plays (news_nfl.py): tracking only
        import news_nfl
        import polars as pl
        _open = dataio.load_schedule().filter(pl.col("result").is_null())["week"].to_list()
        print(f"News plays: {news_nfl.sync(min(_open) if _open else None, pp_props)}")
    except Exception as e:  # noqa: BLE001
        print(f"News plays failed: {type(e).__name__}: {e}")

    # Apply the SAME Vegas-implied environment factors computed above to
    # every stat page's "next game" projection, so Matchups and the
    # individual stat pages never silently disagree on the same
    # player/game the way they did before the matchup/pace/wind fix.
    for rows in (passing_rows, receiving_rows, receptions_rows, rushing_rows):
        for r in rows:
            if not r.get("next_game"):
                continue
            env_factor = dataio.environment_factor(implied_team_totals.get(r["team"]), league_avg_points)
            r["next_game"]["projection"]["environment_factor"] = env_factor
            r["next_game"]["projection"]["projected"] = round(
                r["next_game"]["projection"]["projected"] * env_factor["factor"], 1
            )

    # --- Real "why" reasoning for EVERY row on every stat page, not just
    # Best 5 -- same reason_text() used there, applied consistently so
    # every prop on the site follows the same explain-yourself pattern. ---
    STAT_LABELS = {
        "passing_yards": "passing yards", "rushing_yards": "rushing yards",
        "receiving_yards": "receiving yards", "receptions": "receptions",
    }
    for rows, stat_col in (
        (passing_rows, "passing_yards"), (receiving_rows, "receiving_yards"),
        (receptions_rows, "receptions"), (rushing_rows, "rushing_yards"),
    ):
        for r in rows:
            if r.get("next_game"):
                base_reason = dataio.reason_text(r["next_game"]["projection"], STAT_LABELS[stat_col], row=r)
                r["next_game"]["reason"] = dataio.enhance_reason_with_track_record(base_reason, r)
    for r in touchdown_rows:
        ng = r.get("next_game")
        if ng and ng.get("projected_total"):
            r["next_game"]["reason"] = f"Projected {ng['projected_total']} total TDs ({ng.get('breakdown', '—')}), summed from real per-stat career and season-to-date baselines."

    # --- Best 5: TWO genuinely different rankings per prop, same split
    # as the MLB site -- "Best Value" (biggest edge vs the market line)
    # and "Highest Confidence" (real model probability, via a normal-
    # approximation using real per-player game-to-game variance for
    # yardage stats, or real Poisson probability for touchdowns). These
    # can and often will name different players for the same week.
    # Best 5 must be gradeable: Highest Confidence only considers players who
    # have a real line (PrizePicks, else FanDuel) and touchdown picks need a
    # real Kalshi 1+ TD price. Best Value already requires a PrizePicks line.
    def _with_line(rows_, stat_):
        return [r for r in rows_ if _pick_line(r["player"], stat_)[0] is not None]

    def _with_td_price(rows_):
        return [r for r in rows_
                if best5.find_kalshi_1plus_td_price(kalshi_data["touchdown_props"], r["player"]) is not None]

    best5_data = {
        "passing": {
            "best_value": best5.best5_yardage(passing_rows, pp_props, "passing_yards", "yds"),
            "highest_confidence": best5.best5_highest_confidence(_with_line(passing_rows, "passing_yards"), pp_props, "passing_yards", "yds", "QB"),
        },
        "receiving": {
            "best_value": best5.best5_yardage(receiving_rows, pp_props, "receiving_yards", "yds"),
            "highest_confidence": best5.best5_highest_confidence(_with_line(receiving_rows, "receiving_yards"), pp_props, "receiving_yards", "yds", "WR"),
        },
        "receptions": {
            "best_value": best5.best5_yardage(receptions_rows, pp_props, "receptions", "rec"),
            "highest_confidence": best5.best5_highest_confidence(_with_line(receptions_rows, "receptions"), pp_props, "receptions", "rec", "WR"),
        },
        "rushing": {
            "best_value": best5.best5_yardage(rushing_rows, pp_props, "rushing_yards", "yds"),
            "highest_confidence": best5.best5_highest_confidence(_with_line(rushing_rows, "rushing_yards"), pp_props, "rushing_yards", "yds", "RB"),
        },
        "touchdowns": {
            "best_value": best5.best5_touchdowns(touchdown_rows, kalshi_data["touchdown_props"]),
            "highest_confidence": best5.best5_touchdowns_most_likely(_with_td_price(touchdown_rows)),
        },
    }
    for label, rankings in best5_data.items():
        for rank_type, picks in rankings.items():
            print(f"Best 5 {label} ({rank_type}): {len(picks)} eligible pick(s)")

    # Tag each Best 5 pick's ALREADY-frozen individual prediction with
    # which list(s) it belonged to this week -- metadata only, doesn't
    # touch the frozen prediction itself. This is what lets History
    # compute a real week-by-week Best 5 hit rate later, just by
    # querying graded predictions filtered by this tag.
    STAT_COL_BY_LABEL = {
        "passing": "passing_yards", "receiving": "receiving_yards",
        "receptions": "receptions", "rushing": "rushing_yards", "touchdowns": "any_td",
    }
    # A Best 5 pick must have a frozen prediction to be tracked, graded and
    # tagged. The main freeze loop only covers the nearest game date, so a
    # pick from a later game (e.g. a Sunday QB while Thursday is nearest) had
    # no record and was silently dropped from the list. Freeze any such pick
    # now, from the same projection the page shows, BEFORE the game starts.
    _rows_by_label = {
        "passing": passing_rows, "receiving": receiving_rows,
        "receptions": receptions_rows, "rushing": rushing_rows,
    }
    _all_preds = predictions.load_predictions()
    _best5_frozen = 0
    for label, rankings in best5_data.items():
        if label not in _rows_by_label:
            continue
        stat_col = STAT_COL_BY_LABEL[label]
        _by_player = {r["player"]: r for r in _rows_by_label[label]}
        for rank_type, picks in rankings.items():
            for pk in picks:
                if f"{pk['player']}|{stat_col}|{pk['week']}" in _all_preds:
                    continue
                r = _by_player.get(pk["player"])
                ng = (r or {}).get("next_game")
                if not ng:
                    continue
                ko = line_attach._kickoff_utc(r["team"], ng["week"], dataio.load_schedule())
                if ko is None or datetime.now(timezone.utc) >= ko:
                    continue  # never freeze a projection after kickoff
                market_line, line_source = _pick_line(pk["player"], stat_col)
                m_prob = None
                if market_line is not None:
                    std_dev = dataio.player_std_dev(pk["player"], stat_col, STAT_TO_POSITION.get(stat_col, "WR"))
                    m_prob = dataio.model_prob_over(ng["projection"]["projected"], market_line, std_dev)
                if predictions.freeze_prediction(
                    player=pk["player"], team=r["team"], opponent=ng["opponent"], week=ng["week"],
                    stat=stat_col, projected=ng["projection"]["projected"],
                    tier_label=ng["projection"]["tier"]["label"],
                    market_line=market_line, market_source=line_source, model_prob=m_prob,
                    signals=_signals_snapshot(ng["projection"], r),
                ):
                    _best5_frozen += 1
                    _all_preds = predictions.load_predictions()
    if _best5_frozen:
        print(f"Froze {_best5_frozen} Best 5 pick(s) that had no prediction on file yet.")

    # Each list is kept at exactly 5. A better pick may replace a weaker one
    # until that player's game kicks off; after kickoff the pick is locked in.
    _sched = dataio.load_schedule()
    _now = datetime.now(timezone.utc)

    def _game_started(pred):
        ko = line_attach._kickoff_utc(pred["team"], pred["week"], _sched)
        return ko is None or _now >= ko  # unknown kickoff -> treat as locked

    for label, rankings in best5_data.items():
        stat_col = STAT_COL_BY_LABEL[label]
        for rank_type, picks in rankings.items():
            for wk in sorted({p["week"] for p in picks}):
                res = predictions.sync_best5(
                    stat_col, wk, rank_type, [p for p in picks if p["week"] == wk], _game_started
                )
                if res["size"] < 5:
                    print(f"Best 5 {label} ({rank_type}) W{wk}: only {res['size']}/5 -- "
                          f"not frozen: {res['skipped']['not_frozen']}, "
                          f"game already started (can't add): {res['skipped']['game_started']}")
                if res["added"] or res["removed"]:
                    print(f"Best 5 {label} ({rank_type}) W{wk}: +{res['added']} -{res['removed']} "
                          f"({res['locked']} locked, {res['size']}/5)")

    # Real correlation check across each finished Best 5 list -- same
    # team or same game showing up twice in one list of 5, flagged
    # explicitly rather than left for the person to notice on their own.
    best5_correlation_warnings = {
        label: {rank_type: best5.flag_correlated_picks(picks) for rank_type, picks in rankings.items()}
        for label, rankings in best5_data.items()
    }

    # --- Freeze Receptions predictions too. Real bug fixed here: these
    # were never being frozen at all before, since Receptions isn't one
    # of the 3 marquee stats (passing/rushing/receiving) the Matchups
    # page shows per game -- meaning that entire prop type could never
    # show up in History no matter how long the season ran. ---

    receptions_frozen = 0
    for r in receptions_rows:
        ng = r.get("next_game")
        if not ng:
            continue
        market_line, line_source = _pick_line(r["player"], "receptions")
        m_prob = None
        if market_line is not None:
            std_dev = dataio.player_std_dev(r["player"], "receptions", "WR")
            m_prob = dataio.model_prob_over(ng["projection"]["projected"], market_line, std_dev)
        wrote = predictions.freeze_prediction(
            player=r["player"], team=r["team"], opponent=ng["opponent"], week=ng["week"],
            stat="receptions", projected=ng["projection"]["projected"], tier_label=ng["projection"]["tier"]["label"],
            market_line=market_line, market_source=line_source,
            model_prob=m_prob,
            signals=_signals_snapshot(ng["projection"], r),
        )
        if wrote:
            receptions_frozen += 1
    print(f"Froze {receptions_frozen} new receptions prediction(s) this build.")

    # --- Freeze Touchdown predictions too. Structurally different from
    # yardage props: there's no real "line" to beat, so this uses a
    # synthetic 0.5-TD threshold (the real breakeven point for "does
    # this player score at all") and calls OVER/UNDER based on whether
    # our model's probability of 1+ TD is higher or lower than Kalshi's
    # real quoted price for the exact same market -- same comparison
    # Best 5 Touchdowns already makes, just frozen for later grading
    # instead of only shown live. ---
    td_frozen = 0
    # Touchdown picks frozen under the old rule (passing TDs counted) for games that haven't kicked off are
    # dropped once so they re-freeze below with the scoring-TD projection (Nov 6 2026).
    try:
        _pr, _sch, _nw, _drop = predictions.load_predictions(), dataio.load_schedule(), datetime.now(timezone.utc), []
        for _k, _p in _pr.items():
            if _p["stat"] == "any_td" and not _p.get("graded") and not _p.get("td_rule"):
                _ko = line_attach._kickoff_utc(_p["team"], _p["week"], _sch)
                if _ko is not None and _nw < _ko:
                    _drop.append(_k)
        if _drop:
            for _k in _drop:
                del _pr[_k]
            predictions.save_predictions(_pr)
            print(f"Touchdown picks re-freezing under the scoring-TD rule: {len(_drop)}")
    except Exception as e:  # noqa: BLE001
        print(f"TD re-freeze skipped: {e}")
    for r in touchdown_rows:
        ng = r.get("next_game")
        if not ng or not ng.get("projected_total"):
            continue
        market_price = best5.find_kalshi_1plus_td_price(kalshi_data["touchdown_props"], r["player"])
        model_prob = best5.poisson_prob_at_least(1, ng["projected_total"])
        td_signals = {}
        if r.get("usage_trend"):
            td_signals["usage_trend"] = r["usage_trend"]["direction"]
        if r.get("target_share_trend"):
            td_signals["target_share_trend"] = r["target_share_trend"]["direction"]
        if r.get("opportunity_signal"):
            td_signals["opportunity_signal"] = True
        if (r.get("injury") or {}).get("report_status"):
            td_signals["injury_flagged"] = r["injury"]["report_status"]
        rz_rush = r.get("red_zone_rush_share")
        if rz_rush and rz_rush["share_pct"] >= 20:
            td_signals["red_zone_rush_share_high"] = True
        rz_target = r.get("red_zone_target_share")
        if rz_target and rz_target["share_pct"] >= 20:
            td_signals["red_zone_target_share_high"] = True
        gl_rush = r.get("goal_line_rush_share")
        if gl_rush and gl_rush["share_pct"] >= 40:
            td_signals["goal_line_rush_share_high"] = True
        gl_target = r.get("goal_line_target_share")
        if gl_target and gl_target["share_pct"] >= 30:
            td_signals["goal_line_target_share_high"] = True
        xtd = r.get("xtd")
        if xtd and xtd["touches_priced"] >= 15:
            if xtd["debt"] >= 1.0:
                td_signals["xtd_debt"] = "positive"
            elif xtd["debt"] <= -1.0:
                td_signals["xtd_debt"] = "negative"
        if r.get("due_signal"):
            td_signals["due_for_td"] = True
        wrote = predictions.freeze_prediction(
            player=r["player"], team=r["team"], opponent=ng["opponent"], week=ng["week"],
            stat="any_td", projected=ng["projected_total"],
            tier_label=dataio.provisional_tier(1)["label"],
            market_line=0.5 if market_price is not None else None,
            market_source="kalshi_1plus_td" if market_price is not None else None,
            signals=td_signals,
        )
        # freeze_prediction sets call from projected vs market_line, but
        # for touchdowns the real comparison is model_prob vs the
        # market's own probability, not the raw point estimate vs 0.5 --
        # overwrite the call/edge with the correct comparison right after
        # freezing, only on the write path (never touches an
        # already-frozen entry).
        if wrote and market_price is not None:
            preds = predictions.load_predictions()
            key = f"{r['player']}|any_td|{ng['week']}"
            if key in preds:
                edge = round(model_prob - market_price, 3)
                preds[key]["call"] = "OVER" if edge > 0 else "UNDER"
                preds[key]["edge"] = round(edge * 100, 1)
                preds[key]["model_prob"] = round(model_prob * 100, 1)
                preds[key]["market_prob"] = round(market_price * 100, 1)
                predictions.save_predictions(preds)
        if wrote:
            td_frozen += 1
            _pr2 = predictions.load_predictions()
            _k2 = f"{r['player']}|any_td|{ng['week']}"
            if _k2 in _pr2:
                _pr2[_k2]["td_rule"] = "scoring"   # frozen with scoring TDs only (see the re-freeze note above)
                predictions.save_predictions(_pr2)
    print(f"Froze {td_frozen} new touchdown prediction(s) this build.")

    # The site's own weekly parlays with units (parlays_nfl.py). Touchdown legs: chance of scoring (rushing or
    # receiving) from the projection, against Kalshi's real 1+ TD price.
    try:
        import math as _m
        import parlays_nfl
        # Pool = every player Kalshi prices for 1+ TD (not just the Touchdowns page's top 40).
        _team = {row["player_display_name"]: row["team"]
                 for row in dataio._latest_week_per_player(dataio.load_stats()).iter_rows(named=True)}
        _names = []
        for m in kalshi_data["touchdown_props"]:
            nm = (m.get("market_title") or "").split(":")[0].strip()
            if ": 1+" in (m.get("market_title") or "") and nm and nm not in _names:
                _names.append(nm)
        _td = []
        for nm in _names:
            if nm not in _team or dataio.injury_factor(dataio.injury_status_for(nm)).get("is_out"):
                continue
            price = best5.find_kalshi_1plus_td_price(kalshi_data["touchdown_props"], nm)
            ng = dataio._project_total_td(nm, _team[nm])
            if not price or not ng or not ng.get("projected_total"):
                continue
            _td.append({"player": nm, "team": _team[nm], "opp": ng.get("opponent"),
                        "chance": 1 - _m.exp(-ng["projected_total"]), "price": price})
        print(f"Parlays: {parlays_nfl.sync(games_page['week'], fd_games, _td)} ({len(_td)} TD legs priced)")
        parlays_page = parlays_nfl.page(games_page["week"])
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        parlays_page = {"week": games_page["week"], "families": [], "record": {}, "total": {}, "past": [], "names": {},
                        "error": f"{type(e).__name__}: {str(e)[:200]}"}

    try:  # Best 5 on Kalshi + 3x slip (nfl-update-20)
        import kbest_nfl
        print(f"Kalshi Best 5 / 3x slip: {kbest_nfl.sync(games_page['week'])}")
        kb_page = kbest_nfl.summary(games_page["week"])
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        kb_page = None
    try:  # Tipsters page (nfl-update-18)
        import tipsters_nfl
        tipsters_page = tipsters_nfl.summary()
    except Exception as e:  # noqa: BLE001
        print(f"Tipsters failed: {e}")
        tipsters_page = {"tipsters": [], "week": games_page["week"], "this_week": [], "weeks": [], "lab": {}}
    try:  # Site ladders vs Dr. Profit (nfl-update-24)
        import docladder_nfl
        print(f"Dr. Profit-style ladders: {docladder_nfl.sync(games_page['week'])}")
        docladder_page = docladder_nfl.summary(games_page["week"])
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        docladder_page = None
    try:  # Proven picks (nfl-update-21): every kind of pick graded vs its price
        import proven_nfl
        proven_page = proven_nfl.build(tipsters_page, kb_page)
    except Exception as e:  # noqa: BLE001
        print(f"Proven picks failed: {e}")
        proven_page = None
    # Let picks frozen without a line pick up their first real line, but only
    # before kickoff (see line_attach.py). PrizePicks preferred over FanDuel.
    attach_result = line_attach.attach_lines([("prizepicks", pp_props), ("fanduel", fanduel_props)])
    print(f"Line attach: {attach_result}")

    # Re-grade immediately in case any of the newly-frozen Receptions/TD
    # predictions belong to an already-finished game (only realistic
    # right after a code deploy adds a new stat type mid-week).
    grade_result2 = grade.grade_all()
    if grade_result2["newly_graded"]:
        print(f"Grading (2nd pass, new stat types): {grade_result2['newly_graded']} newly graded.")
        accuracy = grade.accuracy_summary()

    # Real per-game grouping for each stat page's Projections tab --
    # computed once here so both the game list and the "no upcoming
    # game" leftover list are available without recomputing per page.
    passing_games, passing_no_game = dataio.group_rows_by_game(passing_rows)
    receiving_games, receiving_no_game = dataio.group_rows_by_game(receiving_rows)
    receptions_games, receptions_no_game = dataio.group_rows_by_game(receptions_rows)
    rushing_games, rushing_no_game = dataio.group_rows_by_game(rushing_rows)
    touchdown_games, touchdown_no_game = dataio.group_rows_by_game(touchdown_rows)

    pages = {
        "index.html": (
            "home",
            "home.html",
            {
                "kb": kb_page,
                "proven": proven_page,
                "weeks": dataio.weeks_available(),
                "best5": best5_data,
                "recent_results": grade.recent_graded_results(),
                "maturity": calibrate.maturity_summary(),
                "track": grade.home_track_record(),
            },
        ),
        "games.html": (
            "games",
            "games.html",
            {"gp": games_page},
        ),
        "parlays.html": (
            "parlays",
            "parlays.html",
            {"pz": parlays_page},
        ),
        "tipsters.html": (
            "tipsters",
            "tipsters.html",
            {"tp": tipsters_page, "proven": proven_page, "dl": docladder_page, "kb": kb_page},
        ),
        "moneyline.html": (
            "moneyline",
            "moneyline.html",
            {
                "games": moneyline_games,
                "oddsapi_status": oddsapi_status,
                "kalshi_error": kalshi_data["error"],
            },
        ),
        "matchups.html": (
            "matchups",
            "matchups.html",
            {
                "matchups_data": matchups_data,
                "standings": standings,
                "full_team_stats": full_team_stats,
                "coverage_profiles": dataio.all_team_coverage_profiles(),
                "kalshi_error": kalshi_data["error"],
                "oddsapi_status": oddsapi_status,
                "team_best_picks": team_best_picks,
                "team_track": team_track,
            },
        ),
        "passing.html": (
            "passing", "passing.html",
            {
                "rows": passing_rows, "pp_props": pp_props, "pp_error": pp_error,
                "fanduel_props": fanduel_props, "fanduel_prices": fanduel_prices, "fanduel_pulled_label": fanduel_pulled_label,
                "games": passing_games, "no_game_players": passing_no_game,
                "best5_confidence": best5_data["passing"]["highest_confidence"],
                "best5_value": best5_data["passing"]["best_value"],
                "best5_confidence_warning": best5_correlation_warnings["passing"]["highest_confidence"],
                "best5_value_warning": best5_correlation_warnings["passing"]["best_value"],
                "maturity": calibrate.maturity_summary(),
            },
        ),
        "receiving.html": (
            "receiving",
            "receiving.html",
            {
                "rows": receiving_rows,
                "fanduel_props": fanduel_props, "fanduel_prices": fanduel_prices, "fanduel_pulled_label": fanduel_pulled_label,
                "games": receiving_games, "no_game_players": receiving_no_game,
                "qb_by_team": dataio.correlated_pairs_for_receiving(),
                "pp_props": pp_props,
                "pp_error": pp_error,
                "best5_confidence": best5_data["receiving"]["highest_confidence"],
                "best5_value": best5_data["receiving"]["best_value"],
                "best5_confidence_warning": best5_correlation_warnings["receiving"]["highest_confidence"],
                "best5_value_warning": best5_correlation_warnings["receiving"]["best_value"],
                "maturity": calibrate.maturity_summary(),
            },
        ),
        "receptions.html": (
            "receptions",
            "receptions.html",
            {
                "rows": receptions_rows,
                "fanduel_props": fanduel_props, "fanduel_prices": fanduel_prices, "fanduel_pulled_label": fanduel_pulled_label,
                "games": receptions_games, "no_game_players": receptions_no_game,
                "qb_by_team": dataio.correlated_pairs_for_receiving(),
                "pp_props": pp_props,
                "pp_error": pp_error,
                "best5_confidence": best5_data["receptions"]["highest_confidence"],
                "best5_value": best5_data["receptions"]["best_value"],
                "best5_confidence_warning": best5_correlation_warnings["receptions"]["highest_confidence"],
                "best5_value_warning": best5_correlation_warnings["receptions"]["best_value"],
                "maturity": calibrate.maturity_summary(),
            },
        ),
        "rushing.html": (
            "rushing", "rushing.html",
            {
                "rows": rushing_rows, "pp_props": pp_props, "pp_error": pp_error,
                "fanduel_props": fanduel_props, "fanduel_prices": fanduel_prices, "fanduel_pulled_label": fanduel_pulled_label,
                "games": rushing_games, "no_game_players": rushing_no_game,
                "best5_confidence": best5_data["rushing"]["highest_confidence"],
                "best5_value": best5_data["rushing"]["best_value"],
                "best5_confidence_warning": best5_correlation_warnings["rushing"]["highest_confidence"],
                "best5_value_warning": best5_correlation_warnings["rushing"]["best_value"],
                "maturity": calibrate.maturity_summary(),
            },
        ),
        "touchdowns.html": (
            "touchdowns",
            "touchdowns.html",
            {
                "games": touchdown_games, "no_game_players": touchdown_no_game,
                "rows": touchdown_rows, "kalshi_td_props": kalshi_data["touchdown_props"], "kalshi_error": kalshi_data["error"],
                "best5_confidence": best5_data["touchdowns"]["highest_confidence"],
                "best5_value": best5_data["touchdowns"]["best_value"],
                "best5_confidence_warning": best5_correlation_warnings["touchdowns"]["highest_confidence"],
                "best5_value_warning": best5_correlation_warnings["touchdowns"]["best_value"],
                "maturity": calibrate.maturity_summary(),
                "xtd_debt_watch": dataio.xtd_debt_watch(rushing_rows, receiving_rows),
            },
        ),
        "history.html": (
            "history",
            "history.html",
            {
                "accuracy": accuracy,
                "edge_buckets": grade.edge_bucket_accuracy(),
                "weekly": grade.weekly_breakdown(),
                "trend": grade.accuracy_trend_by_stat(),
                "health_log": pipeline_health.load_health(),
                "has_multi_week_trend": any(len(d["weeks"]) > 1 for d in grade.accuracy_trend_by_stat().values()),
                "calibration": calibration_result,
                "signal_effectiveness": grade.signal_effectiveness(),
                "projection_error": projection_error.projection_error_summary(),
                "best5_vs_rest": best5_vs_rest.best5_vs_rest(),
                "everything_else": history_views.everything_else_by_prop(),
                "team_market_history": team_market_history,
                "team_signal_effectiveness": team_signal_effectiveness,
                "best5_track": {
                    "passing": {
                        "highest_confidence": grade.best5_track_record("passing_yards", "highest_confidence"),
                        "best_value": grade.best5_track_record("passing_yards", "best_value"),
                    },
                    "receiving": {
                        "highest_confidence": grade.best5_track_record("receiving_yards", "highest_confidence"),
                        "best_value": grade.best5_track_record("receiving_yards", "best_value"),
                    },
                    "receptions": {
                        "highest_confidence": grade.best5_track_record("receptions", "highest_confidence"),
                        "best_value": grade.best5_track_record("receptions", "best_value"),
                    },
                    "rushing": {
                        "highest_confidence": grade.best5_track_record("rushing_yards", "highest_confidence"),
                        "best_value": grade.best5_track_record("rushing_yards", "best_value"),
                    },
                    "touchdowns": {
                        "highest_confidence": grade.best5_track_record("any_td", "highest_confidence"),
                        "best_value": grade.best5_track_record("any_td", "best_value"),
                    },
                },
            },
        ),
    }

    # Live pick tracker: ESPN scores + this week's picks, read by the pages in the browser (live_nfl.py)
    try:
        import live_nfl
        print(f"Live tracker: {live_nfl.refresh(DOCS, predictions.load_predictions())}")
    except Exception as e:  # noqa: BLE001  (never let the tracker stop a build)
        print(f"Live tracker failed: {type(e).__name__}: {str(e)[:150]}")

    for filename, (slug, template_name, ctx) in pages.items():
        template = env.get_template(template_name)
        html = template.render(current_page=slug, **common, **ctx)
        (DOCS / filename).write_text(html)
        print(f"wrote {filename}")

    if players_lab:  # Player Lab pages (nfl-update-22); stale player pages from earlier weeks are removed
        for f in DOCS.glob("player-*.html"):
            f.unlink()
        _pt = env.get_template("player.html")
        for _p in players_lab["pages"]:
            (DOCS / _p["slug"]).write_text(_pt.render(current_page="players", p=_p, wk=players_lab["week"],
                                                      proven=proven_page, **common))
        (DOCS / "players.html").write_text(env.get_template("players.html").render(current_page="players", pl=players_lab, **common))
        print(f"wrote players.html (+{len(players_lab['pages'])} player pages)")

    # Picks tab (Nov 2026): passing / receiving / receptions / rushing on one page. Each stat's board (Best 5,
    # Best Value, every projection by game in kickoff order) is its own small file, loaded when its tab opens.
    pk_tabs = [("passing", "Passing"), ("receiving", "Receiving"), ("receptions", "Receptions"), ("rushing", "Rushing")]
    frag = env.get_template("picks_fragment.html")
    for i, (key, _label) in enumerate(pk_tabs):
        _slug, _tpl, ctx = pages[f"{key}.html"]
        (DOCS / f"picks-{key}.html").write_text(frag.render(current_page="picks", body_template=f"{key}_body.html",
                                                             idx_base=(i + 1) * 10000, **common, **ctx))
    (DOCS / "picks.html").write_text(env.get_template("picks.html").render(current_page="picks", stat_tabs=pk_tabs, **common))
    print("wrote picks.html (+4 boards)")

    static_src = TEMPLATES.parent.parent / "docs" / "static"
    static_dst = DOCS / "static"
    if static_src != static_dst:
        static_dst.mkdir(exist_ok=True)
        for f in static_src.glob("*"):
            shutil.copy(f, static_dst / f.name)

    try:  # Discord alerts (alerts_nfl.py); needs the DISCORD_WEBHOOK secret, otherwise does nothing
        import alerts_nfl
        print(f"Alerts: {alerts_nfl.run(games_page.get('week'))}")
    except Exception as e:  # noqa: BLE001
        print(f"Alerts failed: {e}")
    print(f"Build complete at {build_time}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-fetch", action="store_true", help="skip live data refresh, use cached parquet")
    parser.add_argument("--pull-oddsapi", action="store_true",
                        help="pull fresh FanDuel moneylines + player props from The Odds API (spends credits; weekly workflow only)")
    parser.add_argument("--pull-oddsapi-moneylines", action="store_true",
                        help="pull fresh FanDuel moneylines only (1 credit)")
    args = parser.parse_args()

    if not args.no_fetch:
        try:
            refresh_data()
        except Exception as e:
            print(f"WARNING: live data refresh failed ({e}); building from cached data.")

    else:
        try:  # odds refreshes: keep the injury report fresh Thu-Sun for injury-news plays (news_nfl.py)
            import news_nfl
            print(f"Injury report: {news_nfl.refresh_injuries()}")
        except Exception as e:  # noqa: BLE001
            print(f"Injury report refresh failed: {e}")

    # invalidate dataio's in-memory cache in case refresh_data ran
    dataio._stats_cache = None
    dataio._injuries_cache = None

    oddsapi_mode = "all" if args.pull_oddsapi else "moneylines" if args.pull_oddsapi_moneylines else None
    build(oddsapi_mode=oddsapi_mode)
