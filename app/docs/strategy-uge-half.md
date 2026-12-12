<!--{"title": "UGE · Half in each: S&P cross + calm staples, credit band, RSI dips (1+ and 2+)", "group": "The strategies"}-->
# UGE · Half in each: S&P cross + calm staples, credit band, RSI dips (1+ and 2+)

This strategy trades **UGE (ProShares Ultra Consumer Staples)**, a 2x ETF on US consumer staples (XLP). It is **Half in each**
from the UGE research (rounds 1–3, 12 Dec 2026), ranked first: half the money follows **Strategy 1+**, half **Strategy 2+**,
and the halves are set back to equal on the first trading day of each year. Both halves are one position in UGE.

| Half | Holds UGE while | On other days |
|---|---|---|
| **Strategy 1+** | SPY's 50-day average is above its **250-day** average and XLP's 60-day volatility is under 20% | XLP dips |
| **Strategy 2+** | SPY's 50-day average is above its **200-day** average, XLP is calm, and the **credit band** is on | XLP dips |

- **Calm:** XLP's 60-day volatility (daily changes, a year, dividends added back) under 20%.
- **Credit band (2+ only):** LQD ÷ IEF against its 150-day average. It turns on above **+0.5%** and off below **−0.5%**;
  in between it stays as it was. The research found the band width fragile (0.75% would have made 24% instead of 55% last
  year), so keep it at 0.5.
- **Dips:** on a day a half is not holding, XLP RSI(2) below 15 while XLP is under its 200-day average buys that half. It
  sells after the first XLP close above the day before's high, or after 5 closes.
- **Size:** 100% UGE when both halves are in, about 50% when one is (each half grows with what it holds during the year).
- Orders at the next open, like the bot's other strategies.

Added on 12 Dec 2026 **with no money** and **not in the pool**. LINE follows the Automatic setting: off until it joins the pool or holds money. Like every strategy, you add it to the pool in
Money → Strategy pool. **Before it trades Live, run a Webull test trade of UGE** (Go-live checklist). UGE is small (about
$8.5M in the fund, about $1.3M traded a day): keep amounts small.

## Read this first

- **Plan on 6.5–10.7% a year, not the table below.** The rules were refined after seeing the whole history; choosing rules
  each year from the first broad search, with only the data known then, made 6.5–10.7% a year over 2007–2026. Expect roughly
  what holding UGE gives, with about half the fall.
- **UGE changed index on 17 Mar 2023** (it followed Dow Jones US Consumer Goods, with Tesla, before). The backtest uses
  UGE's own prices from 20 Mar 2023 and **2 × XLP's daily move minus 3.9% a year** before that (the fund's fee, the borrowed
  half and the real fund's measured shortfall), as the research did.
- The 2008 result relies on dip trades in the crash; fills that good are doubtful in a fund this thin.

## Backtest results

The bot's own code for this strategy (type `staples_half`) on Yahoo daily prices to 11 Dec 2026, printed opens.
Return a year / worst fall:

| Period | **Bot**, fee 0.11% | Bot, fee 0.25% | Research (fair-value open, 0.25%) | Hold UGE |
|---|---|---|---|---|
| 1 year | 40.8% / −12.2% | 40.3% / −12.3% | 39.4% / −12.7% | 24.4% / −21.4% |
| 3 years | 21.0% / −17.4% | 20.4% / −17.4% | 19.3% / −17.4% | 13.2% / −22.0% |
| 5 years | 14.3% / −24.5% | 13.2% / −24.6% | 13.0% / −24.5% | 4.3% / −34.6% |
| 10 years | 15.8% / −27.1% | 14.8% / −27.4% | 14.8% / −27.3% | 9.3% / −46.0% |
| 2000–2006 | 15.6% / −20.8% | 12.9% / −21.8% | 12.2% / −21.9% | |
| 2007–2016 | 23.1% / −27.3% | 21.8% / −27.9% | 22.6% / −27.8% | |
| **2000–2026** | **18.5% / −27.3%** | 16.9% / −27.9% | 17.0% / −27.8% | |
| Every order a day late, 10 years | 14.6% / −28.0% | | | |

- Each half on its own matches the research too (fee 0.25%, 10 years): Strategy 1+ 14.6% / −30.8% (research 14.7% /
  −30.7%), Strategy 2+ 14.9% / −28.4% (14.7% / −28.4%).
- 10 years: in UGE 87% of days, about 8 order days a year.
- At the 11 Dec 2026 close: Strategy 1+ in (SPY's 50-day average 3.6% above its 250-day; XLP volatility 18.5%, close to the
  20% limit), Strategy 2+ out (credit 1.0% below its average, band off) → about 43% UGE.

## What the research found

- **Timing adds little return to UGE; it mainly cuts the falls** (2000–2009: hold −66%, the halves +261%).
- **Strategy 2+** is the better single rule (smallest falls, ahead over 1–5 years); **Strategy 1+** is the sturdiest (fewest
  orders, least hurt by cost and late fills). Half in each smooths them: only three losing years since 2000.
- No fundamental or macro signal beat them (41 filters). Holding gold while out looked better on paper but was a gold bet,
  and the bot already runs gold strategies.

## Expected return

<!--expected:uge_half-->

How it is worked out: [Expected returns](#/docs/expected-returns).
