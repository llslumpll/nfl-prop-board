# NFL weekly research log

Verdicts: CONFIRMED = edge > +2 points vs the price, n >= 60, positive in every 2-week block out of sample.
LEAD = beats the price in both halves of the history (n >= 60 each), not yet proven out of sample. DEAD END = doesn't.
"No-vig" = closing moneyline with the book's cut removed; "price paid" includes it. Out of sample (OOS) starts at week 14 of 2026.

## Dec 15, 2026: week 14 (first OOS week, 15 games)

**Nothing CONFIRMED.** One week is far too small to settle anything (most factors have 0-8 OOS games).

### Data notes
- `data/kalshi_history_nfl.json` stops at week 13: the Tuesday job had not run yet. Week 14 rungs were rebuilt from the
  repo's own 20-minute history of `kalshi_ladders_nfl.json` (last quote within 45 min of kickoff) and settled from
  `player_stats_2026.parquet`. On weeks 12-13 that method agrees with Kalshi's results on 8,589 of 8,590 rungs.
  Only 10 of 15 games had box scores (missing: LAC-LV, NYG-SEA, LA-SF, BUF-GB, PIT-JAX). Re-grade next week from the history file.
- **Correction to the Dec 6 test:** in `trap.py`, `F.div` is a pandas method, not the column, so `div_road` and `look_div`
  were always empty and had never been tested. They are now (`nfl_lib.py`, `grade_trap.py`). The "no factor beats the price in both
  halves" conclusion still holds once the book's cut is included.
- Beat-reporter posts stop at Dec 11 21:55 UTC (the hourly logger is paused: its computer has been offline since Dec 12), so there is no Sunday Dec 13 inactives data.

### 1. Trap factors, favorites (`grade_trap.py`): won % minus no-vig price, then ROI per bet
| Factor | 2010-17 | 2018-25 | 2026 wk 1-13 | OOS wk 14 | OOS ATS | Verdict |
|---|---|---|---|---|---|---|
| All favorites | +0.5, -1.8% (n 2035) | -0.0, -3.5% (2118) | +1.0, -2.3% (192) | 66.7% vs 66.4% (15) | 6-9 | baseline |
| Short rest | +2.7, +1.6% (207) | -0.0, -2.8% (205) | -6.5 (17) | 2-1 (3) | 1-2 | DEAD END |
| Opponent off bye | +0.6, -1.7% (99) | +0.5, -1.4% (93) | +1.7 (7) | 1-1 (2) | 0-2 | DEAD END |
| Letdown (won by 21+) | +1.0, -0.7% (242) | -0.4, -4.6% (217) | +2.0 (21) | 2-0 (2) | 1-1 | DEAD END |
| Lookahead (site rule) | +0.4, -1.3% (567) | +1.4, -1.3% (635) | +7.1 (68) | 5-3 (8) | 2-6 | DEAD END |
| West coast 1 PM | -3.7, -8.1% (65) | +4.3, +3.0% (94) | -7.7 (7) | 1-0 (1) | 0-1 | DEAD END |
| Division road | +2.3, +0.8% (275) | +1.0, -1.8% (308) | -4.5 (23) | none | none | DEAD END |
| 4+ win streak | +2.8, +0.9% (221) | +1.2, -1.2% (241) | +9.1 (22) | 2-0 (2) | 1-1 | DEAD END |
| Opponent off a 21+ loss | -0.4, -1.1% (235) | -4.6, -9.9% (236) | +1.3 (23) | 1-0 (1) | 0-1 | DEAD END |

"DEAD END" is the history verdict; the task keeps grading them weekly. No factor returns a profit at the posted price in both halves.

### 2. "WON / HITS above price" tags (`grade_pricetags.py`)
Walk-forward: each tag uses only earlier seasons / weeks. Points vs price paid, +/- is a 95% range clustered by game.
| Sample | History beat the price | History did not |
|---|---|---|
| Moneylines 2013-17 | -3.9 +/-3.4 (n 719) | -0.2 +/-1.3 (1825) |
| Moneylines 2018-25 | -1.2 +/-2.7 (1137) | -1.8 +/-1.0 (3101) |
| Moneylines 2026 wk 1-13 | +2.2 +/-9.7 (80) | -3.3 +/-2.6 (304) |
| Moneylines OOS wk 14 | 2 of 6 won (-10.1) | 13 of 24 won (-0.0) |
| Kalshi sides wk 4-8 | -0.8 +/-0.8 (13,487) | -0.9 +/-0.4 (29,111) |
| Kalshi sides wk 9-13 | -0.5 +/-0.9 (9,802) | -0.9 +/-0.3 (35,926) |
| Kalshi sides OOS wk 14 | -1.7 +/-2.3 (1,133) | -0.5 +/-0.6 (5,165) |

