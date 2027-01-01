"""
Frozen team-market predictions (moneyline, spread, total) -- the same
"freeze once, never silently recompute, timestamp it" principle as
scripts/predictions.py, applied to game-level outcomes instead of
player stats.

Keyed by f"{away_team}@{home_team}|{market}|{week}" so a rematch in a
later week gets its own real record. Each record freezes:
  - our real projection (from dataio.project_matchup)
  - the real FanDuel line at freeze time (from oddsapi_client, already
    being pulled for the player-prop side of the site)
  - which real signals were active (home/away is implicit in the key;
    real recent-form trend and real injury counts are stored so
    grade.py can later check whether they actually predict anything,
    same pattern as signal_effectiveness() for player props)

Grading (did our call and/or FanDuel's line get it right, once the
real final score exists) is intentionally NOT done in this module --
same separation as predictions.py vs grade.py, so freezing logic never
has to know how grading works and vice versa.
"""

import json
from pathlib import Path
from datetime import datetime, timezone

DATA_DIR = Path(__file__).parent.parent / "data"
PATH = DATA_DIR / "team_predictions.json"

MARKETS = ("team_moneyline", "team_spread", "team_total")


def _key(away_team: str, home_team: str, market: str, week: int) -> str:
    return f"{away_team}@{home_team}|{market}|{week}"


def load_team_predictions() -> dict:
    try:
        return json.loads(PATH.read_text()) if PATH.exists() else {}
    except Exception:
        return {}


def save_team_predictions(preds: dict) -> None:
    PATH.write_text(json.dumps(preds, indent=2))


def freeze_team_prediction(
    away_team: str, home_team: str, week: int, market: str,
    our_call: str, our_value: float, market_line: float | None,
    market_source: str | None, signals: dict, reason: str | None = None, extra: dict | None = None,
) -> bool:
    """
    Freezes ONE real prediction for (away@home, market, week) if it
    doesn't already exist. Returns True if a new record was written,
    False if one was already there (matching predictions.py's
    freeze_prediction return convention) -- callers use this to count
    "N new predictions frozen this build" without re-deriving it.

    our_call: "HOME"/"AWAY" for moneyline and spread (which side we
    project to win / cover), "OVER"/"UNDER" for total.
    our_value: the real number behind the call (win probability % for
    moneyline, projected margin for spread, projected total for total).
    """
    if market not in MARKETS:
        raise ValueError(f"unknown market {market!r}")
    key = _key(away_team, home_team, market, week)
    preds = load_team_predictions()
    if key in preds:
        return False
    preds[key] = {
        "away_team": away_team, "home_team": home_team, "week": week, "market": market,
        "our_call": our_call, "our_value": our_value,
        "market_line": market_line, "market_source": market_source,
        "signals": signals or {}, "reason": reason,
        "frozen_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "result": None, "graded": False, "rule": "2026-11-06",
    }
    if extra:
        preds[key].update(extra)
    save_team_predictions(preds)
    return True


def apply_rule_fix(is_started, ml_model_w: float) -> int:
    """One-time, before kickoff only (Nov 6 2026): open spread picks frozen under the old rule (which ignored the
    spread) and open moneyline picks (model only) are re-decided from their own stored numbers -- the spread
    side from margin + line, the moneyline from the 25/75 model/market blend. Started or graded games are never
    touched; each record is fixed once and marked rule="2026-11-06"."""
    preds = load_team_predictions()
    n = 0
    for p in preds.values():
        if p.get("graded") or p.get("rule") or p["market"] not in ("team_spread", "team_moneyline") \
                or p.get("market_line") is None or is_started(p):
            continue
        if p["market"] == "team_spread":
            p["our_call"] = "HOME" if p["our_value"] + p["market_line"] > 0 else "AWAY"
        else:
            p["model_value"] = p["our_value"]
            p["our_value"] = round(ml_model_w * p["our_value"] + (1 - ml_model_w) * p["market_line"], 1)
            p["our_call"] = "HOME" if p["our_value"] >= 50 else "AWAY"
        p["rule"] = "2026-11-06"
        n += 1
    if n:
        save_team_predictions(preds)
    return n


