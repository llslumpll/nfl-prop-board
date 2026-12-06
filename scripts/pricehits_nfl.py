"""
"At this price, how often does it actually hit?" for the NFL site (nfl-update-25, Dec 6 2026).

Same idea as the NBA site's update 115 and the sportsbook box "-154 = 61%, teams at these odds actually win 65%":

- Moneylines: every NFL game with a closing moneyline since 2010 (data/ml_price_history.json, vendored from
  nflverse/nfldata games.csv: [book's implied chance incl. vig, won, season]) plus this season's finished games
  from data/schedules_2026.parquet. Both teams of every game; ties dropped.
- Player props: every settled Kalshi NFL player market this season (data/kalshi_history_nfl.json): the YES side at
  the last ask before kickoff (did it settle yes?) and the NO side at 1 - bid. Per stat (recyd, rushyd, passyd, rec,
  rr, td, td2). So a price is what you'd have paid, Kalshi's spread included.

lookup(kind, stat, price): every point within +/- WIN of the price (widened until MIN_N), the hit rate, n, a 95%
Wilson range and sig good/bad/even (range clearly above / below the price, or not). The templates show it next to
the price ("-154 = 61% · WON 65%").
"""

from __future__ import annotations

import bisect
import json
import math
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
WIN = {"ml": 0.02, "prop": 0.02}
MIN_N = {"ml": 200, "prop": 150}
MAX_WIN = 0.06

_cache: dict | None = None


def _implied(ml) -> float | None:
    try:
        ml = float(ml)
    except (TypeError, ValueError):
        return None
    if ml != ml or abs(ml) < 100:
        return None
    return -ml / (-ml + 100) if ml < 0 else 100 / (ml + 100)


def _pts_ml() -> list:
    pts = []
    try:
        pts = [(float(p), bool(w)) for p, w, _s in json.loads((DATA / "ml_price_history.json").read_text())["rows"]]
    except Exception:  # noqa: BLE001
        pts = []
    try:
        import pandas as pd
        s = pd.read_parquet(DATA / "schedules_2026.parquet")
        s = s[s.home_score.notna() & s.away_score.notna()]
        for r in s.itertuples():
            if r.home_score == r.away_score:
                continue
            a, b = _implied(r.home_moneyline), _implied(r.away_moneyline)
            if a is None or b is None:
                continue
            hw = r.home_score > r.away_score
            pts += [(round(a, 3), hw), (round(b, 3), not hw)]
    except Exception:  # noqa: BLE001
        pass
    return sorted(pts)


def _pts_props() -> dict:
    out: dict[str, list] = {}
    try:
        mk = json.loads((DATA / "kalshi_history_nfl.json").read_text()).get("markets", {})
    except Exception:  # noqa: BLE001
        return out
    for m in mk.values():
        res, st = m.get("result"), m.get("stat")
        if res not in ("yes", "no") or not st:
            continue
        pts = out.setdefault(st, [])
        if m.get("ask"):
            pts.append((float(m["ask"]), res == "yes"))
        if m.get("bid"):
            pts.append((round(1.0 - float(m["bid"]), 3), res == "no"))
    return {k: sorted(v) for k, v in out.items()}


def load() -> dict:
    global _cache
    if _cache is None:
        _cache = {"ml": _pts_ml(), "prop": _pts_props()}
    return _cache


def _wilson(w: int, n: int) -> tuple[float, float]:
    if not n:
        return 0.0, 1.0
    z, p = 1.96, w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def lookup(kind: str, stat: str | None, price) -> dict | None:
    """Hit rate of history priced near `price`. price: 0-1 chance, a percent, or an American price (e.g. -154)."""
    if price is None or _cache is None:
        return None
    try:
        price = float(price)
    except (TypeError, ValueError):
        return None
    if abs(price) >= 100:            # American odds
        price = _implied(price)
    elif price > 1.0:                # a percent
        price /= 100.0
    if price is None or not 0.02 <= price <= 0.98:
        return None
    pts = _cache["ml"] if kind == "ml" else _cache["prop"].get("td" if stat == "any_td" else (stat or ""))
    if not pts:
        return None
    keys = [p for p, _ in pts]
    win = WIN[kind]
    while True:
        lo, hi = bisect.bisect_left(keys, price - win), bisect.bisect_right(keys, price + win)
        n = hi - lo
        if n >= MIN_N[kind] or win >= MAX_WIN:
            break
        win += 0.01
    if n < 30:
        return None
    w = sum(1 for _, h in pts[lo:hi] if h)
    exp = sum(keys[lo:hi]) / n
    a, b = _wilson(w, n)
    return {"rate": round(100 * w / n), "n": n, "exp": round(100 * exp), "lo": round(100 * a), "hi": round(100 * b),
            "win": round(100 * win), "edge": round(100 * (w / n - exp), 1),
            "sig": "good" if a > exp else "bad" if b < exp else "even"}


if __name__ == "__main__":
    load()
    print("ML points", len(_cache["ml"]), {k: len(v) for k, v in _cache["prop"].items()})
    for px in (-2100, -450, -372, -329, -268, -189, -154, -118, 100, 143, 255, 351):
        print("ML", px, lookup("ml", None, px))
    for st in ("rushyd", "recyd", "td"):
        for p in (0.15, 0.35, 0.6, 0.8):
            print(st, p, lookup("prop", st, p))
