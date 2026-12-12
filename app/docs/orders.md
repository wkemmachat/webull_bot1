<!--{"title": "Orders & split execution", "group": "Using the app"}-->
# Orders & split execution

A **plan** moves one strategy from what it holds to its target.

- **Rounds**: N lots, M minutes apart. In each round the sells go first, then the buys, so cash is freed before it is spent.
- **Start time**: *at a set Bangkok time* (default 22:00 for the metals) or *at the market open* (default for the regimes). The
  time means "not before": a signal that arrives later while the market is open starts at once. Lots that would fall outside US
  regular hours move to the next session.
- **Exits** start as soon as the market is open by default (selling is usually more urgent).
- **Sizing**: sells are fixed share counts decided when the plan is made. Buys are sized when each lot is sent, from the
  strategy's free cash and how far each symbol is from target, so the last lot uses what is left.
- **Limit price**: ask + 0.10% for buys, bid − 0.5% for sells (Execution → Price room for sells). Unfilled lots are cancelled after the interval and re-sent at a fresh
  price, up to 3 times; then the lot is marked failed and LINE tells you (critical).
- **Quote blow-outs** (Execution → Wait when the quote gap is above, default 3%, from 12 Dec 2026): a thin ETF's quote can blow
  out for a few seconds (LTL 22.41 / 23.87 at 10:00 on 2 Dec, back to 23.10 / 23.15 three seconds later). A lot that meets a
  bid-ask gap above the setting waits a minute and looks again, up to 5 times, then goes out as usual; the Logs show each
  wait. Normal gaps, even at the bell (0.9–2.1% on LTL, UGE, BIB and MAGX), never trigger it, and busy ETFs never get near it.
  0 = off.
- **Small plans** use fewer lots so each lot is at least $200 (Execution → Smallest lot).
- **Fractional shares** (Execution → Fractional shares, on for Live since 27 Oct 2026): lots buy whole shares and the last lot of
  each ETF adds the leftover fraction; exits sell fractions too. Fractions use 2 decimals (33.62), as Webull reports them.
  An order for **less than one share** is priced at the market (a sell 0.5% under the bid, a buy 0.5% over the ask; it still
  fills at the best price there), because Webull refuses it otherwise ("must be at a marketable price", 20 Nov 2026).
- **Safety**: every order has a unique client order id. If Webull does not answer, the bot looks the order up before it ever sends
  a replacement. It never sells more shares than the account really holds.

## Order history (checking orders against Webull)

**Orders → Order history** lists every order the bot has sent, newest first, in all strategies. Each strategy page shows its own
orders in the same table (the **Orders** card under Next orders). It replaces the old Trades page, which showed only filled lots.

| Column | Meaning |
|---|---|
| Sent (BKK) | When the order went to Webull (Bangkok time) |
| Type | Limit price, `retry n` when the lot was sent again at a better limit, or *Inside → strategy* for a trade settled inside the bot |
| Filled / qty | Shares filled out of the shares ordered |
| Status | filled · part filled · not filled · refused (Webull said no; the reason is in the row) · at Webull (still working) · inside. *→ retried* means the bot sent the rest of that lot again |
| Webull order no. | Webull's own number for the order, the one shown in the Webull app |

Not listed: lots still waiting to be sent (see the plan cards and Next orders) and lots skipped or cancelled before
sending (too small, the target changed, money moved): Webull never saw those.

**Click a row** for every id: the bot's order no., the plan, the client order id the bot gave Webull, Webull's order no., the sent
and last-update times, the lot and the fee. **Check with Webull** asks Webull about that order and compares its status, filled
shares, average price and fee with the bot's books. **Check this page with Webull** does the same for every order on the page, about one a second, read-only (it never changes the
books), and opens any row that differs. It waits while a plan is trading in that account and stops if Webull says "too many
requests", so real orders always come first; press it again later and it goes on from where it stopped. Webull gives fractional
shares to 2 decimals in its order details (a 6.2861-share sell shows as 6.29), so such a fraction counts as a match.

**Export CSV** downloads the orders with the filters you chose, every id included, so you can match them with Webull's statement
months later: bot_order_id, plan_id, sent and last-update times, strategy, symbol, side, lot, retry, limit, qty, filled, average
price, value, fee, status, Webull order no., client order id, the strategy on the other side of an inside trade, the plan's reason
and any note.

How to cross-check: in the Webull app open Orders → History, pick an order, and find the same **Webull order no.** in the bot (or in
the CSV). Shares, average price and fee should be the same.

## Opposite orders between strategies (settled inside the bot)

Several strategies trade the same ETFs in one Webull account: USD (2x Semis regime, USD Trend + IBS-dip), QLD (QLD regime,
QLD + Trend + bear-dip, QLD Trend + IBS-dip), GLD and BIL (idle money). On some days one strategy sells what another buys:
in the 20-year backtests about 2 days a year for USD, 2 for QLD, 5 for GLD and 3 for BIL. Sending both to Webull would pay
the fee and the spread twice (about 0.2% per side) for no change in the account.

So, with Execution → **Opposite orders between strategies** on (the default):