- Verdict: **DEAD END** as a predictor. A band that beat its price before does no better afterwards.
- Exception, **weak LEAD**: the strict green tag (whole 95% range above the price) on Kalshi rungs: +3.7 +/-10.5 (n 86, wk 4-8),
  +9.2 +/-8.9 (n 93, wk 9-13), OOS 8 of 11 hit (+14.0 +/-27.6). Rare, and by 2-week block it was not steady (wk 6-7: -20.8 on n 11).
  The green tag almost never appears on moneylines (3 sides since 2013).

### 3. Beat-reporter timing (`grade_beat.py`)
- 16 QB/RB/WR/TE player-weeks with a pre-game OUT/inactive post (Dec 5-11). Only 4 are also in `news.json`: the reporters were
  12.0 h earlier (Jadarian Price) and 30.4 h earlier (Quinshon Judkins), the site was 7.8 h earlier (Cam Skattebo) and 2.4 h earlier
  (Tyler Shough). Logging began Dec 5 about 20:00 UTC, so for players already known to be out the logged post isn't the first one.
  The injuries parquet has no timestamps, so it can't be used for lead time.
- Teammates' rungs (10-90c), average move after the post: +0.3c in 1 h, +0.2c in 4 h, +0.5c by kickoff; other teams' rungs: -0.0c, +0.0c, +0.3c.
  Scheduled OUT news is already priced.
- The one real surprise: Tee Higgins scratched in warmups (posted 16:33 UTC Dec 6). Bengals rungs rose 4.3c on average within the hour;
  Iosivas's average rung went from 18c to 28c by the next 20-minute snapshot.
- Buying every teammate YES at the first ask after a post: -4.1 points vs price (n 1,908 rungs, 16 players, heavily correlated).
- Verdict: **no edge so far**, sample tiny. Keep logging; late scratches (under 2 h to kickoff) are the only case worth watching.

### 4. New ideas (`ideas_wk14.py`, re-checked with separate code in `recheck_wk14.py`)
- **Wind 10+ mph, game UNDER (outdoor/open roof): LEAD.** vs the posted closing under price: 2010-17 52.7% vs 51.1%
  (+1.6 +/-4.3, ROI +3.2%, n 518); 2018-25 58.5% vs 51.6% (+6.8 +/-4.6, ROI +13.2%, n 448). 10-14 mph alone: +2.3 (n 337) / +7.8 (n 296).
  By 4-season block: -1.6, +5.3, +8.1, +5.1. Cautions: the cutoff was picked after seeing several buckets; 15+ mph is weaker in 2010-17 (+0.4) and
  20+ mph flips sign; this is the wind RECORDED at the game, not the forecast you would bet on; 2022 has wind for only 51% of games.
  2026 wk 1-4: 6 of 12 under. nflverse has no 2026 wind after week 4, so OOS grading needs a forecast source.
- **Favorite facing a backup QB's first start: weak LEAD.** (Backup = fewer starts this season than the team's most-used QB, after 3+ team starts.)
  2010-17 75.0% vs 70.5% no-vig (+4.5; +2.8 vs price paid; ROI +4.5%; n 140); 2018-25 75.7% vs 71.4% (+4.3; +1.8; ROI +2.1%; n 181);
  2026 wk 1-13 +1.3 no-vig, -1.6 vs price paid (n 20); no OOS game in week 14. ATS is not consistent (54.9% then 46.0%). Most of it comes from weeks 16+
  (+10.4 no-vig, ROI +12.8%, n 72); weeks 1-15 of 2018-25 lost money (ROI -1.4%, n 135). 95% ranges include zero.
- Favorite facing any backup start: +3.1 / +2.0 no-vig but ROI -0.9% in 2018-25: DEAD END. Backup underdogs lose to the price in both halves. Totals with a backup: DEAD END.
- **Kalshi rungs that moved 3c+ in the last 2 hours: DEAD END for now.** 9,650 rungs, weeks 12-14. Following a rise: -12.9, +6.2, +7.3 by week (all -0.2 +/-9.6, n 265).
  Following a fall with NO: -5.9, -0.3, +9.1 (all -1.1 +/-9.7, n 139). Only 3 weeks of snapshots exist, so this is not yet a real both-halves test.

