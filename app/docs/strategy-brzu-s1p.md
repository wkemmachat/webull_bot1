<!--{"title": "BRZU · Brazil vs US strength + dips, election-safe (S1+)", "group": "The strategies"}-->
# BRZU · Brazil vs US strength + dips, election-safe (S1+)

This strategy trades **BRZU (Direxion Daily MSCI Brazil Bull 2X)**, a 2x ETF on Brazilian stocks. It reads its signals from
**EWZ** (the 1x Brazil ETF) and **SPY**. It is **S1+** of the BRZU research (round 2, 30 Nov 2026); round 3 tried twelve new
ideas and found nothing better.

| State | Rule | Holds |
|---|---|---|
| **In · Brazil leads** | EWZ ÷ SPY is **above its 50-day average** but **less than 14% above it**, and EWZ's **MACD (12, 26, 9)** is above its signal line | BRZU at **60% ÷ BRZU's 20-day volatility**, in 25% steps, **at most 75%** |
| **In · dip** | EWZ's **2-day RSI below 10** after a **5% fall over 3 days**, with **SPY above its 200-day average** | **75%** BRZU until the RSI2 closes **above 70**, 10 days at most |
| **Out · election weekend** | Brazil's presidential vote (first and last Sunday of October, every 4 years; next Oct 2030) | Cash from the Friday open, back from the Monday open |
| **Out** | Neither | Cash |

- It holds the larger of the trend and the dip parts.
- **Why the 14% cap:** runs where Brazil was more than 12% ahead of its average lost on average (Brazil, since 2002); the cap
  skipped 36 such stretches, 27 of them losers.
- **Why at most 75%:** the 10-year worst fall of the round-1 rule was one day (18 May 2017, EWZ −16%) at full size.
- **Why the election rule:** BRZU's weekend gaps around the votes were up to +24% and **−51%** (26 Oct 2026).
- Prices for the signals have dividends added back (EWZ pays a large dividend). **Idle cash stays cash**: the research's
  T-bill parking added under 1 point a year after fees.
- **Orders** go out at the next open.

Added on 1 Dec 2026 **with no money** and LINE off. **Before any Live money, run a Webull test trade of BRZU** (Go-live
checklist); it also checks that Webull Thailand offers it.

## Read this first

- **The weakest evidence of any 2x ETF researched.** The same rules on 23 other countries' 2x ETFs made a median of only
  **2.4% a year**: most of the high Brazil return is likely fitted to Brazil's own history. There is no untouched test period.
- **BRZU was a 3x fund until 31 Mar 2020.** The backtest uses BRZU's real prices from 2 Apr 2020 and before that 2 × EWZ's
  daily move minus 3.2% a year (the research's fit: daily correlation 0.9986 with the real 2x fund).
- **Falls of 35–45%** happened in every era. With every order a day late, the 10-year result drops to 12% a year.

## Backtest results

The bot's own code for this strategy (type `rs_dip`) on Yahoo daily prices to 30 Nov 2026, Webull's fee (0.11% per buy and
per sell), cash earning nothing. Return a year (1 year: the total) / worst fall:

| Period | **Bot** | Research (no T-bills, to 27 Nov) | BRZU held |
|---|---|---|---|
| 1 year | +75.9% / −18.0% | +80.2% / −18.3% | −13.6% / −60.3% |
| 2 years | +46.1% / −18.0% | — | +17.9% / −60.3% |
| 3 years | +28.9% / −18.0% | — | −4.3% / −60.3% |
| 5 years | +20.5% / −27.1% | +21.6% / −28.1% | +6.3% / −62.9% |
| 10 years | +19.1% / −34.6% | +20.1% / −34.5% | −6.5% / −87.2% |
| 2002–2009 | +48.6% / −44.8% | — | |
| 2010–2016 | +14.0% / −38.8% | — | |
| 2002–2016 | +31.6% / −44.8% | +33.2% / −44.8% | −0.3% / −98.7% |
| Fee 0.25% a side, 10 years | +16.6% / −35.0% | +16.3% / −34.9% | |
| Every order a day late, 10 years | +12.1% / −43.4% | +13.5% / −43.4% | |

- 10 years: 213 trades including size changes, 61% won.
- The last year includes a lucky dip buy (19 Nov 2026) that caught a +25% gap.

## Expected return

<!--expected:brzu_s1p-->

How it is worked out: [Expected returns](#/docs/expected-returns).
