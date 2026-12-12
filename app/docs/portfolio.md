<!--{"title": "Portfolio and idle cash", "group": "Using the app"}-->
# Portfolio and idle cash

## Idle cash box (each strategy page)

A strategy can hold cash it does not use yet. When it does, a box at the top of its page says how much, why, and what
would happen if you act:

- **Waiting for a buy signal**: money you added with *Wait for the next buy signal*. It stays cash until the strategy's
  next BUY (for a regime: a step up, e.g. off → 1x or 0.5x → 2x). **Invest now** puts it to work at today's target.
- **Left over inside the rebalance band**: a small top-up (e.g. $150 on a $2,500 strategy = 6%) is smaller than the
  strategy's rebalance band (10% for most), so the bot leaves it as cash until the next signal or a bigger gap.
  **Top up now** buys toward today's target with that cash only; it never sells anything.

The box also shows the strategy's **next buy signal** in plain words with today's numbers, its **Buy zone** pill when it is
in one, and roughly what the button would buy (e.g. "≈1.92 USD"). Both buttons make a normal split plan from the next check
(limit orders, fractional shares when they are on). Leave it alone and nothing changes. C2-7 baskets never top up (equal
money per stock); their cash joins at the weekly list change.

## Portfolio page (sidebar → Portfolio)

All the money in the mode you are looking at, together:

- **Mix now vs your plan**: each strategy's share next to the ratio you saved (Expected return → ratio planner, or *Try a
  mix → Save as my plan* here). Plan = (money in strategies + bot unassigned) × ratio. **Moves** that close the gaps are
  listed (bot unassigned first, then from the most over-weight strategy); each button opens the usual Money dialog filled in.
  Nothing moves until you confirm there. Gaps under $50 are ignored.
- **Holdings by strategy**: one row per strategy with money, one column per symbol it holds, then Cash, Other and Total. Each
  amount shows its share of the strategy (and the thin bar under it); **Shares** switches the cells to share counts. Under each
  strategy's state: its target now (*GLD 49.5% · cash*). Cash notes: *waits* (added with "wait for the next buy signal") and
  *for orders* (buys planned for the next open). Rows below: **All strategies** (the totals), *Bot · not given to a strategy*,
  **Not the bot's** (click to open or close): your own shares with what they gained since you bought them, USD cash in Webull
  not given to the bot (*Money → Allocate* gives it), and HKD cash (kept apart, not in the USD total). **Webull account**: each
  symbol's shares with ✓ when the bot's books match, the account cash and the total; *books match* means the shares match and
  bot + not the bot's add up to the account total. **Export CSV** keeps it. **Show N strategies with no money** adds the $0 ones.
- **What the money holds**: by market across all strategies (two strategies holding USD both count as semiconductors 2x;
  T-bills, gold, cash and bot unassigned shown separately).
- **Your mix in the backtest**: today's split, each strategy's money growing on its own as in the bot (never rebalanced),
  from each strategy's weekly backtest at the real fee (the expected-returns check). 10 years or all years. Shows a year,
  worst fall, longest under water, worst 12 months and return ÷ fall. Strategies with a much shorter backtest (the metals:
  about 2 years of 4H futures) are left out and named, so they do not cut the whole history short.
- **Try a mix**: change the percentages and the backtest compares your split now (solid) with the new one (dashed).
  **Save as my plan** stores it as the ratio plan. Nothing is bought or sold.
- **Which strategies fall together**: correlations of weekly backtest returns. 1 = they move (and fall) together.
- **Real result so far**: time-weighted since the first money (adding or taking out money is not a gain or loss), with the
  worst fall so far.

A backtest is a history, not a promise.

## Weekly report and trading costs

Every **Saturday from 09:00 Bangkok** (after Friday's US close) LINE gets a weekly report for each mode that is on (Live
and Webull test; Paper only when no real mode is on). LINE alerts → *Weekly report* turns it off.

- **Real vs backtest this week**, per strategy: the real week, time-weighted (money added or taken out is not a gain or
  loss), next to the same strategy's backtest over the same days. A strategy whose money started during the week is
  compared from that day. The **gap** shows whether Live follows the backtest; small gaps are normal (fill prices, cash
  waiting for a signal, the weekly ranking of the baskets).
- **Trading this week** and **since the first Live order**: fees Webull charged and two prices for every fill.
  - **Cost vs our price** (from 3 Dec 2026): the fill against the market price the bot saw when it *first* sent that lot
    (the middle of bid and ask when the quote has both, else the last trade). This is the real cost of trading on top of
    Webull's fee: spread, limit offset and re-pricing a lot that did not fill. The backtests count the fee only, so this is
    what Live pays that the backtest does not. A price older than 30 minutes when the lot was sent is not used (a thin ETF
    with no recent trade). From 13 Dec 2026 a price that is only a last trade (no bid and ask) counts only when the trade was
    under 2 minutes old: on 11 Dec BIB's was 0.7% off the market, which made BIB read 0.92% when the market-wide quote put
    its cost nearer 0.1–0.35% a lot. Earlier fills of thin ETFs may read too high. The costliest fill of the week is named
    when it cost more than 0.30%.
  - **Timing vs the open**: the fill against that day's opening price, where the daily backtests trade. It mostly shows how
    the market moved in the minutes after 09:30 (in November 2026 Live filled 0.5% *better* than the open, because prices
    fell after the open), so it is luck, not a cost of the ETF. The stored opening prices are split-adjusted, so a fill
    made before a split (ROM's 3-for-1 on 19 Nov 2026) is compared with the open before the split; a fill that is neither
    near the open nor at a clean split ratio is left out. For the 4H metals strategies it is a rough guide.
  - Both are shown like any result: **− in red = a cost**, **+ in green = a better price**.
- **Trading cost by ETF** (Portfolio page): cost vs our price and timing for each ETF, with a verdict once an ETF has 20
  fills with our price: **Cheap** under 0.10% a fill, **Watch** 0.10–0.30%, **Costly** over 0.30%. A costly ETF is also
  named in the Saturday LINE report. Thin ETFs (BIB, INDL, URAA, BRZU, AIBU) are the ones to watch; a costly one can trade
  in fewer lots, or be replaced.

The Portfolio page shows the latest report, the earlier weeks, trading cost by ETF, by strategy and the latest fills.
**Make this week's report** shows this week so far without LINE; **Send it to LINE** sends it now.
