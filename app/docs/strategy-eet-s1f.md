<!--{"title": "EET · Dollar + credit + calm, fast sell (S1 + fast sell)", "group": "The strategies"}-->
# EET · Dollar + credit + calm, fast sell (S1 + fast sell)

This strategy trades **EET (ProShares Ultra MSCI Emerging Markets)**, a 2x ETF on emerging-market stocks. It is
**Strategy 1 with the fast sell** from the EET research (rounds 1–4, 12 Dec 2026): the version the research said to build
first. It holds EET only while **the dollar is weak, credit is healthy and emerging markets are calm**, and is in cash otherwise.

| State | Rule | Holds |
|---|---|---|
| **In** | All three checks pass | 100% EET |
| **In · counting** | Held, but the dollar or credit check is off | 100% EET, sells after 3 bad closes in a row |
| **Out** | Waiting for all three checks | Cash |

- **Dollar:** DXY (the ICE dollar index, Yahoo *DX-Y.NYB*) below its **200-day average**, or below its close **126 trading
  days earlier**. Either one is enough.
- **Credit:** LQD ÷ IEF (investment-grade corporate bonds against Treasuries, dividends added back) above its **150-day
  average**.
- **Calm:** EEM's **20-day volatility** (daily changes, a year) **at or below its 95th percentile** of the last 252 days.
- **Buy:** all three pass at a US close → EET at the next open.
- **Fast sell:** the **calm check fails** → sell at the next open, without waiting.
- **Slow sell:** otherwise, sell after **3 closes in a row** with any check off.
- About 6 order days a year. Every check is read at the US close; orders go out at the next open.

Added on 12 Dec 2026 **with no money** and **not in the pool**. LINE follows the Automatic setting: off until it joins the pool or holds money. Like every strategy, you add it to the pool (or take it
out) in Money → Strategy pool; until then, in a mode whose pool is on, it shows its signals but does not buy. **Before it
trades Live, run a Webull test trade of EET** (Go-live checklist): the pool waits for one, and it checks that Webull
Thailand lets you buy it. EET is thin (about $0.46M a day, a bid-ask gap of
about 0.3–0.4%): keep the amounts small.

## Read this first

- **Plan on 4–11% a year, not the table below.** The rules were picked after looking at the history. Tests that could not
  see the future (rules chosen each year on past data only) made 4–11% a year.
- **Big falls are still possible.** On the research's 30-year test (1996–2003 built from Vanguard's EM index fund), a
  2000–2002 market with a weak dollar, healthy credit and falling stocks cost about **−55%**.
- **The fast sell needs orders at the next open.** It rests on about 6–8 volatility spikes (May 2006, Feb 2018, early 2020,
  Sep 2024). With every order a day late the gain over plain Strategy 1 disappears.
- **EET's own prices start 4 Jun 2009** in the backtest (as in the research). Before that it is modelled as 2 × EEM's daily
  move minus 4% a year (the fund's fee and the cost of the borrowed half).

## Backtest results

The bot's own code for this strategy (type `dollar_credit_calm`) on Yahoo daily prices to 11 Dec 2026, printed opens.
Return a year / worst fall:

| Period | **Bot**, fee 0.11% | Bot, fee 0.25% | Research (fair-value open, 0.25%) | Hold EET |
|---|---|---|---|---|
| 1 year | 57.7% / −17.3% | 55.8% / −17.5% | 49.7% / −16.2% | −1.6% / −45.8% |
| 3 years | 23.5% / −17.3% | 21.7% / −17.5% | 19.2% / −19.3% | 20.7% / −45.8% |
| 5 years | 12.2% / −27.5% | 11.0% / −28.7% | 10.4% / −27.1% | −0.1% / −58.1% |
| 10 years | 18.5% / −28.5% | 17.5% / −30.1% | 17.5% / −27.1% | 4.9% / −69.1% |
| Jun 2009 – 2016 | 14.8% / −27.3% | 14.3% / −27.3% | 14.7% / −27.3% | |
| May 2004 – Jun 2009 (modelled) | 25.7% / −30.8% | 24.2% / −30.9% | 21.6% / −30.9% | |
| Since May 2004 | **19.0% / −30.8%** | 18.1% / −30.9% | 17.5% / −30.9% | 3.9% / −93.2% |
| Every order a day late, 10 years | 16.0% / −27.5% | | | |
| 1996–2003 (research only) | | | 7.2% / −54.7% | |

- 10 years: in EET 44% of days, 6.6 order days a year, 33 round trips, 64% won.
- At the 11 Dec 2026 close it is in cash (since 17 Sep): DXY 105.51 against its average 100.52 and its level 126 days ago
  99.75 (strong dollar), credit −0.99% (weak), EM volatility 43.5% against a limit of 43.5% (calm, just).
- The bot's 2026 signals match the research's except two days: the bot's April buy and September sell come one close later
  (on today's Yahoo prices DXY closed 98.82 on 9 Apr, above its level 126 days earlier, 98.58).

## What the research found

- **The credit check is the core.** Without it the rule made 9.8% a year over 10 years with a −54% fall; with the dollar
  alone or credit alone it does not hold up. DXY was the only dollar measure that worked.
- **Four rounds, over 100,000 rules:** Strategy 4 (this plus half size in EET when gold and LQD are both above their 200-day
  averages) ranked first, this one second, about 1 point a year behind since 2004 with half the orders. Economic data,
  valuation, votes, refit models and mixes did not beat them.
- **The half-size gold-and-bonds leg** (Strategy 4) can be added later as a second step.

## Expected return

<!--expected:eet_s1f-->

How it is worked out: [Expected returns](#/docs/expected-returns).
