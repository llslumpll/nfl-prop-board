# NFL situational research (started Dec 6, 2026)

Same approach as the NBA site's research/situations: a lead must beat the PRICE (closing moneyline / Kalshi ask),
hold in both halves of the history (2010-17 and 2018-25) and then out of sample (2026 from week 14 on).

- `trap.py`: trap-game factors for favorites vs the closing moneyline and ATS. Needs nflverse/nfldata
  `data/games.csv` in this folder (git clone --depth 1 https://github.com/nflverse/nfldata; copy data/games.csv).
  Dec 6 result: no factor beats the price in both halves (favorites overall 66.5% vs 66.5% priced in 2018-25).
  Closest: favorites vs a team coming off a 21+ point loss won 65.9% vs 70.5% priced and covered 43.8% in 2018-25,
  but not in 2010-17 (-0.4) or 2026 (+0.1).
- Price vs history tags on the site: scripts/pricehits_nfl.py (moneylines since 2010, Kalshi player markets 2026).
  At every price band NFL results sit within a couple of points of the price.
- `LOG.md`: the weekly background research task appends its results here. It never changes the site.