### Next week
Re-grade week 14 from the history file, then week 15; wind and first-start backups OOS. Untested: referee crews (2026 referee column is blank), travel distance, divisional rematches, Thursday underdogs.

## Dec 22, 2026: week 15 (OOS now weeks 14-15, 31 games)

**Nothing CONFIRMED.** One new weak LEAD (long-trip road underdogs). The Kalshi green-tag lead faded.

### Data notes
- `data/kalshi_history_nfl.json` now has weeks 14 and 15, so both are graded from Kalshi's own results (week 14 is no longer from box scores).
- Beat-reporter logging is running again (posts Dec 15-22, 589 total). Kalshi snapshots rebuilt with `kalshi_snaps.py` (2,007 snapshots).
- Wind OOS still can't be graded: nflverse has no 2026 wind/temp after week 4 and no weather source is reachable from the research run.
- `nfl_lib.py` now also holds stadium coordinates and `miles()` (used by `ideas_wk15.py`).

### 1. Trap factors, favorites, OOS weeks 14-15 (`grade_trap.py`): won vs no-vig price, ROI, ATS
| Factor | OOS n | Won vs no-vig | ROI | ATS |
|---|---|---|---|---|
| All favorites | 31 | 62.9% vs 67.7% (-4.8) | -11.2% | 13-18 |
| Short rest | 6 | 66.7% vs 67.4% (-0.7) | -2.3% | 3-3 |
| Opponent off bye | 4 | 75.0% vs 63.3% (+11.7) | +11.1% | 2-2 |
| Letdown | 3 | 3-0 (+24.6) | +29.7% | 1-2 |
| Lookahead | 15 | 60.0% vs 68.5% (-8.5) | -18.9% | 5-10 |
| West coast 1 PM | 1 | 1-0 | | 0-1 |
| Division road | 1 | 1-0 | | 0-1 |
| 4+ win streak | 3 | 3-0 (+20.3) | +22.3% | 2-1 |
| Opponent off a 21+ loss | 4 | 4-0 (+22.0) | +25.2% | 1-3 |
All still DEAD END on history; OOS counts are far too small to say anything. Favorites as a group lost to the price both OOS weeks.

### 2. "WON / HITS above price" tags (`grade_pricetags.py`), points vs price paid
| Sample | History beat the price | History did not |
|---|---|---|
| Moneylines OOS wk 14-15 | -3.7 +/-23.3 (n 17) | -1.4 +/-9.2 (43) |
| Kalshi sides OOS wk 14-15 | -1.8 +/-1.4 (3,592) | -0.7 +/-0.4 (16,048) |
| Kalshi strict green tag OOS wk 14-15 | 61.0% vs 65.6% (-4.6 +/-11.1, n 41) | |
- Verdict: **DEAD END** confirmed. Bands that beat their price before did slightly WORSE out of sample (-1.8 vs -0.7).
- The green-tag weak LEAD from week 14 (+14.0 on n 11 from box scores) is now -4.6 on n 41 with Kalshi's own results: **downgraded to DEAD END**.

### 3. Beat-reporter timing (`grade_beat.py`, weeks 14-15)
- 45 QB/RB/WR/TE player-weeks with a pre-game OUT/inactive post. 7 also in `news.json`: reporters first in 6 of 7, median 23.3 h earlier (mean 34.8 h).
- Teammates' rungs after the post: +0.1c in 1 h and +0.3c by kickoff for posts more than 2 h before kickoff (other teams: +0.0c / +0.3c): priced.
- Posts under 2 h before kickoff (mostly the official inactives list, 15 players): teammates' rungs +0.3c in 1 h (other teams +0.0c), +0.4c by kickoff.
  Buying every teammate YES (10-90c) at the first ask after the post: **+5.6 points (1,792 rungs)** vs -2.2 (3,647 rungs) for earlier posts.
  Only 15 players and rungs within a team are strongly correlated, so this is a watch item, not a lead. All weeks 13-15: -0.7 (n 6,534, 54 players).

### 4. New ideas (`ideas_wk15.py`, re-checked with separate code in `recheck_wk15.py`)
- **Road underdog traveling 2000+ miles (moneyline): weak LEAD.** vs price paid: 2010-17 34.3% vs 31.5% (+2.8, ROI +1.5%, n 137);
  2018-25 40.5% vs 34.1% (+6.4, ROI +26.6%, n 121); 2026 wk 1-13 -1.0 (n 12); OOS 0-1. By 4-season block +1.7, +3.8, +10.9, +1.2 (ROI -3.5% in 2014-17).
  ATS 54.1% / 53.8%. Cautions: threshold-sensitive (1500+ mi loses in 2010-17: -1.6; 2200+ holds: +5.0 / +4.7 but n 87 / 67);
  95% ranges (about +/-6 points per half) include zero; most of 2018-25 comes from 2018-21. Both directions (west->east +3.3, east->west +4.9) and both kickoff windows are positive.
  The home side of these games: -2.3 / -10.5 vs price.