def apply_spread_epa(is_started, project) -> int:
    """Jan 1 2027, before kickoff only: open spread picks made with the points model are re-decided with the
    EPA spread margin (project(home, away) -> dataio.project_matchup). The old margin is kept as pts_margin so
    both can be graded side by side. Started or graded games are never touched; each record is marked once."""
    preds = load_team_predictions()
    n = 0
    for p in preds.values():
        if p["market"] != "team_spread" or p.get("graded") or p.get("spread_model") or p.get("market_line") is None \
                or is_started(p):
            continue
        proj = project(p["home_team"], p["away_team"])
        p["pts_margin"] = p["our_value"]
        p["pts_call"] = p["our_call"]
        p["our_value"] = proj["spread_margin"]
        p["our_call"] = "HOME" if p["our_value"] + p["market_line"] > 0 else "AWAY"
        p["spread_model"] = proj["spread_model"]
        n += 1
    if n:
        save_team_predictions(preds)
    return n


def ungraded_predictions() -> list[dict]:
    """Every real frozen team prediction not yet graded -- what
    grade.py's team-market pass will iterate over once built."""
    return [p for p in load_team_predictions().values() if not p.get("graded")]


def grade_all(real_schedule) -> dict:
    """
    Real grading pass: for every ungraded frozen team prediction whose
    real game now has a real final score, determines whether our call
    and (separately) FanDuel's line were correct, and marks it graded.
    real_schedule is a polars DataFrame with home_team/away_team/week/
    home_score/away_score/result -- passed in rather than imported, so
    this module doesn't need to know how the schedule is loaded (same
    separation as the rest of this site's grade.py takes a data source
    as an argument rather than reaching for a global).

    Returns {"newly_graded": int, "still_pending": int}.
    """
    preds = load_team_predictions()
    newly_graded = 0
    for key, p in preds.items():
        if p.get("graded"):
            continue
        row = real_schedule.filter(
            (real_schedule["home_team"] == p["home_team"])
            & (real_schedule["away_team"] == p["away_team"])
            & (real_schedule["week"] == p["week"])
        )
        if row.height == 0:
            continue
        r = row.row(0, named=True)
        if r.get("home_score") is None or r.get("away_score") is None:
            continue

        home_score, away_score = r["home_score"], r["away_score"]
        market = p["market"]
        if market == "team_moneyline":
            actual_winner = "HOME" if home_score > away_score else "AWAY" if away_score > home_score else "TIE"
            our_correct = (p["our_call"] == actual_winner) if actual_winner != "TIE" else None
            market_correct = None
            if p.get("market_line") is not None and actual_winner != "TIE":
                # market_line here is FanDuel's real implied HOME win probability (%)
                fd_call = "HOME" if p["market_line"] >= 50 else "AWAY"
                market_correct = fd_call == actual_winner
            p["actual_result"] = {"home_score": home_score, "away_score": away_score, "winner": actual_winner}
        elif market == "team_spread":
            actual_margin = home_score - away_score
            actual_side = "HOME" if actual_margin > -(p["market_line"] or 0) else "AWAY"
            # "Covered" relative to FanDuel's real home spread line, not our own projected margin --
            # our_call already reflects our real disagreement/agreement with that same real line.
            our_correct = (p["our_call"] == actual_side) if p["market_line"] is not None else None
            market_correct = None  # the market has no "call" of its own to grade against itself
            p["actual_result"] = {"home_score": home_score, "away_score": away_score, "actual_margin": actual_margin}
            if p.get("pts_call") and p["market_line"] is not None:  # the old points model, graded alongside (Jan 1 2027)
                p["pts_correct"] = p["pts_call"] == actual_side
        elif market == "team_total":
            actual_total = home_score + away_score
            actual_side = "OVER" if actual_total > (p["market_line"] or 0) else "UNDER"
            our_correct = (p["our_call"] == actual_side) if p["market_line"] is not None else None
            market_correct = None
            p["actual_result"] = {"home_score": home_score, "away_score": away_score, "actual_total": actual_total}
        else:
            continue

        p["our_correct"] = our_correct
        p["market_correct"] = market_correct
        p["graded"] = True
        newly_graded += 1

    if newly_graded:
        save_team_predictions(preds)
    still_pending = sum(1 for p in preds.values() if not p.get("graded"))
    return {"newly_graded": newly_graded, "still_pending": still_pending}