- Once either side's lot is due during US regular hours, the bot moves the shares from the selling strategy to the buying one
  **inside its books**: one price for both (the middle of bid and ask, else the last price), **no fee**, no Webull order.
- How many: the smaller of what the seller still has to sell and what the buyer still needs and can pay for.
- **Only the rest goes to Webull** as usual. The seller's last waiting lots shrink first; the buyer's buys are sized from its
  books, so they shrink by themselves (and close when nothing is left to buy).
- **Tracking:** each side gets a filled lot marked *inside the bot* (the plan's lots, and Orders → Order history, with the other
  strategy's name). Shares and cost move with the shares; the seller's cash goes up and the buyer's goes down by the same
  amount. The account's shares and cash do not change, so the strategies' books still add up to Webull's numbers and the
  Health check and money guard see no difference.
- The next-open preview shows what will be settled inside the bot and the net that goes to Webull.
- Not for Hong Kong symbols (board lots), and nothing happens while trading is paused or the market is closed.
- Turn it off to send both sides to Webull again.

**Orders** shows each plan with a lot grid (dashed = scheduled, green = filled, amber = filled after a retry, red = failed),
**Start now** and **Cancel plan**.

## Regimes and the next open

The research behind QLD regime and 2x Semis filled at the **next open** after the decision (39.7% a year vs 37.4% at the same
close for F, 2016–2026), so the bot decides after the US close and trades from the next market open.

## How fast the bot sees fills (24 Nov 2026)

- **Its own loop.** Orders are handled every 5 seconds while any order is working or a lot is due: fills are booked, unfilled
  lots are cancelled and re-priced, and the next lot goes. Price refreshes and strategy checks run in the slower main loop
  and cannot hold orders up. The routine 30-minute price refresh is skipped from 5 minutes before to 20 minutes after the
  US open; stopped strategies are checked every 10 minutes instead of every loop.
- **Fewer questions to Webull.** One "open orders" call per round; an order still open is only asked about when it is due
  for re-pricing. Status questions are spaced one a second per account. When Webull answers *too many requests* (429), the
  bot waits 3 seconds and continues with the orders it asked about least recently, so no order can be skipped round after
  round. On 24 Nov 2026 (Live) this happened at the open: Webull filled lots within seconds and the bot noticed 7–13 minutes later.
- **An alert when Webull does not answer.** An order Webull has not answered for in 2 minutes gets one Logs entry and one
  LINE message (*No answer from Webull …*); the bot keeps asking.
- **Prices.** This account has no Webull market-data subscription (Webull answers *MARKET_DATA_NOT_SUBSCRIBED*), so lot
  prices come from Yahoo's 1-minute bars, refreshed every 5 seconds for orders (was a 1-minute cache). The bot stops asking
  Webull for quotes for 24 hours after that answer.
- **Price room for sells** (Execution, default 0.5%): sells are priced this far below the market (buys keep *Limit price*,
  0.10%). It is a floor, not the price: Webull fills at the best bid. With a price that can lag the market by up to a
  minute, more room gets exits done when prices fall fast.
- **Re-pricing** of an unfilled lot after 1.5 minutes (was 2) for plans with 1-minute lots.
- The Webull library no longer writes failed requests (with the access token and app key) to the server log.
- **Check it on your account** (read-only, prints no keys): on the server run
  `cd /opt/webull_bot1 && sudo -u thbot .venv/bin/python -m app.webull_check live`. The last line says whether the bot can read
  Webull's open-orders list (*readable · N open now*). If it says *NOT readable* or *NOT understood*, orders still work: the bot
  then asks about each order one by one, as before (slower).
- **Webull's balance is reused for 15 seconds** (Webull Thailand allows 10 balance/position calls per 30 seconds); a fill
  clears it. The money guard adds the buys sent since that read, so it never counts the same buying power twice.

## Webull refuses a buy for buying power (25 Nov 2026)

Webull's *Insufficient Buying Power* (OPENAPI_ORDER_BUYING_POWER_NOT_ENOUGH) is about money, not about fractional shares.
The bot reads the buying power again and sends the lot once more a minute later, sized to fit it (97%, leaving room for the
re-priced limit) — Logs: *Buy resized for Webull buying power*. When not even a small lot fits, the strategy's buys wait for
buying power ([Money](#/docs/money)). Before, the bot took this refusal as "no fractions for this ETF" and switched the ETF
to whole shares for good: Live USD (6 Nov) and QLD (23 Nov). That is undone, and fractions are on again for both.

## Day limit orders (26 Nov 2026)

One strategy, [CWEB · Trend + Hang Seng crash buys](#/docs/strategy-cweb-trend-crash), places a **day limit order** after a small
Hang Seng drop: a buy at a fixed price (1% under CWEB's previous close) for that day only.

- It is **one order, not lots**. It goes out at the US open at that price, whatever the market does.
- It is **not re-priced** after 1.5 minutes like other lots, and **not sent again**. Two minutes before the close it is
  cancelled if it has not filled (Logs: *Day limit not filled*).
- While it rests, the bot makes no market-priced top-up for that strategy.
- The plan's line on the Orders page says "with a day limit at $…".

