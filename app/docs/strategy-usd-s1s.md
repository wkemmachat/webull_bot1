<!--{"title": "USD · Trend + calm + credit + dips, bear short leg (Strategy 1S)", "group": "The strategies"}-->
# USD · Trend + calm + credit + dips, bear short leg (Strategy 1S)

Trades **USD (ProShares Ultra Semiconductors, 2x chips)** from the 1x chip ETF **SMH**, and in a chip bear market with weak credit it holds **SSG (ProShares UltraShort Semiconductors, −2x chips)** instead of cash. This is **Strategy 1S** of the USD research, round 2 (1 Dec 2026): the pick for **profit**. [Strategy 1+](#/docs/strategy-usd-s1p) is the sturdier one.

Added on 1 Dec 2026 **with no money**, beside [USD · Trend split](#/docs/strategy-usd-trend-split) and the other USD strategies, which keep their money. It trades only after you move money to it (Money → Move), and its LINE alerts start off.

## How it decides

After each US close, from the daily bars of SMH, USD, SSG, LQD and IEF. SMH, LQD and IEF are dividend-adjusted.

| State | Rule | Holds |
|---|---|---|
| **In · hold** | SMH above its **SMA125**, SMH **calm** and **credit OK** | **100% USD** |
| **In · dip** | SMH **below** its SMA125 and SMH's **IBS < 0.30** | 100% USD for one day (50% in a storm) |
| **In · jumpy dip** | SMH above its SMA125 but **not calm**, and **USD's** IBS < 0.15 | 100% USD for one day (50% in a storm) |
| **Short · semis bear** | None of the above, SMH **below its SMA200** and **credit weak** | **50% SSG** |
| **Out** | Otherwise | Cash |

- **Calm**: SMH's 20-day volatility is below its 80th percentile of the last 504 trading days.
- **Storm**: the same volatility above its 99th percentile of the last 252 days. Dips are bought at half size then.
- **Credit OK**: LQD ÷ IEF above its 100-day average. Credit weak = below it.
- IBS = (close − low) ÷ (high − low). A dip day is held from the next open to the following open.
- While the trend is up and calm but credit is weak, it holds cash: no dip buys then.
- A USD signal always replaces the short leg at the next open. Orders start at the next open; between changes it trades only when the holding drifts more than 20 points from its target.

## Backtest results

The bot's own code (type `trend_credit_dip`) on Yahoo daily prices to 30 Nov 2026: decide at the close, trade at the next open, Webull's fee (0.11% a side), cash earns nothing. USD before Feb 2007 is 2 × SMH less 3% a year; SSG before Feb 2007 is −2 × SMH less 3% a year. The research's numbers are in brackets.

| Period | **This strategy** | Strategy 1+ | USD · Trend split |
|---|---|---|---|
| 1 year | +179.7% / −25.1% (183.1 / −24.6) | +123.6% / −39.4% | +21.8% / −41.4% |
| 3 years | +248.3% / −32.7% (243.5 / −31.2) | +181.3% / −39.4% | +125.9% / −41.4% |
| 5 years | +132.5% / −35.0% (131.2 / −34.4) | +100.2% / −39.8% | +82.6% / −41.4% |
| 10 years | **+114.3% / −35.4%** (114.9 / −35.3) | +94.9% / −39.8% | +90.9% / −41.4% |
| 2007–2016 | +40.8% / −42.1% (38.8 / −42.1) | +30.8% / −40.4% | +25.2% / −37.1% |
| 2003–2006 | −10.9% / −61.1% (−11.8 / −62.2) | −2.7% / −55.3% | |
| Since Dec 2002 | +55.7% / **−64.4%** (54.5 / −65.9) | +47.3% / −58.0% | |

Each cell is the return a year / worst fall. 10 years: about 49 trades a year, 61% won.

## Read before giving it money

- **Size for a −60% fall**, not −35%. Over 2003–2006 every USD rule tested lost money; this one lost 10.9% a year with a −61% fall.
- **The short leg is carried by a few bear markets** (2008, 2022, 2025). Alone it won on only 37% of its days.
- **Late orders hurt it badly**: with every order a day late, 10 years made **+9.4% a year** (−73.6% fall), against +21.8% for Strategy 1+. The short leg ends up held on dip-rebound days. Keep *Entries start* on "as soon as the market is open".
- **SSG is thin**: about $11M a day lately, much less before 2025. Check that Webull Thailand lets you buy it, with a small test trade, before moving money. SOXS (−3x) at a third of the size did almost as well in the research (10 years 109.0%).
- Fee 0.25% a side: 10 years +99.4% / −40.0%.

<!--expected:usd_s1s-->