def track_record(market: str | None = None) -> dict:
    """
    Real, honest accuracy summary from graded team predictions -- our
    real hit rate, and (moneyline only, since spread/total have no
    independent market "call" to grade) FanDuel's real implied hit rate
    for real, direct comparison. Returns an honest zero/None state when
    there isn't enough graded history yet, same as every other accuracy
    summary on this site.
    """
    preds = [p for p in load_team_predictions().values() if p.get("graded")]
    if market:
        preds = [p for p in preds if p["market"] == market]
    graded_with_call = [p for p in preds if p.get("our_correct") is not None]
    n = len(graded_with_call)
    our_hits = sum(1 for p in graded_with_call if p["our_correct"])
    market_graded = [p for p in preds if p.get("market_correct") is not None]
    market_hits = sum(1 for p in market_graded if p["market_correct"])
    return {
        "n": n,
        "our_hit_rate": round(100 * our_hits / n, 1) if n else None,
        "market_n": len(market_graded),
        "market_hit_rate": round(100 * market_hits / len(market_graded), 1) if market_graded else None,
    }


def _edge(p: dict) -> float | None:
    """
    Real disagreement between our frozen call and FanDuel's real line,
    in a comparable unit per market -- percentage points for moneyline,
    points for spread/total. None (not zero) when there's no real
    market line to compare against, so an unranked pick is never
    silently treated as a zero-edge one.
    """
    if p.get("market_line") is None:
        return None
    if p["market"] == "team_moneyline":
        return round(abs(p["our_value"] - p["market_line"]), 1)
    if p["market"] == "team_spread":
        # market_line is the HOME spread (-11.5 = home favored by 11.5), so the market's margin is -line
        return round(abs(p["our_value"] + p["market_line"]), 1)
    if p["market"] == "team_total":
        return round(abs(p["our_value"] - p["market_line"]), 1)
    return None


def best_picks(market: str | None = None, limit: int = 5) -> list[dict]:
    """
    Real, current-week ranking of the frozen team predictions with the
    biggest real disagreement from FanDuel's real line -- the team-
    market analog of player-prop Best 5. Only ever pulls from what's
    already frozen (the same "a frozen prediction is the official
    record" principle as the rest of this site), never recomputes a
    fresh projection at display time. Ungraded picks only -- once a
    game is graded it belongs in the track record, not a "picks to
    watch" list.
    """
    preds = load_team_predictions()
    candidates = []
    for key, p in preds.items():
        if p.get("graded"):
            continue
        if market and p["market"] != market:
            continue
        edge = _edge(p)
        if edge is None:
            continue
        candidates.append({**p, "edge": edge})
    candidates.sort(key=lambda p: p["edge"], reverse=True)
    return candidates[:limit]


def predictions_for_game(home_team: str, away_team: str, week: int) -> dict:
    """
    Real frozen predictions (moneyline/spread/total) for one specific
    game, each with its real edge vs FanDuel attached -- what the
    Matchups page's per-game "Our Pick" section reads from. Any market
    not yet frozen for this game is simply absent from the dict (never
    a fabricated placeholder), so the template can check for each key.
    """
    preds = load_team_predictions()
    out = {}
    for market in MARKETS:
        p = preds.get(_key(away_team, home_team, market, week))
        if p:
            out[market] = {**p, "edge": _edge(p)}
    return out


