<!--{"title": "Dashboard", "group": "Using the app"}-->
# Dashboard

## With the strategy pool on

When the [strategy pool](#/docs/pool) is on for the mode you are looking at, the Dashboard is built around four questions,
top to bottom:

1. **Does anything need me?** Problems only, each with what to do: a Webull login ending, the account not readable, buys
   waiting for buying power, a cross-check problem, a member waiting over a day for money, LINE failures, no recent backup, or
   the fall from the top past the worst fall in the pool's backtest. When there is none, one green line lists the routine
   checks that are fine. Below them, the **pool alerts** when they apply ([Strategy pool → Alerts](#/docs/pool)): the monthly
   add reminder (*Add money to the pool* · *Done this month*), *Good time to add extra money* (green), the real pool behind its
   backtest, and a member past its backtest's worst fall (*Open strategy* · *Take it out…*). A LINE monthly budget running
   low shows here too.
2. **How much, and how is it doing?** The pool's value (strategies + free cash), today, this month, the **real return**
   (time-weighted: adding or taking out money does not move it), profit since start, money put in, and the result **since the
   pool started**.
3. **Is it working as expected?** What to expect a year (the backtest's typical year), the fall from the top against the backtest's worst, and
   money at work against the backtest's average. For the first 20 trading days of the pool it says *too early*.
4. **What happens next?** Tonight's decision time, the orders planned for the next open (with the pool money each buy gets), and
   the free cash after.

Below that, **Expected vs real**, measured only against the pool backtest of today's members (no hand-set plan since
9 Dec 2026). Two yardsticks, switched at the top of the card (the choice is kept in this browser): **Typical year** (the
default: the middle of all the backtest's 12-month stretches since its start, half better and half worse) and **10-year
average** (the backtest's average a year over the last 10 years; the other one shows as a dashed line). It shows expected a
month, a year and by now (in % and in $ on today's pool) against the real result of the current year of the record, a chart
of the year with the backtest's normal range, and a table of each month: real, expected, the normal range and a result
(*Too short* under 5 trading days; a full month is *Below range* / *Below expected* / *Above expected* / *Above range*). The
footer says what the rest of the year needs, whether Live followed its own backtest over the same weeks (the market or the
bot), and the backtest's worst fall and bad year (1 in 10). The **normal range** is the backtest's own 10th–90th percentile
over that many months. The year's verdict counts from 3 months in.

Then **Goal**: type a target (or pick $250k–$5M) and how long you give it (3/5/7/10 years, − / +, or an exact month); a preview shows the monthly top-up before you save. The card says how much to **top up this month** for an
**80% chance**. It runs 2,000 possible paths from the pool backtest of today's members, using its weekly returns from the
first day most of today's members had history, in 6-month blocks put together in new orders. The top-up is the smallest
monthly amount at which 8 of 10 paths end at or above the target. The month's number is fixed the first time the month is
seen (and goes out on LINE with the monthly add reminder). It is worked out again only when the lineup, the goal or the
plan changes, and the change is logged.

**Plan on: Realistic (default) or Backtest.** The backtest was picked on the same years it is tested on, so the realistic
plan lowers it by evidence. Each strategy has an evidence factor from its research: walk-forward (rules picked on past
years only) ÷ the same rules picked with hindsight over the same years; else the research's own planning figure ÷ its
backtest; else 0.5. The pool's factor is the lower of the members' plain average and their average weighted by money use
in the pool backtest. Plan = pool backtest × factor, at most **30% a year until the pool has run a year Live**; in that year
a Behind strategy check lowers it further. After a year the cap comes off and Live counts: plan = evidence × (1 − t) +
Live × t, t = weeks ÷ (weeks + 26). It is never above the backtest. The paths keep the backtest's real weeks, each lowered
so the long-run return is the plan. **How the plan is worked out** shows each step, and **Evidence by member** each
factor, its money use and where it comes from. Adding or removing a member works it all out again (a member without
research evidence gets 0.5); the one-year clock belongs to the pool and does not restart.

**On track?** draws the plan's middle path and its 8-in-10 range from now to the goal month with this month's top-up, what
you have at each month end, the middle path with no top-ups and the target. **vs plan path** compares today's value (less
this month's top-ups) with where last month's plan put it: under its 10th percentile is Behind, over its 90th Ahead.
The card also shows what next month's top-up becomes after a flat, +10%, −10% or −10%-then−5% month (a bad month is spread
over the months left, never one lump, and it never asks you to take money out), other ways to an 80% chance with the same
plan (a year or two later, 75% or 50% of the target) and **Your top-ups**: each month's suggestion against what you gave
the bot that month (Money page: Webull → bot, less bot → Webull; moves inside the bot do not count), the difference, the
value, the plan it used and the chance after.

The Goal card also checks the strategies (with the Backtest plan; with Realistic it feeds the steps above): live against its own backtest over the same weeks (weekly reports, today's
members only), from 13 weeks on. Only a shortfall counts, and only part of it: believed = shortfall × weeks ÷ (weeks + 26),
half at 6 months, because a short record is mostly luck. **Watch** (live below the normal range now, or a member holding
money is Faded or Behind): the backtest number stays and the cautious one (the same paths with returns lowered by the
believed shortfall) is shown beside it with the chance if you stay. **Behind** (below the normal range 13 weekly reports
in a row): the card switches to the cautious number by itself and shows before → after; it switches back when the check
clears. Both switches are logged and the LINE line says which number it is.

Below: **Real vs backtest** (the real return since the start against the backtest's usual range, drawn from the day the pool
started), **Members now** (in a trade · buys at the next open · waiting, with the reason: group cap, inverse limit or free cash · money coming back; members with no signal
as chips), **Pool backtest · today's members** (value from 100 on a log scale for 5Y / 10Y / since the start, the
under-water chart with the 80/85/90th percentile depths and today, and *After a fall this deep*), **Money at work** (today's
share in trades split into bets on a rise, bets on a fall and cash; how many members hold something; where today ranks among the
backtest's days, counted from the first day most of today's members had history; and the backtest's average share in trades
and members holding in named bad times — 2020 Covid crash, 2022 bear market, 2025 tariff drop … — and good times, in dollars at
today's pool. *Light* / *Normal* / *Heavy* = below the 25th / between / above the 75th percentile. It describes what the trend
has been, not a forecast), **Where the money is** (by market, with the group cap), **New 2x ETFs** ([2x ETF watch](#/docs/etf-watch)), the
**Profit & loss by strategy** card described below, **Month by month** (real, time-weighted; darker cells are outside the
usual month), **What to expect from this mix** (the pool backtest: plan a year after a haircut, worst fall, a bad year,
1/3/5/10 years and the whole history), **Traded** and **Recent activity**.

The bot's value includes the pool's free cash while the pool is on (that cash makes no profit or loss of its own, so profit is
the strategies' profit). Records written before 27 Nov 22:31's fix were repaired once.

## Without the pool

- **Next US open** (top of the page): the orders each strategy will send at the next US open, decided after the close.
  - Each row: the strategy, buy or sell, symbol, shares, last price and ≈ value, why (the signal) and what it will hold after.
  - When the plan starts (Bangkok time, with a countdown) and how many lots.
  - Sells are exact. Buys are estimated from the last price: the bot sizes each lot when it sends it.
  - Totals of buys and sells, and a note when two strategies trade the same ETF.
  - Plans already trading show *running* with the rounds left. **Orders** lets you start a plan now or cancel it.
  - Open it in the morning to check the orders against the chart: the arrow on the last candle is the decision, and this list
    is what goes out at the open.
- **Bot equity**: the value of all strategies in the mode you are looking at, with today's change (money added today is left out), the return on net money in,
  and the difference to **buy & hold** (each strategy's money held in its main ETF since it was added).
- **Profit & loss by strategy** (under Bot equity; click **Today** or **Since start** in Bot equity to jump to it): each
  strategy's part of those numbers, worked out exactly like Bot equity (value change minus money moved in or out), so the rows
  always add up to the Dashboard number.
  - Periods: **Today** (the same window as Bot equity's Today), **1W**, **1M**, **3M**, **Since start**. **By month →** opens
    the Profit & loss page (since start and month by month, with month statements and a CSV; see *Profit & loss*).
  - **Bars**: one bar per strategy, green right of $0, red left, best first; the last row is the total. Show them in **$**,
    **% of its money** (each strategy on its own: P&L ÷ all the money it was given, or ÷ its value at the start of the period;
    these do not add up) or **pts of total** (its share of the total %; these add up to the Bot equity %). Hover a bar for money
    put in, value now, P&L, its share, and for Since start how much is **booked** (sold) and **still open** (on shares it holds).
    Click it to open the strategy's Daily P&L.
  - **Over time**: each strategy's running P&L as a coloured band (gains stacked above $0, losses below) and the total as a dark
    line, from the 30-minute value snapshots taken during the regular US session (pre-market and after-hours prices are thin and
    made spikes, so they are left out; the last point is now). Hover for each strategy's part at that time; click a name to hide it.
  - Strategies that hold no money now but made or lost money earlier (sold or stopped) stay in the list, marked
    *no money now*: their result is still part of the total. Strategies that never had money are listed underneath.
  - The table under the chart has the numbers; click a column header to sort. The period, units and view are remembered on this
    device.
- **Account split**: how the broker account is divided between the strategies (most money first), bot unassigned and *not for the bot* (always last).
- **Money in strategies**: a donut of how the money in the strategies is split — the total is all strategies combined; bot unassigned money is not counted. Switch between **Value now** and **Money put in**. Hover or tap a slice for its share; tap a name to open the strategy.
- **What your money is in** (under the donut) has two views; the switch is remembered on this device.
  **By strategy** (the default): what each strategy holds now, from the bot's books. At the top, the total of each symbol
  (value, share of the bot, shares) and of cash. Then one row per strategy with money: a bar of what it holds and the amounts
  (*GLD 11.88 sh $4,226 · Cash $4,578*). Striped cash **waits for a buy signal** (money you added with "wait for the next buy
  signal"); *for planned orders* is cash set aside for buys at the next open; the rest of the cash is where the strategy's
  rule says to be. Click a row for the strategy. **Show N strategies with no money** lists the $0 strategies (all of them are
  always on the Strategies page). At the bottom: the bot's total, **✓ Matches Webull** (the bot's shares per symbol against
  your Webull account) and **Not the bot's**: your own shares, cash not given to the bot and HKD cash (details on Portfolio).
  **By market**: all strategies' holdings together, grouped by what each ETF follows:
  Nasdaq-100 (QQQ, QLD), US tech (IYW, ROM), semiconductors (SMH, USD), Nasdaq-100 stocks (C2-7), S&P 500, gold, silver,
  T-bills and cash. **Acts like** counts a 2x ETF twice: $1,000 in ROM acts like $2,000 in US tech. The top line adds up the
  groups marked with a green edge, because they fall together on a bad tech day (5 Nov 2026: IYW −6.9%, QQQ −5.8%, SMH −8.6%),
  and says what a 10% fall in US tech would cost. That is a rough guide: semiconductors usually move more than the
  Nasdaq-100. It is amber when the US tech part acts like more than 100% of the money.
- **Expected return**: what the money could be worth in 1, 2 and 3 years if it stays split like the donut. Each period shows the
  typical case (research return lowered for Webull's real fee, minus the planning haircut, 30% by default; change it with the
  *Haircut* buttons) and a weak / good case (about 1 in 10 worse / better), plus the worst fall of your split in the backtest.
  The table shows each strategy's plan a year, its 1- and 3-year range, **real vs expected** (Too early / Ahead / Behind /
  Below weak case) and its **bot backtest now** (10 years, at the fee in Settings → Fees; re-run by itself within 10 minutes
  when the fee or a strategy's settings change). It starts with the most profitable strategy (highest plan a year); click any
  column header to sort by it, again to reverse. The choice is remembered on this device.
  **Plan a ratio** opens the ratio planner: a slider and a % for each strategy with the 1/2/3-year result updating live. You can
  save the ratio, then press *Give unassigned money by this ratio*, which opens the Give-to-strategies dialog already filled in.
  *Re-run the check* re-runs
  every backtest for the ranges. Details: [Expected returns](#/docs/expected-returns).
- **Cards**: bot unassigned, active order plans, the last health check, LINE in the last 24 hours.
- **⚠ Near / past its worst fall** on a strategy card: see *Fall from its high* in [Strategies](#/docs/strategies).
- **Strategies**: value, return, today's profit or loss (since the last US close; the last session when the market is
  closed), a 30-day line, the worst fall and longest time underwater from its backtest, the current state and the next check.
- **Look**: light green by default (Settings → Theme for dark or follow the device). The mode switch shows **Live** in green.
- **Layout**: the page stays in a centered column (at most about 1,480 px wide) on large monitors. The top bar lines up with
  it, so your eyes don't travel to the far left and right edges.
- **Next up**: queued plans, the next 4H bar close, the next regime decision, the cross-check and the LINE digest, all in
  Bangkok time.

## Traded (last 3 US sessions)

Under *Next US open*: what the bot bought and sold in the last three US sessions, newest first (today's session counts once the
US market has opened). Times are Bangkok, so a session runs from about 21:30 to 04:00. A session with no trades still shows
(*Every strategy kept what it held*); the newest session with trades is marked **last trade**.

- Totals per session: bought, sold and the fees Webull charged.
- One line per strategy, largest first, with its lots combined per ETF (*Buy 142 USD @ $43.31*), the 4 largest shown and
  *+ N more* for the rest. Tap a line to open the strategy.
- The tag says why: *signal · dip*, *signal · exit* (or the signal's new state), *top-up*, *move*, *stop & sell*, and
  *inside the bot* when shares moved between two strategies without a Webull order.
- An amber note when a strategy's buys that day filled for less than 90% of what its signal asked for (top-ups the same day
  count); the Orders page shows why (buying power, a refused lot …).
- On a phone, one session at a time with tabs.

**Next open (12 Dec 2026).** *What happens next* is a short summary: per start time, how many plans, what is sold (with ×2
when two members sell the same ETF, and roughly how much) and what is bought, a link down to *Members now*, the daily
decision and free cash after. Every plan in full is in *Members now → Buys / sells at the next open*, switches included
(a member that sells one ETF and buys another, such as a bear hedge, marked *switch*: "SELL all 124.87 USD → BUY SSG";
its money still counts as in a trade).
In the pool views a member's signal label shows what the pool does: gold or T-bill parking parts are taken out (the pool
does not park, 28 Nov 2026) and a note says that money stays in the pool's cash, e.g. "HEDGE · 50% QID, rest cash · gold
part (18%) stays in the pool's cash". The strategy's own page keeps its full signal.