- **Thursday-night underdogs: DEAD END.** -5.3 (n 122) and -3.7 (n 144) vs price paid; road dogs worse. ATS 45.8% / 52.2%. (2026 wk 1-13 +13.5 on n 14 is noise.)
- **Divisional rematches: DEAD END.** Team that lost the first meeting: -0.0 (n 378) / -0.6 (n 374) vs price paid, ROI -5.6% / -4.2%; ATS 54.1% / 51.6% (not both halves above 52.4%).
  Lost by 14+: -5.6 / -0.1. Lost first meeting and favored now: +4.8 then -1.0. Won first meeting, favored: +0.2 / -3.1.
- **Favorite facing a backup QB's first start (week-14 weak LEAD):** no OOS game in weeks 14-15 (2 pending in week 16: CAR vs PIT, TB vs ATL). History unchanged
  (+3.0 / +2.4 vs price paid, n 138 / 178 with neutral-site games now excluded).

### Next week
Grade week 16: the 2000+ mile road underdogs, backup-QB first starts (CAR, TB), late-inactive teammate rungs. Re-run the Kalshi last-2-hour move test with weeks 12-16.
Still untested: referee crews (2026 referee column blank), Kalshi passing rungs vs wind (needs a forecast source).

## Dec 29, 2026: week 16 (OOS now weeks 14-16, 47 games)

**Nothing CONFIRMED.** One new LEAD (Kalshi rungs that rose 3c+ in the last 2 hours: follow with YES). Referees and late-season bad teams: DEAD END.

### Data notes
- `kalshi_history_nfl.json` now has week 16 (5,886 rungs). Snapshots rebuilt with `kalshi_snaps.py` (2,559 snapshots, 6.6M quotes). Research run needs `pip install pyarrow polars`.
- Beat-reporter posts through Dec 29 12:30 UTC (759 posts). nflverse still has no 2026 wind after week 4 and referees only for weeks 1-4, so wind and referee OOS can't be graded.
- Week 16 favorites went 14-2 vs 10.3 expected (no-vig), which lifts every favorite-side number below.

### 1. Trap factors, favorites, OOS weeks 14-16 (`grade_trap.py`, summary + 2-week blocks in `oos_wk16.py`)
| Factor | OOS n | Won vs no-vig | vs paid | ROI | ATS | wk 14-15 / wk 16 |
|---|---|---|---|---|---|---|
| All favorites | 47 | 71.3% vs 66.6% (+4.7) | +2.0 | +3.4% | 22-23 | -4.8 / +23.1 |
| Short rest | 6 | 66.7% vs 67.4% (-0.7) | -3.5 | -2.3% | 3-3 | -0.7 / none |
| Opponent off bye | 4 | 75.0% vs 63.3% (+11.7) | +9.1 | +11.1% | 2-2 | +11.7 / none |
| Letdown | 5 | 5-0 (+31.7) | +28.9 | +44.7% | 3-2 | +24.6 / +42.3 |
| Lookahead | 20 | 70.0% vs 68.8% (+1.2) | -1.6 | -4.4% | 6-12 | -8.5 / +30.0 |
| West coast 1 PM | 2 | 2-0 | | | 0-2 | |
| Division road | 2 | 2-0 | | | 1-1 | |
| 4+ win streak | 4 | 75.0% vs 73.0% (+2.0) | -1.0 | -8.3% | 2-2 | +20.3 / -52.9 |
| Opponent off a 21+ loss | 6 | 6-0 (+24.3) | +21.2 | +28.7% | 2-4 | +22.0 / +29.0 |
All still DEAD END on history (unchanged); OOS n too small. Re-checked with separate code from games.csv (47 games, 33.5 wins vs 31.3 expected).

### 2. "WON / HITS above price" tags (`grade_pricetags.py`), points vs price paid, OOS weeks 14-16
| Sample | History beat the price | History did not |
|---|---|---|
| Moneylines | 32.0% vs 45.3% (-13.3 +/-18.5, n 25) | 56.7% vs 54.6% (+2.2 +/-6.8, n 67) |
| Kalshi sides | -1.4 +/-1.0 (n 5,528) | -0.9 +/-0.4 (n 24,352) |
| Kalshi strict green tag | 59.6% vs 64.1% (-4.4 +/-9.1, n 57) | |
- Verdict: **DEAD END** (third straight week). Bands that beat their price before still do no better, slightly worse.