def market_track_record(market: str) -> dict:
    """
    Real week-by-week track record for one team market, in the exact
    same shape as grade.best5_track_record() (weekly/total_hits/
    total_graded/overall_rate/trend_weeks/trend_rates) so History can
    render it with the same proven pattern already used for player-prop
    Best 5. A graded pick with no real callable side (a tie for
    moneyline, or a missing market line) counts toward "graded" for
    pending-vs-done bookkeeping but never toward the hit rate -- same
    "never silently guess" rule as everywhere else this gets graded.
    """
    preds = [p for p in load_team_predictions().values() if p["market"] == market]
    by_week: dict[int, list[dict]] = {}
    for p in preds:
        by_week.setdefault(p["week"], []).append(p)

    weekly = []
    total_hits = total_graded = 0
    for week in sorted(by_week.keys(), reverse=True):
        entries = sorted(by_week[week], key=lambda p: (p["home_team"], p["away_team"]))
        gradeable = [p for p in entries if p.get("graded") and p.get("our_correct") is not None]
        hits = sum(1 for p in gradeable if p["our_correct"])
        weekly.append({
            "week": week, "picks": entries,
            "graded": len(gradeable), "hits": hits,
            "rate": round(100 * hits / len(gradeable), 1) if gradeable else None,
        })
        total_hits += hits
        total_graded += len(gradeable)

    trend_weeks = [w["week"] for w in reversed(weekly) if w["graded"] > 0]
    trend_rates = [w["rate"] for w in reversed(weekly) if w["graded"] > 0]

    return {
        "weekly": weekly,
        "total_hits": total_hits,
        "total_graded": total_graded,
        "overall_rate": round(100 * total_hits / total_graded, 1) if total_graded else None,
        "trend_weeks": trend_weeks,
        "trend_rates": trend_rates,
    }


def best_picks_by_market(limit_per_market: int = 3) -> dict:
    """
    Real top picks by edge, ranked SEPARATELY within each market and
    never pooled together. Moneyline edge is in percentage points and
    spread/total edge is in real points -- different units that happen
    to land in similar numeric ranges, so a single pooled ranking would
    let whichever unit's natural scale is larger crowd out the other
    two, not because it's a genuinely bigger real disagreement. Ranking
    within each market keeps every comparison apples-to-apples, same
    principle as Kalshi/FanDuel showing Winner/Spread/Total as separate
    sections rather than one merged list.
    """
    return {m: best_picks(market=m, limit=limit_per_market) for m in MARKETS}


def signal_effectiveness(min_sample: int = 20) -> list[dict]:
    """
    Real check on whether each team-market context signal (EPA edge,
    recent form, injury edge, rest edge) actually correlates with real
    graded outcomes -- not assumed, checked.

    Honesty rules (fixed Oct 2026):
      * The three markets for one game share the same game-level signals, so
        counting rows triple-counted every game. The gate and the hit rates
        now count each UNIQUE GAME once; a game's outcome is the share of its
        graded picks that were correct.
      * "Without" means a game whose signal differs from this value (or lacks
        it). If every game carries the same value, the signal cannot be tested
        at all, and that is reported as "untestable" instead of "insufficient
        data" (which would wrongly imply more games will fix it).
    """
    graded = [p for p in load_team_predictions().values() if p.get("graded") and p.get("our_correct") is not None]
    if not graded:
        return []

    games: dict[tuple, dict] = {}
    for p in graded:
        gk = (p["away_team"], p["home_team"], p["week"])
        g = games.setdefault(gk, {"signals": {}, "hits": []})
        for k, v in (p.get("signals") or {}).items():
            if isinstance(v, (str, bool)):
                g["signals"].setdefault(k, v)
        g["hits"].append(1.0 if p["our_correct"] else 0.0)
    for g in games.values():
        g["score"] = sum(g["hits"]) / len(g["hits"])

    seen = set()
    for g in games.values():
        for k, v in g["signals"].items():
            seen.add((k, v))

    results = []
    for key, value in sorted(seen, key=lambda kv: (kv[0], str(kv[1]))):
        with_g = [g for g in games.values() if g["signals"].get(key) == value]
        without_g = [g for g in games.values() if g["signals"].get(key) != value]
        n_with, n_without = len(with_g), len(without_g)
        base = {"signal": key, "value": value, "n_with": n_with,
                "n_without": n_without, "min_sample": min_sample, "unit": "games"}
        if n_without == 0:
            results.append({**base, "status": "untestable"})
            continue
        if n_with < min_sample or n_without < min_sample:
            results.append({**base, "status": "insufficient data"})
            continue
        hr_with = round(100 * sum(g["score"] for g in with_g) / n_with, 1)
        hr_without = round(100 * sum(g["score"] for g in without_g) / n_without, 1)
        results.append({**base, "hit_rate_with": hr_with, "hit_rate_without": hr_without,
                        "difference_pp": round(hr_with - hr_without, 1), "status": "active"})
    return results
