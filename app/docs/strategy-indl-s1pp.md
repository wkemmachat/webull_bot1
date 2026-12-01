<!--{"title": "INDL · India leads + Nifty-in-dollars trend + SPY dips, vol cap (S1++)", "group": "The strategies"}-->
# INDL · India leads + Nifty-in-dollars trend + SPY dips, vol cap (S1++)

This strategy trades **INDL (Direxion Daily MSCI India Bull 2X)**, a 2x ETF on Indian stocks. It is **S1++** of the INDL
research (round 3, 1 Dec 2026), the most profitable of its rules. It holds INDL only while **India is beating the other
emerging markets**, and is in cash otherwise.

| State | Rule | Holds |
|---|---|---|
| **In · India trend** | The **gate** is on, the **month vote** passes, and the **Nifty 50 in dollars** is in an uptrend | INDL, up to 100% (volatility cap) |
| **In · SPY sell-off (1 day)** | The gate is on and **SPY fell 1.5% or more** on the last US day | INDL for that one session |
| **Out · waiting** | Gate on, but the month vote or the Nifty trend is off | Cash (dip buys still count) |
| **Out** | India is behind emerging markets | Cash |

- **Gate:** INDA ÷ EEM (India against all emerging markets, dividends added back) above its 100-day average, at the last US close.
- **Month vote:** that ratio is above its level of 15, 21 and 30 trading days earlier in at least 2 of the 3.
- **Nifty 50 in dollars:** each Nifty bar divided by USD/INR's previous close, with a **Supertrend (20, 2)** on it. It is read
  at **India's close (17:00 Bangkok), before the US open the same day**, so a change in India counts for that day's US
  session. The bot downloads the Nifty again at 17:20 Bangkok.
- **Volatility cap:** the size is at most 100% and at most **55% ÷ INDL's 20-day volatility** (a year). It is resized only
  when the cap moves more than 10 points. INDL's volatility has been 20–48% since 2010, so the cap mostly bites in crashes.
- **Orders** go out at the US open.

Added on 1 Dec 2026 **with no money** and LINE off. **Before any Live money, run a Webull test trade of INDL**
(Go-live checklist): it also checks that Webull Thailand lets you buy it. INDL is thin (about $1M a day): use small amounts.

## Read this first

- **The research recommends S2++ (the same rules at half size) or S1++ at reduced size.** S1++ is the most profitable, but on
  the 18-year history it made 13.4% a year with a **−41% worst fall**, and it had losing years in 2011–13 and 2015. The
  10-year table below is far better than the long history: expect much less.
- **INDL was a 3x fund until 30 Oct 2020.** The backtest converts those days to 2x (each overnight and each intraday move
  × 2/3, plus a third of a T-bill). Before INDL listed (11 Mar 2010) it is modelled as 2 × EPI's daily move minus 1.6% a year.
  Before Sep 2012 the gate reads EPI ÷ EEM (INDA listed in 2012).
- **It needs orders at the open.** With every order a day late, the whole history makes 1.5% a year.

## Backtest results

The bot's own code for this strategy (type `india_gate`) on Yahoo daily prices to 30 Nov 2026, Webull's fee (0.11% per buy
and per sell), cash earning nothing. Total profit / worst fall (whole history: a year):

| Period | **Bot** | Research (to 27 Nov) |
|---|---|---|
| 1 year | +27.4% / −6.9% | +23.7% / −7.7% |
| 2 years | +60.7% / −6.9% | +57.8% / −7.7% |
| 3 years | +78.3% / −9.0% | +84.4% / −9.1% |
| 5 years | +210.2% / −11.3% | +231.2% / −11.4% |
| 10 years | +479.9% / −15.5% | +524.9% / −16.9% |
| Aug 2008 – Feb 2013 | +33.5% / −24.0% | +67.4% / −32.0% |
| Feb 2013 – Nov 2016 | −4.7% / −39.4% | −4.5% / −40.0% |
| Whole history (Jul 2008 –) | **11.5% a year / −44.0%** | 13.4% a year / −41.4% |
| Fee 0.30% a side, 10 years | +289.4% / −17.7% | +310.7% |
| Every order a day late, 10 years | +123.9% / −26.3% | +119.1% / −24.2% |

- The bot's numbers are a little lower than the research's: Yahoo's prices instead of TradingView's, Yahoo's dividend
  adjustment of EEM for the whole history, and a slightly different conversion of the old 3x fund.
- 10 years: 215 trades including size changes, 61% won.
- INDL held over 10 years: +84% with a −78% worst fall (2x-converted).

## What the research found

- **India leading EM is the key:** with no India-vs-EM filter, only 1 of 2,634 trend rules made money in every period; with
  the gate, 4,090 of 4,674.
- **Round 3** went back to 2008 and found that the round-1/2 rules lost money over 2008–2016. Two changes repaired most of
  it: the Nifty read **in dollars** (a falling rupee no longer looks like an Indian uptrend) and the **volatility cap**.
  Both were chosen after looking at those years, so they are no longer a clean test.
- About 114,700 rule tests over three rounds: rule tuning is at its ceiling. The next evidence is real trading.

## Expected return

<!--expected:indl_s1pp-->

How it is worked out: [Expected returns](#/docs/expected-returns).
