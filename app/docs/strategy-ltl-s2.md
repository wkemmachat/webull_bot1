<!--{"title": "LTL · Confirmed XLC trend + calm (Strategy 2)", "group": "The strategies"}-->
# LTL · Confirmed XLC trend + calm (Strategy 2)

This strategy trades **LTL (ProShares Ultra Communication Services)**, a 2x ETF on US communication services (XLC: Meta,
Alphabet, Netflix, Disney …). It is **Strategy 2** from the LTL research (rounds 1–4, 12 Dec 2026), ranked first and kept
after four rounds. The signals come from XLC; LTL's own prices are too thin.

| State | Rule | Holds |
|---|---|---|
| **In** | XLC's trend is on and XLC is calm | 100% LTL |
| **Out · not calm** | Trend on, but XLC's volatility is above its limit | Cash |
| **Out · trend off** | 3 closes in a row below the average turned the trend off | Cash |

- **Trend:** XLC (dividends added back) against its **200-day average**. It turns on only after **3 closes in a row above**
  it and off only after **3 closes in a row below** it.
- **Calm:** XLC's **20-day volatility** (daily changes, a year) at or below its **90th percentile** of the last 252 days. It
  acts at once, without waiting.
- About one round trip a year. Orders at the next open, like the bot's other strategies.
- The research's optional volatility cap (also out while XLC's volatility is above 32.5%) is **not** used (your choice).

Added on 12 Dec 2026 **with no money** and **not in the pool**. LINE follows the Automatic setting: off until it joins the pool or holds money. Like every strategy, you add it to the pool in
Money → Strategy pool. **Before it trades Live, run a Webull test trade of LTL** (Go-live checklist): it also checks that
Webull Thailand offers it. LTL is very thin (about $0.09M on a typical day): keep orders around $10,000 or less.

## Read this first

- **Plan on 13–20% a year with falls of 35–55%**, more in a long bust. The table below is what the rule would have made
  looking back; picking rules each year from the years before gave 13–20% over 2019–2026.
- **Its lead comes from sitting out crashes** (2022: hold −66%, Strategy 2 flat). Over 1–3 years it only matches holding.
  The last 12 months lost money for every rule tested (best of 273,504: +4.9%).
- **LTL changed index on 17 Mar 2023** (it was a telecom fund before). The backtest uses LTL's own prices from 20 Mar 2023
  and **2 × XLC's daily move minus 3.5% a year** before that. XLC only started in June 2018, so the bot's backtest starts in
  July 2019 (a year of warm-up); the research's earlier years used a hand-picked stock basket and are not rebuilt here.

## Backtest results

The bot's own code for this strategy (type `trend_confirm_calm`) on Yahoo daily prices to 11 Dec 2026, printed opens.
Return a year / worst fall:

| Period | **Bot**, fee 0.11% | Bot, fee 0.25% | Research (fair-value open, 0.25%) | Hold LTL |
|---|---|---|---|---|
| 1 year | −19.5% / −23.6% | −20.5% / −24.5% | −19.1% / −23.8% | −15.6% / −34.5% |
| 3 years | 25.9% / −24.1% | 25.3% / −25.0% | 25.3% / −24.1% | 26.4% / −34.9% |
| 5 years | 24.7% / −24.1% | 24.3% / −25.0% | 24.2% / −24.1% | 7.0% / −70.0% |
| Since Mar 2023 (today's index) | 34.2% / −24.1% | 33.7% / −25.0% | 34.0% | |
| **Since Jul 2019** | **27.0% / −33.0%** | 26.7% / −33.2% | | 14.5% / −75.1% |
| Every order a day late, 5 years | 23.0% / −29.6% | | 23.3% | |

- About 2 order days a year; in LTL 72% of days.
- At the 11 Dec 2026 close it is in cash: XLC 110.98, 0.12% under its 200-day average (trend off), volatility 27.5% against
  a limit of 24.5%.

## What the research found

- **The calm check matters most**: trend alone made 17.1% a year over 10 years with a −47.6% fall.
- **The 3-close confirmation** gave the same return as switching on the first close, with half the orders, and held up
  best when fills were costly or late.
- Four rounds (about 427,000 rules, 18 histories, 32 economic signals) found nothing better on LTL and its related histories.
  Economic data is the wrong clock for this sector: its 2018 and 2022 crashes came without a recession.

## Expected return

<!--expected:ltl_s2-->

How it is worked out: [Expected returns](#/docs/expected-returns).