### 3. Beat-reporter timing (`grade_beat.py`, weeks 13-16)
- Week 16: 21 QB/RB/WR/TE player-weeks with a pre-game OUT/inactive post; 8 also in `news.json`, reporters first in all 8, median 18.8 h earlier (mean 19.6 h).
  All weeks 13-16: 75 player-weeks, 18 in news.json, reporters first in 15, median 19.0 h earlier (mean 22.3 h).
- Teammates' rungs (10-90c) after the post, all weeks: +0.2c in 1 h, +0.2c in 4 h, +0.4c by kickoff (other teams +0.0c / +0.1c / +0.3c): priced.
- Late posts (under 2 h to kickoff) watch item: week 16 had only 2 (Tank Dell, Kaleb Johnson), buy-teammates -11.7 (270 rungs). All weeks: 19 players,
  teammates' rungs +0.6c in 1 h (others +0.0c), buy every teammate YES at the first ask after the post +3.2 (2,298 rungs) vs -6.8 (6,993 rungs) for earlier posts.
  Still a watch item (19 players, correlated rungs), not a lead. Christmas-week Thursday/Friday games left few official-inactives posts.

### 4. Earlier leads, OOS
- **Favorite facing a backup QB's first start (weak LEAD):** first OOS games in week 16, both won and covered (CAR 16-6 at PIT, TB 26-9 at ATL; both 61% no-vig). OOS n 2.
- **Road underdog traveling 2000+ miles (weak LEAD):** OOS n 1 (lost). No 2000+ mile road underdog in week 16.
- **Wind 10+ mph unders (LEAD):** still ungradable (no 2026 wind data).

### 5. New ideas (`ideas_wk16.py`, re-checked with separate code in `recheck_wk16.py`)
- **Kalshi rung mid rose 3c+ from 2 h before kickoff to the last quote (<= 45 min before), buy YES at that last ask: LEAD.**
  Weeks 12-14 +3.8 +/-9.7 (n 319, 36 games); weeks 15-16 +3.8 +/-9.3 (n 247, 31 games); all +3.8 (n 566), **+2.0 after Kalshi's taker fee**. By week -12.9, +6.2, +13.5, +8.9, +0.7;
  2-week blocks -3.8, +11.7, +0.7, so NOT steady. Cheap rungs carry it (ask under 20c +8.7, n 115; 20-40c +6.1; 60c+ negative). The NO side of the same rungs is -5.1.
  Correction: the week-14 run had weeks 12-14 at -0.2 (n 265); week 14 is now settled from Kalshi's own results and the snapshot rebuild is fuller (week 14: +7.3 -> +13.5).
  Falls (3c+ down, either side) and 5c+ rises in weeks 12-14 (-0.9) don't hold: DEAD END. Only 5 weeks of snapshots; the 95% ranges include zero.
- **Referee crews: DEAD END.** Walk-forward tags from all earlier seasons (ref with 32+ games): OVER refs (history 54%+ overs) +3.2 vs price (n 180, 2012-17) then -4.0 (n 264, 2018-25);
  UNDER refs +0.9 then -3.0 (n 192 / 626); home-ATS refs -0.4 / -1.3; road-ATS refs -0.5 (n 333) then +2.1 (n 560). Refs' over rates are fairly stable between halves (corr +0.78, only 5 refs with 60+ games in both),
  but the market prices it. 2026 OOS impossible (referees only for weeks 1-4).
- **Late season (weeks 15+), bad teams (win% <= .35): DEAD END.** Favorite vs a bad team +3.8 vs paid (n 132) then -2.4 (n 158); the same in weeks 6-14 (+2.9 / -2.1), so not a late-season effect.
  Bad underdog vs a .600+ team -10.1 / -2.0 (n 68 / 78). Bad home underdog -0.5 / -1.6. Bad-vs-bad favorite +20.3 / +8.3 but n 16 / 22 (too few; OOS 4-0).

### Next week
Grade week 17: Kalshi last-2-hour rises (new LEAD; watch the cheap-rung split and the fee), backup-QB first starts, 2000+ mile road underdogs, late inactives.
Still untested: Kalshi passing rungs vs wind (needs a forecast source), short-week travel (Thursday after a road game), playoff-clinched teams resting starters (week 17-18).
