<!--{"title": "USD · Trend + calm + credit + dips, half when credit weak (Strategy 1+)", "group": "The strategies"}-->
# USD · Trend + calm + credit + dips, half when credit weak (Strategy 1+)

Trades **USD (ProShares Ultra Semiconductors, 2x chips)** from the 1x chip ETF **SMH**. This is **Strategy 1+** of the USD research, round 2 (1 Dec 2026): the **sturdier** pick. [Strategy 1S](#/docs/strategy-usd-s1s) makes more but falls further over the long history.

Added on 1 Dec 2026 **with no money**, beside [USD · Trend split](#/docs/strategy-usd-trend-split) and the other USD strategies, which keep their money. It trades only after you move money to it (Money → Move), and its LINE alerts start off.

## How it decides

After each US close, from the daily bars of SMH, USD, LQD and IEF. SMH, LQD and IEF are dividend-adjusted.

| State | Rule | Holds |
|---|---|---|
| **In · hold** | SMH above its **SMA125**, SMH **calm** and **credit OK** | **100% USD** |
| **In · credit weak** | SMH above its SMA125 and calm, but **credit weak** | **50% USD** |
| **In · dip** | SMH **below** its SMA125 and SMH's **IBS < 0.30** | 100% USD for one day (50% in a storm) |
| **In · jumpy dip** | SMH above its SMA125 but **not calm**, and **USD's** IBS < 0.15 | 100% USD for one day (50% in a storm) |
| **Out** | Otherwise | Cash |

- **Calm**: SMH's 20-day volatility is below its 80th percentile of the last 504 trading days.
- **Storm**: the same volatility above its 99th percentile of the last 252 days. Dips are bought at half size then.
- **Credit OK**: LQD ÷ IEF above its 100-day average.
- IBS = (close − low) ÷ (high − low). A dip day is held from the next open to the following open.
- **Why half when credit is weak:** the research found the credit check is a bet on the market regime. It saved the last 10 years (fall −36% instead of −51%) but cost 17 points a year over 2003–2006. Holding half splits the difference: the worst fall since 2003 is −58% instead of −67%.
- Orders start at the next open; between changes it trades only when USD drifts more than 20 points from its target.

## Backtest results

The bot's own code (type `trend_credit_dip`) on Yahoo daily prices to 30 Nov 2026: decide at the close, trade at the next open, Webull's fee (0.11% a side), cash earns nothing. USD before Feb 2007 is 2 × SMH less 3% a year. The research's numbers are in brackets.

| Period | **This strategy** | Strategy 1S | USD · Trend split |
|---|---|---|---|
| 1 year | +123.6% / −39.4% (125.8 / −39.4) | +179.7% / −25.1% | +21.8% / −41.4% |
| 3 years | +181.3% / −39.4% (177.0 / −39.4) | +248.3% / −32.7% | +125.9% / −41.4% |
| 5 years | +100.2% / −39.8% (97.5 / −39.8) | +132.5% / −35.0% | +82.6% / −41.4% |
| 10 years | **+94.9% / −39.8%** (94.8 / −39.8) | +114.3% / −35.4% | +90.9% / −41.4% |
| 2007–2016 | +30.8% / −40.4% (29.9 / −40.4) | +40.8% / −42.1% | +25.2% / −37.1% |
| 2003–2006 | −2.7% / −55.3% (−2.8 / −55.5) | −10.9% / −61.1% | |
| Since Dec 2002 | +47.3% / **−58.0%** (46.6 / −58.1) | +55.7% / −64.4% | |

Each cell is the return a year / worst fall. 10 years: about 49 trades a year, 61% won.

## Read before giving it money

- **Size for a −55 to −60% fall**, not −40%. Over 2003–2006 every USD rule tested lost money.
- Fee 0.25% a side: 10 years +84.2% / −43.0%. Every order a day late: +21.8% / −67.7%.
- The dip buys are the part that worked in every era; the trend hold made nothing before 2009.

<!--expected:usd_s1plus-->
