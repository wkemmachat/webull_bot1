<!--{"title": "Design decisions", "group": "Help"}-->
# Design decisions (October 2026)

- **Pool: corrected closes and blank prices** (23 Dec 2026, your OK): (1) Yahoo's first closing bar is sometimes corrected
  minutes or hours later (BIB on 21 and 22 Dec: a dip buy planned, then cancelled). When a waiting member's switch or exit is
  gone after the same day's correction, it no longer counts as fresh: its plan is cancelled and its money goes back to the
  pool, so an old hedge is not bought by accident. Shares already bought stay an ordinary trade. (2) A blank newest price
  from Yahoo (NaN) stopped the pool's check for that minute ("Strategy pool step failed", 15 times on 11 and 16 Dec). Quotes
  now use the newest bar that has a price, and the pool counts a holding with no price at its cost.
- **Pool: a switch between hedge and ETF is a fresh buy** (23 Dec 2026, your OK): a member that joined (or changed settings)
  during a trade had to be seen completely out before its next buy was funded. QLD's bear hedge is on whenever no leg holds
  QLD and credit is weak, so since 2 Dec it went QID ⇄ QLD without ever being out, and its buys of 10 and 14 Dec got no
  money. A switch from the hedge or short leg into the ETF, or back, now counts as fresh (it covers ROM and USD · 1S too).
  The hedge or trade it is already in is still not bought; a change of size, a stale check, a switch while paused and the
  first signal after a settings change do not count. Members already trading are unaffected.
- **"Waited for money" alert only for free cash; EET, UGE, LTL evidence** (16 Dec 2026): the Dashboard's attention box still
  said "USD has waited over a day for money … add money, or lower the trade size" for a member stopped by the
  Semiconductors group cap. It now warns only when free cash is really short (as the Health check does); the Waiting lane
  explains a group cap or the inverse limit. EET and UGE joined the Live pool on 15 Dec (your choice, after the "when to
  add" research); their evidence factors are recorded: EET 0.45, UGE 0.58, and LTL 0.67 for when it joins.
- **Dashboard Error 500 when two loads overlap** (15 Dec 2026, from the server log): the strategy cards' timing used one
  shared dict; a Dashboard load that finished cleared it while another load (phone + computer, the page's refresh, or a
  check) was still building cards, giving "'NoneType' object has no attribute 'get'". Each load now has its own (thread-local).
  Display only: trading, orders and books were never affected.
- **Pool: why a signal waits** (15 Dec 2026, your check): Live's USD · 1+ showed "Signal · waits for money" with $13,005
  free; the bot had saved the reason "group cap" (Semiconductors held $12,723 of its $12,764 cap). The status, the
  Dashboard lane (now **Waiting**), its cards, the Money at work line, the Pool page note and the strategy page now say
  which limit stopped the trade (group cap, inverse limit or free cash) with its numbers. Health warns only about free-cash
  waits over a day. Who gets money and when is unchanged.
- **Sold by hand: book it** (12 Dec 2026, your design): when Webull holds fewer shares than the bot's books (a sale made in
  the Webull app, for example while the server was down), Positions shows **Sold outside the bot**. Webull's order history
  for the last 7 days is read (at most once every 2 minutes) for filled sales of that symbol the bot did not send; the price
  and fee come from there, or you type them. The missing shares are split across the strategies that held the symbol in
  proportion to what each held (editable; never more than missing, or than a strategy holds). Booking writes a done plan
  "by hand" with a filled SELL per strategy (Orders history, P&L), moves shares to cash less the fee, cancels each
  strategy's active plan (the next check makes a new one from the corrected books) and can pause a strategy whose signal
  still says hold, so it does not buy the shares back at the next open. Refused while a bot sell of that symbol is working at
  Webull, and for a Webull order already booked. Nothing is sent to Webull. Missed lots after a stop were already handled:
  sent when the bot is back in the session, else at the next open.
- **Add-window badge off when the pool is on** (12 Dec 2026, your choice A): the green number on Dashboard in the menu
  counted every strategy deep below its high (7 on Live, 4 of them not in the pool). With the pool on, extra money goes to
  the pool's free cash and funds the next member trade that starts; it is never put into a trade that is already open, so
  no single strategy is a "place" for it. In a pool mode the badge stays empty and "Good places for extra money now" becomes
  one line pointing to the pool's own "Good time to add" card (the whole pool deep below its high, from 28 Nov). Modes
  without the pool keep the list. Nothing stops a strategy that falls past its backtest's worst fall: LINE warns at 75% and
  100% of it and the pool asks whether to keep the member (a stop was tested on 6 Nov 2026 and rejected).
- **Goal: realistic plan and an "On track?" chart** (12 Dec 2026, your choices): the backtest top-up planned on about 66% a
  year, which the reality check said was too hopeful. Each strategy now carries an evidence factor (expected.json
  "evidence"): its research's walk-forward ÷ the same rules picked with hindsight over the same years (13 of the 18 Live
  members); else the research's own planning figure ÷ its backtest (3); else 0.5 (2). Factors run from ROM 0.84 to UWM 0.10
  and QPUX 0.15; plain average 0.61. The pool uses the lower of the plain average and the average weighted by each member's
  money use in the pool backtest (your choice: the more conservative). Plan = pool backtest × factor, at most 30% a year
  until the pool has a year of Live weekly reports (your choice), lowered further in that year when the strategy check is
  Behind; from then on Live counts by weeks ÷ (weeks + 26). Never above the backtest. Paths are the backtest's weeks
  lowered to the plan's return, so the ups and downs stay real. Realistic is the default; Backtest stays as a choice on the
  card. Changing the lineup works the plan out again (a new member without research evidence gets 0.5); the one-year clock
  belongs to the pool and does not restart. The paths chart became "On track?": the plan's middle path and 8-in-10 range
  to the goal month, what you have each month, no top-ups and the target; "vs plan path" compares today's value (less this
  month's top-ups) with last month's range for now.
- **UGE Half in each and LTL Strategy 2 added** (12 Dec 2026, UGE research rounds 1–3 and LTL rounds 1–4, your request): two new
  types. `staples_half` ([page](#/docs/strategy-uge-half)): half Strategy 1+ (SPY SMA50 > SMA250, XLP 60-day volatility < 20%),
  half Strategy 2+ (SMA50 > SMA200, calm, LQD ÷ IEF credit band ±0.5% around its SMA150), each buying XLP RSI(2) < 15 dips
  below its SMA200 on other days; one UGE position, the halves set back to equal each January. `trend_confirm_calm`
  ([page](#/docs/strategy-ltl-s2)): LTL while XLC is above its SMA200 (3 closes in a row to switch) and calm (20-day
  volatility at or below its 90th percentile of a year); the optional volatility cap left out. Both funds changed index in
  March 2023, so their backtests use 2 × XLP / 2 × XLC before that. Bot backtests match the research within about a point
  (UGE 10 years 15.8% / −27.1%; LTL 5 years 24.7% / −24.1%). New exposure groups: Consumer staples, Communication services.
  Added with no money and not in the pool; LINE follows the Automatic setting (off until in the pool or holding money).
- **Quote blow-out guard; truer trading cost** (12 Dec 2026, your request: "make sure we get a better price both buy and
  sell"): a lot that meets a bid-ask gap above 3% (Execution setting) waits a minute and looks again, up to 5 times. Thin
  ETFs' blow-outs last seconds (LTL 22.41 / 23.87 → 23.10 / 23.15 three seconds later; UGE 21.15 / 22.21 → 21.87 / 21.92 a
  minute later), so both buys and sells avoid paying up to about 3%; normal gaps at the bell (0.9–2.1%) never trigger it.
  Not adopted: a limit inside the gap (¾ of it, then the ask after 3 minutes) at every wide bell quote — on the 8 Live
  thin-fund orders since 1 Dec the price moves during the lots were larger than the difference, so it could not be shown
  better than today's 1-minute lots. Trading cost by ETF now leaves out lots whose price was only a last trade over
  2 minutes old (BIB read 0.92%; against the market-wide quote about 0.1–0.35% a lot).
- **EET Strategy 1 + fast sell added** (12 Dec 2026, EET research rounds 1–4, your request): new type `dollar_credit_calm`
  ([page](#/docs/strategy-eet-s1f)). Holds EET while DXY is below its 200-day average or below its level 126 days ago,
  LQD ÷ IEF is above its 150-day average and EEM's 20-day volatility is at or below its 95th percentile of a year; a failed
  calm check sells at the next open, otherwise 3 closes in a row with a check off. New in the bot: the dollar index (Yahoo
  DX-Y.NYB) and an Emerging markets exposure group. Bot backtest 10 years 18.5% / −28.5%, since May 2004 19.0% / −30.8%
  (EET modelled as 2 × EEM before Jun 2009); planned on the research's 30-year figure 14.6% / −54.7%. Added with no money and
  not in the pool, treated like every other strategy; LINE follows the Automatic setting (off until in the pool or holding
  money).
- **Goal: strategy check and cautious top-up** (9 Dec 2026, your choices): the backtest top-up assumes the strategies keep
  their history. From 13 weeks of weekly reports, live is compared with its own backtest for today's members only (a
  replaced member's shortfall goes with it); only shortfalls count, believed by weeks ÷ (weeks + 26) (half at 6 months:
  the cautious figure only appears once the gap is outside the normal range, which luck rarely does, so it can be trusted
  sooner than a year; capped at 40% a year). Watch shows both numbers and keeps the backtest one; Behind (13 weeks in a
  row outside the range) switches automatically to the cautious number and shows before → after. Live ahead never lowers
  the top-up.
- **Goal card** (9 Dec 2026, your design): you set a target and a month; each month the bot gives the top-up for an 80%
  chance. Paths are a block bootstrap (26-week blocks, 2,000 paths, fixed seed) of the pool backtest of today's members,
  from the first day 80% of them had history (about Nov 2011 for the 18 Live members), because earlier years had too few
  members and the last 10 years alone are the boom the strategies were picked on. The end value is linear in the top-up,
  so each path's needed top-up is exact and the suggestion is the 80th percentile of them (checked against a week-by-week
  walk of every path). The number is fixed for the month and worked out again on a lineup or goal change (logged); a bad
  month is spread over the months left (no lump, no withdrawals). Tracking reads the money you give the bot (to_bot less
  to_webull). Research basis: Monte Carlo probability of success (with how close the paths get), fan charts with frequency
  wording, block bootstrap to keep bad stretches whole, and value averaging with its cash problem softened by spreading.
- **Expected vs real: from the backtest only** (9 Dec 2026, your choice): the hand-set plan (+15% to +30% a year, from
  the Reality check's research on live results) and the "fall of up to 50%" line are gone from the card, because no data of
  the bot supports them. Expected is now the pool backtest of today's members: its typical year (middle 12 months since its
  start, about +38%) by default, or its 10-year average (about +89.5%) with the switch. The normal range is the backtest's
  own 10th–90th percentile, unscaled; the fall line shows the backtest's worst fall and its 1-in-10 year. Caveat kept on
  record: the strategies were picked on these same years and several ETFs are modelled before they listed, so both
  yardsticks lean high; Live against its own backtest over the same weeks stays the fair short-term check.
- **Expected vs real, money at work, live vs backtest per member** (8 Dec 2026, your request): three cards. The Dashboard's
  *Expected vs real* shows the plan (+15% to +30% a year) per month and year in % and $, each month's real result against
  it and against a normal range (the pool backtest's 10th–90th percentile ups and downs moved onto the plan's middle,
  since the backtest's own middle, about +38% a year, is no plan), the current year on a chart and what the rest of the
  year needs. *Money at work* ranks today's share in trades among the pool backtest's days (from the first day 80% of
  today's members had history, so years with few members do not look light) and shows the share and members holding in
  named bad and good stretches, in dollars at today's pool; it reads the trend so far, not the future. The Money page's
  *Live vs backtest* separates execution (live against the same weeks' backtest, from the weekly reports, with a normal
  range from the spread of weekly gaps) from edge (each member's last 12 months of backtest against its own history).
  Nothing about trading changed. Research basis: QuantConnect runs an out-of-sample backtest beside every live algorithm
  and compares the two curves; decay trackers fix the normal band before judging; a month of data cannot prove an edge
  is gone (so: too early under 4 weeks, behind only after 3 months).
- **The Webull login's real end date, once a day** (8 Dec 2026): the end date on screen only changed when the bot reconnected
  (a restart): it stayed at 20 Dec after Monday's trades, so without a deploy the 5-day reminder would have come for a
  login that was fine. Now, once a day outside US market hours, the bot asks Webull (read-only Check Token: no new login,
  no SMS) and writes only the new end date into the saved login file, and only when Webull answers NORMAL for the same
  login; a failed check tries again two hours later. A login Webull no longer accepts sends one urgent LINE at once.
- **Webull login does not need renewing every 15 days** (6 Dec 2026): Webull's rule is "invalid after 15 days in a row
  without an API call", and the bot calls daily. Live was last connected by hand on 28 Oct and was still valid on 6 Dec,
  its end date moving forward each day. The reminders stay as they are (they only fire if the calls stop); the wording
  in the Go-live page and the Webull page was corrected.
- **Realistic expectations on the Dashboard** (6 Dec 2026, Reality check): "Is it working as expected?" now shows
  what to plan with, +15% to +30% a year and a fall of up to 50% (in dollars on today's pool), instead of the backtest's
  monthly band; Live against its own backtest from the stored weekly reports (each week weighted by the money in each
  strategy: ahead / following / behind by more than 5 points); and the review date, 7 Jun 2027. Studies of backtested
  strategies going live keep about a quarter to a third of the edge; the numbers are settings (expect_lo, expect_hi,
  expect_fall, expect_review). The weekly report is now marked sent per mode only after it is stored, and a failure
  tries again every 30 minutes (the 23-27 Nov report was lost when the week was marked before the report was built).
- **Gold and silver data on the day the clocks go back** (3 Dec 2026): on 1 Nov 2026 the hourly GC and SI downloads
  failed 5 times ("Cannot infer dst time"). The cause was the bot's own COMEX-hours check, which rounded a New York time
  down to the hour inside the repeated 01:00–02:00 hour; it now rounds in UTC. It happened on a Sunday with COMEX shut, so
  no trade was affected; it would have come back on 7 Nov 2027. The other 36 "no 1h data for GC=F" messages since 23 Oct
  are Yahoo gaps that the retries fill: none of the 11 gold and silver signals since 28 Oct came late (all within the
  usual 11–26 minutes after their 4-hour bar).
- **Trading cost by ETF: against our price, not the open** (3 Dec 2026, your request): the bot now saves the price it saw
  when it sends each lot, and the Portfolio page and the Saturday LINE report measure each fill against it (*cost vs our
  price*), with a verdict per ETF after 20 fills (Cheap < 0.10%, Watch, Costly > 0.30%). The old "vs the open" figure
  stays as *timing vs the open*: since 3 Nov Live filled 0.5% better than the open, mostly because November fell after
  the open, so it said little about what trading costs. Past fills have no saved price; the new figure fills from the
  next trades.
- **UWM A3 + R3 → R4** (3 Dec 2026, your request): dips also while VIX ÷ VIX3M < 0.90, and rule R3 also holds while
  IWM ÷ SPY is above its SMA100 ([page](#/docs/strategy-uwm-a3-r3)). The research's VIX ≥ 50 panic cap was left out: in the
  bot's backtest the 2008 result flipped between a cap of 50 and 40. Bot backtest 10 years 27.1% / −32.6% (before 25.1% /
  −33.3%). Same id: keeps its pool place; its next buy waits for a fresh signal. **Also:** in Live, a pool member now needs a
  passed test trade of every ETF it can buy (short legs, a traded hedge), not only its main one.
- **QLD Split 2C + bear hedge, a 15% inverse limit, fresh signals after a settings change** (2 Dec 2026, your request): QLD Split 2C
  holds 33% QID after a close where no leg holds QLD and credit is weak ([page](#/docs/strategy-qld-split-2c); bot backtest
  10 years 54.3% / −24.4% vs 49.4% / −24.2% without). The pool now limits all inverse ETFs together (bear hedges, short legs)
  to 15% of the pool, checked when a trade starts (Money → pool settings). And when a strategy's settings change, its
  current signal no longer counts as fresh in the pool: it waits until it is out once, like a new member.
- **ROM hedge: QID instead of TECS** (1 Dec 2026): Webull Thailand refused the TECS test trade (OPENAPI_LEVER_REVERSE_ETF_LIMIT:
  this account may trade only −2x, −1x and 2x leveraged and inverse ETFs). The hedge now holds QID (−2x Nasdaq-100, about
  $490M a day) at 50% of the money, the same −1x exposure as TECS at a third; still switched off until a QID test trade.
  Bot backtest 10 years 63.8% / −30.9% (TECS 64.9%, REW −2x tech 65.5% but only about $0.6M a day; hedge off 57.8%).
- **ROM · Split 2C upgraded to Strategy 3** (1 Dec 2026, ROM research round 5, your request: replace in place, hedge off until a
  TECS test trade): legs A (EMA150 + calm), B (ROC252 + credit) and C (new: IYW Supertrend 30×5 + calm) in thirds, reset each
  January, and a bear hedge: 33% TECS after a close where no leg holds ROM and LQD ÷ IEF is below its SMA100
  ([page](#/docs/strategy-rom-split-2c)). New: the *Trend + calm gate* type has a Supertrend trend (ST); the split type has the
  hedge settings (*Bear hedge: trade it* starts off). Bot backtest 10 years: hedge on 64.9% / −30.0%, hedge off 57.8% / −29.0%
  (old Split 2C 59.4% / −31.2%). Same id, so its money, pool place and history stay.
- **USD Strategy 1S and Strategy 1+ added** (1 Dec 2026, USD research round 2, your request: both, beside the USD strategies
  already there, no money): the `trend_credit_dip` type (TSXU 2+) gained an SMA option, dips split by trend (SMH IBS < 0.30
  below the trend, USD IBS < 0.15 when the trend is up but jumpy), a half hold when only credit is weak, and an optional short
  leg (a second, inverse ETF). 1S ([page](#/docs/strategy-usd-s1s)) holds 50% SSG (−2x semis) when nothing else is held, SMH
  is below its SMA200 and credit is weak; 1+ ([page](#/docs/strategy-usd-s1p)) holds 50% USD when the trend is up and calm but
  credit is weak. Bot backtest, 10 years / since Dec 2002: 1S 114.3% / −35.4% and 55.7% / −64.4%; 1+ 94.9% / −39.8% and
  47.3% / −58.0%. TSXU 2+ keeps its settings and results. SSG is thin and not yet checked on Webull Thailand.
- **LINE: grouped to stay under 300 a month** (1 Dec 2026, your request): routine instant alerts wait up to 15 minutes and go
  out together (critical ones at once, taking the waiting ones along); alerts held in quiet hours go into the 08:00 digest;
  per-strategy digests are one message with sections; long messages are up to 5 bubbles of one push. LINE counts a push as one
  message per recipient whatever the number of bubbles (LINE Developers, "How message counts are calculated", 28 May 2026).
  The monthly budget (300, 30 kept for critical alerts) stays as the safety net ([LINE alerts](#/docs/line)).
- **BRZU S1+ added** (1 Dec 2026, BRZU research round 2, kept after round 3, your request): new type `rs_dip`
  ([page](#/docs/strategy-brzu-s1p)). Holds up to 75% BRZU (60% ÷ volatility, 25% steps) while EWZ/SPY is above its 50-day
  average but less than 14% above it and EWZ's MACD is up; 75% on EWZ RSI2 < 10 dips after a 5% 3-day fall with SPY above its
  200-day average, until RSI2 > 70 (10 days at most); flat over Brazil's election weekends. Bot backtest: 10 years 19.1% /
  −34.6%, 2002–16 31.6% / −44.8%. The research's warning: on 23 other countries the same rules made a median 2.4% a year.
  Added with no money; T-bill parking left out (cash, as everywhere in the bot).
- **INDL S1++ added** (1 Dec 2026, INDL research round 3, your request: the most profitable rule): new type `india_gate`
  ([page](#/docs/strategy-indl-s1pp)). Holds INDL while INDA/EEM is above its 100-day average and up over the month (2 of
  15/21/30 days) and the Nifty 50 in dollars is in a Supertrend (20, 2) uptrend at India's close, or for one day after SPY
  −1.5%; size at most 55% ÷ INDL's volatility. New in the bot: the Nifty 50 refreshed after India's close (17:20 Bangkok),
  USD/INR, an India exposure group, INDL's 3x years converted to 2x in the backtest. Bot backtest: 10 years +479.9% / −15.5%,
  since 2008 11.5% a year / −44.0%. The research advised half size (S2++) or S1++ at reduced size. Added with no money.
- **RAM A → A2** (1 Dec 2026, RAM research round 3, your request): one change — the one-day dip buys only while MU and SMH
  are up over 126 days. With RAM rebuilt back to 2003 including its Korean stocks, A's dips on down-trend days lost money
  (−7% a year); A2 made 43.5% / −52.8% since 2003 against A's 26.7% / −78.7%. The bot's own backtest models RAM from US stocks
  only and shows less: since 2002 34.2% / −65.9% (was 34.9% / −71.1%), 10 years 65.5% / −55.3% (was 73.8% / −62.5%), smaller
  falls in every period but 2016–24. Same strategy id, so it stays in the pool ([RAM A2](#/docs/strategy-ram-mom-calm)).
- **CHAU S4 → S5** (30 Nov 2026, CHAU research round 5, your request): the same signals; the trend half is now sized by
  CHAU's volatility (50% × 40% ÷ its 20-day volatility, 25–100%, resized on a 10-point move). The bot's backtest over 10 years:
  +323.9% / −19.7% (was +287.7% / −24.4%); more profit in every period (5 years equal) and smaller falls from 3 years up; the
  last year's fall 0.9 points deeper. Same strategy id, so it stays in the pool ([CHAU S5](#/docs/strategy-chau-s4)).
- **CWEB Pick 4+ → Pick 5** (30 Nov 2026, CWEB research round 5, your request): no big-crash buy in a calm market (Hang Seng
  above its 200-day average and VIX's previous close 20 or below); small-crash buys only after a weak week (Hang Seng −2% over
  the 5 sessions before), at 60% instead of 40%; take-profit 3% instead of 4%. The trend part is the same. The bot's backtest:
  10 years 45.5% / −19.7% (was 40.5% / −24.7%), 3 years 31.4% / −12.7% (was 24.0% / −15.1%), the last year the same with a
  smaller fall; about half the trades. Same strategy id, so it stays in the pool ([CWEB Pick 5](#/docs/strategy-cweb-trend-crash)).
- **AIBU S2++ → S2+++** (30 Nov 2026, AIBU research round 5, your request): only the dip buys changed. A dip now also buys
  QQQ closes near the day's low (IBS < 0.10 with RSI2 < 10), and every dip waits for AIBU's own RSI2 < 20, which skips
  waterfall days (Sep 2001). The bot's backtest: 10 years 51.3% / −25.3% (was 51.1% / −25.3%), since Dec 2002 33.7% / −32.8%
  (was 31.0% / −34.1%), the last year +82.6% (was +69.7%); 2 and 3 years about 2 points lower. The research's 2000–02 rebuild:
  worst fall −36.6% instead of −51.5% (bot model). Same strategy id, so it stays in the pool; the settings moved once
  ([AIBU S2+++](#/docs/strategy-aibu-s2pp)).
- **Pool alerts and the LINE budget** (28 Nov 2026, your request): (1) *Good time to add extra money* when the pool backtest
  of today's members passes its 80th percentile fall (ranked against past days only), once per fall, again after the 70th;
  from the first day of such falls since 2005 the pool was higher a year later almost every time. (2) A *monthly add
  reminder* on your day: waiting for the zone with regular savings lost in 84% of 5-year periods and choosing a day in the
  month gained nothing (+0.3% since 2005, −1.5% over 10 years), so regular money goes in on the day and the zone is for money
  kept aside. (3) *Real vs backtest*: warn past 5 points behind. (4) A member past its backtest's worst fall: Dashboard card
  with a way to take it out. Per-strategy add alerts are off for members while the pool is on. Parking the free cash in gold
  (+81% vs +77% a year over 10 years, worst fall −28% vs −19%) was rejected: cash stays. (5) LINE reached its 300-message
  limit on 27 Nov and refused the rest of the month: the bot now keeps a **monthly budget** (300), spread over the days,
  with 30 kept for critical alerts ([LINE alerts](#/docs/line)).
- **Dashboard v2 and the 2x ETF watch** (28 Nov 2026, your request after the Live pool went on): the Dashboard counted only
  the money inside strategies, so with the pool holding the cash it showed $0.05 and −100%. Now the bot's value includes the
  pool's free cash while the pool is on (records since the pool started were repaired once). With the pool on, the Dashboard
  answers four questions at the top (does anything need me · how much and how is it doing · is it working as expected · what
  happens next), following dashboard research: problems shown by exception, the time-weighted return first (as Wealthfront and
  Betterment do), and real results compared with the backtest's normal range (as QuantConnect's live vs out-of-sample curve).
  "Is it working" waits 20 trading days of the pool's own record before judging. The weekly 2x ETF top 50 moved from a
  Claude scheduled task (stopped) into the bot: Saturday 09:40 Bangkok, Yahoo data, reports only
  ([2x ETF watch](#/docs/etf-watch)).
- **Pool go-live fixes** (27 Nov 2026, Live pool turned on): (1) Automatic LINE kept pool members off once their money went
  back to the pool, so a buy signal at the close (before the pool funds the trade) would not have been sent; members now
  count as holding money. (2) Webull failed the sale of 1.278945 / 0.957786 / 0.433269 GLD parking (6 decimals: the books
  split by strategy); sells now use 4 decimals at most (1.6581 QLD filled in October). (3) The pool plans the sale of any
  leftover gold / T-bill parking again (at most every 10 minutes), and less than 0.01 share no longer keeps a strategy's
  money out of the pool or a member from its next trade.
- **Old quotes on thin ETFs** (27 Nov 2026): in the Live AIBU test trade the quote (Yahoo's last 1-minute bar, as this
  account has no Webull market data) said $46.69 a minute after the bot bought at $45.30, so every sell limit sat above
  the market. Now an order's limit comes from the bot's own fill of that ETF in the same mode in the last 30 minutes
  whenever that fill is newer than the quote, and when the quote's last trade is over 5 minutes old during the session
  a lot's retries may move up to 5% from its first limit (2% otherwise). Go-live test trades use the same rule.
- **Strategy pool** (27 Nov 2026): with 20+ strategies, about 13 are in a trade on an average day, so fixed money per
  strategy leaves cash idle. Options studied: fixed sleeves that compound (money piles up in the winners), equal re-splits,
  volatility sizing, and a shared pool with a trade size and a cap per market group. The pool won on return for its risk;
  T-bills on idle cash lost money after fees. Rules: trade size 150% ÷ members (10–25%), group cap 25% (25/30/35% tested:
  25% best for its risk), smallest trade 2%, first come first served, open trades never cut, no gold parking for members,
  non-members signals only, a separate pool per mode, Live members need a passed Webull test trade. The bot's own backtest
  of the suggested 10 members: 57.3% a year / −20.0% over 10 years vs 60.1% / −29.2% with fixed money. Off by default;
  Paper first ([the strategy pool](#/docs/pool)).
- **DDM, SSO and RXL: Calm guard + dips** (10 Nov 2026): the screen for 2x ETFs that do not move with US tech pointed at
  the Dow (DDM), health care (RXL) and the S&P 500 (SSO). Signals are read from the 1x ETF (DIA, SPY, XLV): a 2x ETF's
  price drifts down in choppy markets, so averages and volatility on it mislead more often, and the 1x has a longer
  history. One rule for all three: hold the 2x ETF while the 1x is calm (20-day volatility at or below its 80th percentile
  of a year) — DDM and SSO also while DIA / SPY is above SMA100 — and its volatility is under a fixed 25% a year (the cap
  fixes 2008, when the percentile alone called a long bear market calm); otherwise buy IBS < 0.15 dips while the volatility
  is under 40%. Over Oct 2016 – Oct 2026: DDM 25.8% a year / −32.8% (DDM held 18.4% / −63.1%), SSO 28.8% / −37.1% (23.1% /
  −59.3%), RXL 20.1% / −35.1% (17.4% / −51.0%). For DDM it replaced the first pick, a gated IBS dip (IBS dips only while
  the IBD distribution-day rule on DIA is in or DDM is above SMA200: 15.2% / −27.7%), which lost half its return with fills
  a day late; your choice, 10 Nov. RXL is sensitive to late fills (a day late: 14.4%). Added with no money
  ([DDM](#/docs/strategy-ddm-calm-guard), [SSO](#/docs/strategy-sso-calm-guard), [RXL](#/docs/strategy-rxl-calm-guard));
  DIA / DDM count as *Dow Jones* and XLV / RXL as *Health care* on the Money page. New installs: the paper account is now
  $250,000 (21 strategies); existing paper accounts keep their balance.
- **Real result, same-bet check, gold and silver history** (7 Nov 2026):
  - Cards show a time-weighted *real* result next to the simple *% on money put in* when the two differ by half a point or
    more (money moved after a gain or loss changes the simple one).
  - Add money and Move show **US tech before → after** (share of the strategies' money, and *acts like* with 2x counted
    twice) and a 10% US-tech-fall figure. Amber when it ends above 100%; it never blocks.
  - Gold and silver backtests read OANDA hourly spot (2006–) before Yahoo's ~2 years of futures, scaled at the join, for
    backtests only. Over the overlap spot made more than futures, so the long years are for falls, not returns
    ([Backtest](#/docs/backtest)).
- **No crash brake** (6 Nov 2026, after ROM's fall): every strategy was tested with an extra "sell to cash" rule on top of its
  own rules, 2006/2008 to 5 Nov 2026, with the bot's own backtest code, Webull's fee and real timing (decide after the
  close, sell at the next open). 112 settings in four families: a trailing stop on the strategy's own value (10–35% below
  its high, back in above its 5/10/20-day average), a fast-fall stop (8–20% in 3/5/10 days, out for 5/10/20 days), an
  equity-curve filter (hold only above its 20–200-day average) and a market stop (QQQ, IYW, SMH, GLD or SLV 8–15% below its
  20-day high). Gold and silver were run on OANDA hourly spot 2006–2026, so they had 18 years too. Over all 18 strategies
  the middle setting of every family cut the return (trailing stop −2.3 points a year over 10 years, fast-fall −1.6, market
  −4.6, equity-curve −14.5) and did not make the worst fall smaller (since 2006: −1.1, −0.2, −2.2, −2.4 points deeper).
  No family improved return-per-fall in both periods for even 5% of its settings. Out of sample, the brake that looked best
  on 2006–2016 cost a median 4 points a year in 2016–2026 with the same worst fall. Why: the strategies already step aside
  on their own (trend, volatility and dip-exit rules), and a brake sells after the big drop, then misses the sharp rebounds
  the RSI(2) and IBS dip trades live on; in 2008 the stops sold, bought back on bounces and sold again (ROM Trend + RSI(2)
  with a 20% stop: worst fall −81% instead of −66%). What the bot does instead: the *Deep fall* warning and *What your money
  is in* (6 Nov), so the size of the bet is your decision, not an automatic sale.
- **Backtest page and richer Backtest tab** (5 Nov 2026, modelled on the TFEX bot's Backtest tab): the page reads the
  expected-returns check's weekly 10-year curves instead of running backtests, so it opens at once and matches the
  Expected-returns ranking. Gold and silver on default settings use the research's OANDA 10-year curves (Yahoo keeps ~2 years
  of hourly metals); changed settings fall back to the bot's own shorter backtest. "1 contract" became *Fixed $10,000*
  (profit taken out) and "auto contracts" *Compounding*. The bootstrap uses 13-week blocks (keeps a quarter's streaks) and a
  fixed seed per strategy so the numbers do not jump on refresh. The late-order test is daily strategies only: the 4-hour
  metals already trade on the bot's real start time. Since 5 Nov (later the same day): gold and silver get a *one 4H bar
  late* test as well, C2-7's late test now really delays its orders (it was ignored before), and a late rebalance keeps
  its day instead of being pushed back each day the drift lasts (normal backtests unchanged: checked on all 18). The range
  of outcomes and stress test are saved once a day after the close (state `btx:<id>`) instead of kept in memory for an
  hour, so the tab opens at once.
- **Three money layers**: Webull account → allocated to the bot (strategies + bot unassigned) → strategies. Cash you do not
  allocate is never used. Withdrawals go back to bot unassigned; *Return to Webull* hands money back.
- **Money per strategy**: each strategy has its own dollar capital you add or withdraw (as in the AI x Alpaca bot), not a
  percentage of one pot. Paper starts every strategy with $10,000; a new install's paper account is $150,000 (twelve strategies).
- **New money**: invest at today's signal by default; switch to *wait for the next buy signal* in Execution → When new money arrives
  (or per deposit). Waiting money stays as plain cash in the strategy, outside its plans.
- **QLD + Trend + bear-dip** (added 23 Oct 2026 from the ETF Strategy Lab): same timing as the regimes (decide after the close,
  trade from the next open), T-bills via BIL when out, $10,000 paper money like the others.
- **Cash instead of BIL** (31 Oct 2026): QLD regime, 2x Semis regime, QLD + Trend + bear-dip and QLD Trend + bear-dip + Vol
  park in plain cash, not BIL. Each BIL round trip costs 0.22% in fees, and BIL needs about three weeks out to earn that
  back at 4% a year; plain cash (counted at 0%) did better in every period of the bot's backtest: +0.3 to +1 point a year
  over the last 1–3 years, +0.4 to +1.7 over 10 years and since 2007, worst falls unchanged. This reverses the 26 Oct
  choice to keep BIL for these four. Strategies still on the old default moved once at the restart (Logs: *settings updated
  to the new default*); ones you changed were left alone. C2-7 keeps SGOV (not tested).
- **Gold share when out** (31 Oct 2026): Trend + bear-dip strategies can hold part of their parked money in GLD
  (*Gold share when out (%)*; 0 = none). QLD Trend + bear-dip + Vol uses 50 by default (half GLD, half cash). Tested over 120 neighbouring settings: half GLD / half BIL beat all
  BIL on Sharpe in all of them for QLD and ROM; the gold-trend filter (gold only while GLD > SMA200) was worse and was
  not added. Used on QLD Trend + bear-dip + Vol only. The other strategy types already park in gold:
  regimes in GLD when off, IBS-dip in GLD + T-bills, C2-7 in GLD + SGOV.
- **QLD Trend + bear-dip + Vol** (added 30 Oct 2026 from *Research on ETF*, ETF Strategy Lab v3): not a new type, but an option
  on Trend + bear-dip (*Volatility filter: percentile*, 0 = off), so the existing strategy is unchanged. The filter compares
  QQQ's 20-day standard deviation of daily changes with its own 80th percentile over the last 252 days, today included (the
  research's definition, checked day by day against my independent version: same position on all 5,793 days). The expected
  return uses the bot's backtest (34.9%), not the research's 38.4%, because the settings were the best of about 60
  neighbours (median about 32%).
- **QLD Trend + IBS-dip** (added 25 Oct 2026 from *Research on single Stock Nasdaq*, strategy 2): the signal comes from QLD's own
  daily bar, the size from QQQ's 60-day volatility (resized only on a 20-point move), parking 50% GLD + 50% BIL (BIL rather than
  SGOV so the backtest reaches back to 2007, like the other QLD strategies). Dip days are one-day trades; resizes are sent to
  LINE as RESIZE messages.
- **USD Trend + IBS-dip** (added 25 Oct 2026, research *USD own-price candidate C, aggressive*): the same strategy type on USD with
  its own volatility (leverage 1, 40% cap, 20 days), Supertrend 20 × 4.5, dips on IBS < 0.15 without an ADX filter held at **100%**
  (option *Dip days at full size*). The research resized every day (~134 trades a year); the bot uses the 20-point resize rule
  (~62 a year, same 10-year result). Backtest compares with SMH (option *Compare with*).
- **Expected returns** (added 25 Oct 2026): the plan per strategy is the research yearly return minus a 30% planning haircut
  (0/15/30/50% selectable). The weak / good cases are the 10th / 90th percentiles from the strategy's volatility in the bot's
  10-year backtest. The total is each strategy's own money compounding at its own plan (sub-accounts are never rebalanced);
  the total's range uses the correlations of weekly backtest returns. The research numbers live in one file,
  `app/research/expected.json`, read by the Backtest tab, the strategy pages and the Dashboard. The bot re-runs the backtests
  once a year (LINE). The research review is done with Claude, prompted by a monthly LINE reminder while it is due.
- **Ratio planner** (25 Oct 2026): set a % per strategy, see 1/2/3 years live, save the ratio on the server (`expected_plan`),
  and give bot-unassigned money by it through the usual Give-to-strategies dialog, prefilled. The target is (money in strategies +
  unassigned) × ratio. Only gaps are filled (scaled down when unassigned is short); nothing is sold automatically.
- **IBS rounded to 4 decimals** (25 Oct 2026): a true tie (QLD 10 Feb 2022, IBS exactly 0.20) came out as 0.19999… from
  Yahoo and triggered a dip trade the research does not take. Rounding makes the decision independent of the feed's float noise.
- **Costs in the backtest** are charged on every ETF traded (the parking legs too), not once per switch as in the research.
- **Webull's real fee** (26 Oct 2026): Webull Thailand charges 0.10% + 7% VAT = 0.107% of every buy and every sell, with no
  minimum (checked on the live test trades: GLD round trip $0.40 + $0.41). Every backtest now charges **0.11%** per side
  (Settings → Fees; single-stock 2x ETFs 0.16%), paper trading charges 0.107%, and the expected returns are the research's
  numbers lowered by what the fee costs in the bot's backtest. The busy strategies lose most: USD IBS −4, metals −5 to −7,
  C2-7 −3, the regimes about −1 point a year at the old settings.
- **Lower-cost settings** (26 Oct 2026), chosen from about 1,100 bot-engine backtests at the real fee:
  - QLD and USD Trend + IBS-dip keep the T-bill half of the parking as **cash** (*Keep the T-bill part as cash*): every switch
    trades about half as much. It won in 44–50 of 50 rule combinations; the numbers count the lost T-bill interest.
  - QLD Trend + IBS-dip: a dip day needs **IBS < 0.15** (was 0.20): fewer, stronger dips; 0.10–0.15 beat 0.20 for every ADX.
  - The four metals strategies stay in **cash** while flat instead of SGOV (+2 to +4 points a year in the 2-year backtest).
  - Kept as the research chose: Supertrend, SMA, ADX, the 20-point resize rule and dip size (changes there helped some years
    and hurt others). Regimes, QLD + Trend + bear-dip and C2-7 keep BIL / SGOV: they switch 4–9 times a year, so the saving
    is about what the T-bill interest earns.
  - Strategies still on the old defaults were moved once at the restart (Logs: *settings updated to the new default*);
    settings you changed yourself were left alone.
- **Single-stock 2x ETFs refused** (26 Oct 2026, live Test trade of AAPU and AMUU): Webull Thailand's code
  *OPENAPI_ONLY_UHNWE_SINGLE_STOCK_REVERSE_ETF_LIMIT* (below 50M THB). It is treated as a permanent account rule: one refusal
  blocks every single-stock 2x ETF in that mode, C2-7 Momentum 2x holds the stocks (works like 1x) with a warning on the
  strategy, and the weekly 2x search stops sending suggestions. Real money belongs in C2-7 Momentum 1x.
- **Expected-return check follows the settings** (26 Oct 2026): the stored backtest check is re-run (no LINE) within
  10 minutes when the fee or a strategy's settings change, so *Bot backtest now* never shows numbers from other settings.
  The Expected return table sorts by any column; most profitable first by default.
- **Weekly 2x ETF search** (25 Oct 2026, C2-7 Momentum 2x): after the weekend ranking, Yahoo is searched for a 2x ETF for
  each of the 15 largest stocks held as shares. It must pass these checks: beta 1.7–2.3 and correlation ≥ 0.90 over 60 days,
  63+ trading days, $2M+ a day, spread < 0.5% when known. It is only suggested (LINE + Add/Dismiss on the strategy page), never
  added automatically, and Add is followed by a Test trade.
- **Daily P&L and falls** (25 Oct 2026):
  - Daily P&L comes from the equity record, which is taken every 30 minutes. The last record of each US trading day is that
    day's close. P&L = value change minus net money moved that day.
  - Falls (drawdowns) come from the backtest series and from a time-weighted index of the real values: worst fall, longest
    underwater, the share of days below a high and the 5 worst falls.
  - The strategy cards read a saved summary that the yearly backtest check and the strategy page update.
- **Centered layout**: a page column with a maximum width (--page-max 1,480 px) on wide screens; the top bar is aligned to it.
- **Next-open orders** (25 Oct 2026):
  - The Dashboard and each strategy page list the active plans: sells exact, buys estimated as target × the strategy's money
    − what it holds, at the last price (the same sum the plan uses when it sends each lot).
  - LINE event *Orders for the next US open* at 17:30 New York on each trading day; quiet hours hold it until 07:00 Bangkok.
- **One replacement per lot** (25 Oct 2026): found on the Webull test account. The one-time re-check of 24 Oct read old
  orders as expired after the session and gave some lots 2–3 replacement orders waiting for Monday's open. A retry is now
  only created when the lot has no newer attempt and no open order. Each tick also keeps just the newest waiting order per lot
  and marks the extra copies skipped (with a Logs entry).
- **Name and look** (26 Oct 2026): the bot is now called **Webull Strategy Bot**.
  - Light green is the default theme: a mint-tinted page, white cards and a deep green accent (#15803D). The accent has 5.0:1
    contrast with white text and 4.7:1 on the page, both WCAG AA. Dark mode uses #4ADE80.
  - Amber still means a warning and red a loss or an error. Gains and losses also carry + / − signs, so the green accent never
    has to carry meaning on its own.
  - When Live is chosen, the mode switch shows it in green. Settings → Theme can still switch to dark or follow the device.
- **Regime timing**: decided after the US close, traded from the next market open with split lots (the research filled at the next
  open, which tested better than the same close).
- **UGL in Gold #1 and Gold #2**: each strategy keeps its own orders and books; orders are not merged (simpler and easier to audit).
- **Metals entries** start not before 22:00 Bangkok (after the US open has settled); exits start as soon as the market is open.
- **Login**: one login only (yours): username or email + password. No sign-up page for anyone else; the first login can only
  be created on the bot's own computer (or from `.env` on the server). 5 wrong tries → 15-minute lock and a LINE alert.
- **Charts**: TradingView Lightweight Charts drawing the bot's own indicator values, so the chart always matches what was traded.
- **Language**: English, with Thai terms in the glossary.
- **First Live allocation review (27 Oct 2026)**:
  - *Invest now* on a strategy with cash waiting for its next buy signal ends the wait; the bot buys toward today's target from
    the next check (the next market open if it is closed).
  - Stopped and stopping strategies are left out of *Give to strategies* and *Move* targets; + Add to one warns (screen + LINE).
  - *Stop & sell* finishes by itself when no mode holds the strategy's shares or runs a plan for it (before, a strategy with
    nothing to sell stayed "stopping" for good).
  - Health's independent recompute now covers the C2-7 baskets (SMA, RSI, Supertrend and the state rule); it reported a false
    error for both before.
  - Go-live → Test trade lists only the ETFs of strategies that are not stopped, and leaves out single-stock 2x ETFs once Webull's
    50M THB rule applies to the account.
  - Money movements → How shows the note and how the money invests (e.g. "split · waits in cash for the next buy signal").
- **Timeframe check (27 Oct 2026)**: the six daily 2x ETF strategies stay on daily bars. On 4h and 2h bars (TradingView, the bot's
  own code, next-bar-open fills, 0.11% fee) none was clearly better: "same numbers" lost 7–52 points a year over 10 years, "same
  time span" tied (QLD regime) or lost (Semis, ROM, both IBS-dip), except QLD + Trend + bear-dip on 4h (+4–5 points, deeper
  fall, behind in the last 2 years), kept as a research note. Details: Docs → Daily vs 4h vs 2h bars.
- **Fractional shares (27 Oct 2026)**: Go-live → Test trade has a fractional test (0.5 share by limit or market order, sold
  back). The result per mode and order type decides whether a "fractional shares" option is added; until then the bot buys whole
  shares. Orders send Webull a decimal quantity ("0.5") only for these tests.
- **Dip zones (27 Oct 2026)**: each strategy's depth below its own backtest high, as a percentile of its last-10-year days,
  refreshed after every US close. Green "Buy zone" = 70–80th percentile, solid dark green "Strong buy zone" = 80th or deeper (Home
  banner + one LINE message per dip, re-armed above the 70th; colours as analyst ratings: Buy green, Strong buy dark green). Shown on Home cards, the Strategies list and the Expected return table. Docs → Buy zones.
- **Webull login reminders (27 Oct 2026)**: tokens last 15 days (Webull docs). LINE at 5, 3 and 1 day(s) left and when ended
  (only the nearest step if the bot was off; a renewed token starts again), plus a Home banner from 5 days before the end.
- **Limits for thin ETFs (27 Oct 2026)**: ROM's first Live lot was priced from yesterday's close (no ROM trade yet at the open,
  no bid/ask from Webull) and the ETF opened 1% higher; the retry used the same stale price. Now a quote with no trade yet in
  today's session gets 0.5% more room, and each retry moves the limit at least 0.5% beyond the lot's first limit (cap 2%).
- **Fractional shares in plans** (27 Oct 2026, after the Live fractional limit test passed): whole shares in every lot and the
  leftover fraction (2 decimals) on the last lot of each ETF, so a small strategy no longer keeps up to one share of cash idle.
  Exits sell the exact holding. Minimum fractional buy $5. Setting per mode (Auto = follows that mode's Go-live limit test;
  Paper follows Live). A refused fractional order re-sends the lot as whole shares, switches that ETF (per account) back to
  whole shares and sends one LINE message; it does not block the ETF or cancel the plan.
- **Go-live list after the first Live days** (27 Oct 2026): the ETF test item counts only strategies that have money in that
  mode (all active ones while none has); errors that already have their answer no longer block "No errors" (Webull's 50M THB
  single-stock rule, a failed Test trade of an ETF that passed later); Health no longer marks the handled 50M THB rule as an
  error every day; Test trades widen and chase their limit like lots (thin ETFs such as ROM).
- **Money → Everything** (27 Oct 2026): the button now sends "all" and the server takes the whole strategy at today's prices
  (sells every holding, fractions included, and moves what the sale brings in). Before, the dialog's value was a few seconds
  old, so a small price move made the server refuse it ("worth $150.52; you asked for $150.63").
- **Fractions: 2 decimals and exact fills** (27 Oct 2026, first Live fractional orders): Webull executes the exact fractional
  quantity (1.6581 QLD, 1.3439 USD) but its order status reports it rounded to 2 decimals (1.66, 1.34). The bot booked the
  rounded number, so the Stop & sell of QLD regime sold 1.66 and took 0.0019 QLD (≈ $0.17) of your own QLD, and 2x Semis
  showed 29.66 USD instead of 29.6561. Now buys use 2 decimals, a FILLED fractional order is booked at its exact quantity, and a
  one-time repair corrected the USD books (the QLD difference was already settled by the sale).
- **Idle cash box and Portfolio page** (27 Oct 2026): strategy pages show cash that waits for a buy signal or sits inside
  the rebalance band, with the next buy signal in plain words, the Buy zone pill, and Invest now / Top up now (top-up buys
  only, never sells; small top-ups allowed down to $5 as your explicit choice). The Portfolio page puts the mix vs the
  saved ratio plan (with suggested Moves that open the Money dialog), exposure by market, the mix's combined backtest
  (sub-accounts never rebalanced, computed in the browser from the expected-returns check's weekly series; short metals
  histories left out and named), try-a-mix, correlations and the real time-weighted result on one page. The expected check
  (version 3) now also stores each strategy's full-history weekly values for "All years".
- **Weekly report on LINE** (28 Oct 2026): Saturday 09:00 Bangkok, per mode that is on. Real week (time-weighted) vs the
  strategy's backtest over the same days, fees, and fills vs the day's open (the daily backtests' fill price) as the real
  cost of trading, this week and since the first Live order. Reports kept 26 weeks; shown on the Portfolio page.
- **LINE tidy-up** (28 Oct 2026): daily reports show fractional shares (29.6561 USD, not "30"); a digest lists a repeated
  message once with a count ("Bot started. (×9)"); Webull test's refused leveraged ETFs (the shared test accounts refuse
  them for everyone) are a Health warning, no longer a daily "problem" alert.
- **20-year backtests** (28 Oct 2026): before QLD (Jun 2006), USD/ROM (early 2007) and BIL (May 2007) existed, their daily
  prices are built from the index (2 × QQQ / SMH / IYW minus 0.95% fee and the T-bill cost of the extra 1×; BIL = T-bill
  rate), from Jan 2006, chained back from the first real close. Every daily strategy now starts in 2006; the Falls card
  marks the built part. Signals that read the 2x ETF's own bars (Trend + IBS-dip) see the built bars only inside the
  backtest (per thread), never in live trading. Checked: the fill does not change any later signal (USD Trend + IBS-dip
  has the same falls with and without it).
- **Buy zones over 20 years** (28 Oct 2026, your choice): the percentile now compares today's depth with the last 20 years
  of the strategy's backtest (was 10), so 2008 and 2011–2016 count. Stricter: e.g. ROM 90th → 76th, 2x Semis 78th → 64th,
  QLD regime 70th → 57th (23 Oct). Stored zones are recomputed on the first start with the new window.
- **Hong Kong and HKD** (added 28 Oct 2026, from the research *HK 2x ETFs vs QQQ*): the bot holds Hong Kong dollars in its own
  pot per mode (**bot HKD**, table `pool_fx`), separate from the USD books; HKD you do not allocate is never used. Converting USD to
  HKD stays in the Webull app (paper has a pretend *Convert* button and starts with HK$100,000). The Go-live page tests 7234, 7226
  and 7233 by buying one board lot (100 shares) and selling it back: Webull HK order format (five-digit symbol, market HK,
  ENHANCED_LIMIT on HKEX's tick table, optional BCAN), Hong Kong hours only, paid from bot HKD. Webull Thailand documents US
  trading only, so the result decides whether Hong Kong strategies are built; the section is not counted in readiness.
- **Growth of $10,000** (added 28 Oct 2026): on each strategy's Overview, above Falls to expect, from the same backtest run
  (so the dates always match). Comparison lines: the traded ETF and the signal index held (the first two benchmark series of
  the backtest); log scale by default; the real line is the time-weighted real index started at the backtest's value that day.
  Both charts are drawn at the page's real width with the same margins, so their years line up.
- **Opposite orders settled inside the bot** (added 29 Oct 2026, your request): when one strategy sells a symbol another
  buys while both plans are running, the shares move between the two strategies' books at one price (mid of bid/ask, else
  the last price) with no fee, and only the net goes to Webull. One account means the real position never needed both trades.
  The 20-year backtests show about 12 such days a year (USD, QLD, GLD, BIL). Each side gets an *inside the bot* fill
  (`orders.cross_with` = the other strategy, `broker_order_id` = internal, no submit time), so Webull order counts, fees and
  the Go-live counts are not changed. On by default (Execution page).
- **Hong Kong test removed** (29 Oct 2026, your check in the Webull app: Hong Kong trading is not allowed for this account): the
  Go-live checklist no longer has the *Hong Kong market* section and the bot refuses Hong Kong test trades. The HKD money block
  stays only so bot HKD can be returned; no strategy trades Hong Kong.
- **Two challengers added with no money** (2 Nov 2026, research *2x ETF Strategy Challengers* and its stress tests): a new
  strategy type `trend_gate` (Trend + volatility gate + dips) and two strategies built on it, meant to replace USD Trend +
  IBS-dip and ROM Trend + RSI(2) once you move the money. **USD · SMH trend + SMH IBS-dip** (SMH > SMA125 and calm over 2
  years → USD sized 40% ÷ USD volatility; below it, one-day USD buys after SMH IBS < 0.25; jumpy days after USD IBS < 0.15;
  cash) and **ROM · Trend + Vol + RSI & IBS dips** (IYW > EMA150 and calm → ROM; below it, RSI(2) < 5 dip trades sold above
  SMA5 and one-day buys after ROM IBS < 0.15; cash). The old strategies are not changed. On TradingView prices the bot's code
  gave the research engine's position on every day after the warm-up (10 years 74.5% / −37.5% and 60.0% / −34.3%). Both
  need their dip orders filled at the next open. They start with LINE alerts off (turn LINE on when you give them money). New installs: the paper account is now $170,000 (fifteen strategies);
  existing paper accounts keep their balance and the two new strategies get $10,000 each from its free cash.
- **Move as shares** (3 Nov 2026, your request after the ROM move sold ROM on Webull only for the new ROM strategy to buy it
  back): *Move* first hands over the shares the receiving strategy wants too, inside the bot at the bot's own valuation
  price (so neither strategy's profit changes), with no Webull order and no fee, so it also works when the market is closed.
  Only the rest is raised as before (cash first, then a split sell plan), and the receiving strategy does not trade on the
  same signal until that cash arrives (a new signal trades at once; the wait ends with the sell plan, however it ends). It takes up to its current target of that symbol, or a little more (at most half its band and 2%) when
  the sending strategy has too little cash for the rest; a rest smaller than one share (or $5) makes the move that much
  smaller rather than sell a crumb. If the rest cannot be raised, the shares stay moved and the screen and LINE say so.
  Not used for *wait for the next buy signal*, when the receiving strategy is not Active or its last check failed, or while
  either strategy has a plan or an order working. The move waits for a running check to finish (the web app stays
  responsive). Each side gets a done *move* plan with *inside the bot* fills, like opposite orders; the Go-live *plans*
  count leaves them out.
- **Gold challenger added with no money** (3 Nov 2026, research *Gold & Silver Challengers*, its full stress test and the
  2011–2020 test): a new metals type `metal_trend_calm` and the strategy **Gold · Slow trend + calm + RSI dips** (G1): UGL
  while the 4H GC Supertrend(150, 4) is up, the daily close is above its 50-day average and gold is calm (20-day volatility
  at or below its 80th percentile of the last 252 days), plus RSI(2) < 5 dip trades above the 200-day average, sold on a
  close above the 5-day average; cash otherwise. Daily closes are the futures' 17:00 New York session closes built from the
  same 4H bars, known when the 14:00 bar closes. It trades with the metals execution settings, like Gold #1 and #2, which
  are not changed. Research (OANDA spot 4H since 2006, bot timing, real fee): 10 years 22.6% / −22.0% (Gold #1 14.5% /
  −25.2%), since 2009 18.0% / −42.9%, 2011–2020 +7.2% a year (Gold #1 −1.2%); settings picked on 2009–2016 only made
  20.9% / −22.9% over 2016–2026. The bot's own code gave the research position at 99.97% of order times over the last 10
  years. LINE starts off. New installs: the paper account is now $180,000 (sixteen strategies).
- **Silver challengers added with no money** (3 Nov 2026, research *Gold & Silver Challengers* and its silver stress test): a
  new metals type `metal_trend_sized` and two strategies meant to share Silver #1 and #2's money half each.
  **Silver · Trend with gold's OK + vol size** (S1): AGQ while the 4H SI Supertrend(40, 2.5) is up and gold's own 4H GC
  Supertrend(30, 2.5) is up (gold's last closed bar at that time), sized 70% ÷ (2 × silver's 40-day volatility), at most 99%.
  **Silver · Trend + silver leading, else 1x** (S3): in a 4H SI Supertrend(180, 4) up-trend, AGQ sized 40% ÷ (2 × silver's
  20-day volatility) while the daily close is above its 100-day average and the gold/silver ratio is below its 100-day
  average; 99% SLV the rest of the up-trend; cash in down-trends. Sizes are resized only when they move more than 10% of the
  size held (history kind *SIZE*, LINE *RESIZE*). The backtest's metals path now takes per-bar targets from the strategy
  (other metals types unchanged). Research (OANDA spot 4H since 2006, bot timing, real fee), 10 years: S1 28.5% / −50.2%,
  S3 13.4% / −28.7%, half each 21.6% / −38.7% (Silver #1 12.8% / −60.7%); settings picked on 2009–2016 only made 21.7%
  (S1) and 6.4% (S3) over 2016–2026. The bot's own code gave the research position at 100% (S1) and 99.97% (S3) of order
  times over the last 10 years. Review fixes: a check waits until gold's 4H bar for the same 4 hours is complete (and, for the
  ratio, until gold has enough history); moving between AGQ and SLV or resizing is history kind *SIZE* (LINE *SWITCH* /
  *RESIZE*), never a *BUY* for money waiting for the next buy; the metals backtest rebalances sized targets that drift more
  than the rebalance band, like the bot; the health check also recomputes the daily SMA and ratio checks the long way.
  LINE starts off. New installs: the paper account is now $200,000 (eighteen strategies).
- **One 10-year window for every plan, ranked by return ÷ fall** (3 Nov 2026, your request to rank the strategies fairly):
  every default strategy's expected return is now its Oct 2016 – Oct 2026 result at the real fee, from one price source per
  family (TradingView daily for Nasdaq / semis / ROM, OANDA 4-hour for gold and silver). Before, the newer strategies planned
  on the lower history since 2008 and the older ones on their best decade, so the old ROM and USD strategies looked better than
  the new ones although the new ones beat them in every period on the same prices. The Dashboard's table now sorts by
  *Return ÷ fall* from those same numbers by default (best first; any header still sorts), and says that *1 year* / *3 years*
  are the plan compounded forward, not past results.
- **LINE follows the money** (4 Nov 2026, your request): new setting *Automatic* (LINE alerts page, on by default). A
  strategy's LINE switch is on while it is not Stopped and holds money (≥ $1 cash or any shares) in Live (the modes that are
  on when Live is off), and off when it is Stopped or empty. The switches are rewritten every scheduler tick and when the
  LINE or Strategies page loads; a message still goes while the switch is on from before, so the last messages of a strategy
  being emptied or stopped arrive. Critical alerts are unchanged. While Automatic is on the switches cannot be set by hand
  (they are greyed); turning it off keeps the current switches as the manual setting.
- **Order history replaces Trades** (9 Nov 2026, your request): Orders has two tabs, *Plans* (as before) and *Order history*
  (every order sent, all strategies), and each strategy page has an *Orders* card with its own orders. Unlike Trades (filled
  lots only) it also lists orders that did not fill, were refused or are still working, and shows Webull's order no. and the
  client order id so any order can be found again in the Webull app. *Check with Webull* (one order, or the whole page)
  compares status, filled shares, average price and fee with Webull, read-only. The old Trades link opens Order history with
  *Filled* selected; the CSV now carries every id.
- **Holdings by strategy** (14 Nov 2026, your request): the Dashboard's *What your money is in* now opens on **By strategy**
  (what each strategy holds: cash by reason and shares, checked against Webull, with *Not the bot's* underneath); the old
  market view is the **By market** switch, so nothing is shown twice. Portfolio has the full strategy × symbol table with the
  Webull check and the *Not the bot's* detail (OMER, the ADVM CVR, own USD cash, HKD cash). Strategies with $0 are hidden behind
  *Show N strategies with no money* (remembered per device); the Strategies page always lists all of them.
- **USD · Trend split added** (15 Nov 2026, your request after "Strategy research and stress tests"): round 3 USD split C as a
  new strategy type `trend_split`, with no money. A third each in SMA150 / ROC126 / EMA150 on SMH, each with a calm gate
  (90th, 90th, 80th percentile) and the credit check LQD ÷ IEF above its SMA100 on dividend-adjusted closes, one-day USD buys
  after SMH IBS < 0.30 below a leg's trend, legs rebalanced each January. The bot's backtest reproduces the research (10 years
  92.9% / −36.6% against 93.0% / −36.6%) and beats the three USD strategies over 3, 5, 10 years and since 2006, but made 22.9%
  in the last year against 95.8%, and the research's walk-forward check suggests about 73% a year out of sample.
- **QLD · Split 2C added** (15 Nov 2026, your request after "Strategy research and stress tests"): round 2 QLD split C as a
  new strategy type `split_mix` (the money split equally over several strategies on one ETF, each leg a strategy of an existing
  type, set back to equal each January), with no money. Legs: QLD-A (EMA100 trend + calm + RSI and IBS dips, type
  `trend_gate`), QLD-B and QLD-C (new type `ibd_gate`: IBD market direction on QQQ, B also above SMA200, calm gate, size by
  QLD's volatility 60% / 40%, one-day RSI dips); all park half in GLD. The IBD rule counts distribution days only since the
  last follow-through day and drops one once QQQ closes 5% above it (without that the backtest missed the 2020 rebound by 70
  points). The bot's backtest reproduces the research (10 years 50.5% / −21.1% against 50.1% / −21.0%) and beats every QLD
  strategy over 10 years and since 2006 with the smallest fall in every stress test; it makes a little less than QLD Trend +
  bear-dip + Vol at a 0.50% fee or with every order a day late, and the walk-forward check suggests about 33% to 36% a year
  out of sample. Its target holds still between leg changes, so a day's price move alone never makes a plan (the same was
  added to USD · Trend split).
- **ROM · Split 2C added** (15 Nov 2026, your request after "Strategy research and stress tests"): round 2 ROM split C as a
  `split_mix` with weighted legs, with no money: 67% in the rules of ROM · Trend + Vol + RSI & IBS dips (parks in cash) and 33%
  in a new rule (IYW above its close 252 days ago and LQD ÷ IEF above its SMA100, dip trades after 3 lower closes sold above
  SMA5, one-day dips after ROM IBS < 0.2, parks half in GLD), set back to 67% / 33% each January. For this `split_mix` now
  takes a weight per leg and legs that park differently (the backtest takes each day's target, gold included, from the mix),
  and `trend_gate` has three new options: ROC trend, the credit check and 3DOWN dip trades. The bot's backtest reproduces the
  research (10 years 60.9% / −26.3% against 60.7% / −26.3%): today's best return with a 10-point smaller fall, better over 1,
  3 and 5 years and with orders a day late, a little behind at a 0.50% fee. Two-thirds of it is ROM · Trend + Vol + RSI & IBS
  dips, so it is meant to replace that strategy, not to run beside it.
- **SSO · Slow MACD + calm + dips added** (15 Nov 2026, your request after "Strategy research and stress tests"): round 1
  SSO-A as a `trend_gate` default, with no money. SSO while SPY's EMA60 is above its EMA130 (a slow MACD above zero) and calm
  (90th percentile); below it, dip trades after SPY IBS < 0.20 sold above SMA5, and one-day buys after RSI(2) < 10; cash when
  out. For this `trend_gate` gained `ma_type` XEMA (with `fast_days`), `dip_entry` IBS (with `entry_ibs_max`) and `rsi_1d_buy`.
  The bot's backtest matches the research exactly (10 years 33.7% / −36.7% against SSO · Calm guard + dips' 28.6% / −37.1%;
  better since 2006 and at every fee). But the edge comes from crash years (2008, 2011, 2020, 2022): it was ahead in only 9 of 21
  calendar years, about 2 points a year behind from 2017 to 2026 without 2020, and weaker than Calm guard when orders are a day
  late. On SSO the research's walk-forward check made about 19% a year, less than holding SSO.
- **RXL · Ichimoku cloud + calm + S&P check + dips added** (15 Nov 2026, your request after "Strategy research and stress
  tests"): round 1 RXL-A as a `trend_gate` default, with no money. RXL while XLV's Ichimoku cloud trend (18/48/96, drawn 48 days
  ahead; on above the cloud, off below it, unchanged inside) is on, XLV is calm (80th percentile) and SPY is above its SMA200,
  sized 60% ÷ RXL volatility; below it, dip trades after XLV IBS < 0.25 sold above the previous day's high or after 5 days, and
  one-day buys after RSI(2) < 5; half GLD when out. For this `trend_gate` gained `ma_type` ICHI, a market check
  (`mkt_symbol`, `mkt_ma_days`) and `dip_exit` PREVHIGH (`dip_max_days`). The backtest matches the research exactly (10 years
  26.6% / −30.1% against RXL · Calm guard + dips' 18.6% / −34.6%), ahead in every test but a 0.50% fee. On RXL the research's
  walk-forward check made about 10% a year, less than holding RXL, so its extra return is the least proven of all the picks.
- **Check the rule on the strategy page** (15 Nov 2026, your request): the new strategies' Overview has a *Check the rule*
  section: one button per leg (and *Mix*), small charts of exactly the numbers each leg's rule compares (trend line, volatility
  gate, credit, S&P check, dips, size), one lane per condition, the rule's answer worked out from those lanes next to the
  bot's own decision (they agree on every day of 2 years for all six strategies it covers), a day check in plain words, and
  the matching TradingView settings. Kept next to the existing TradingView-style chart, which still shows the trades.
- **Profit & loss page** (16 Nov 2026, your request): sidebar → *Profit & loss* shows since start and month by month for the
  mode in the top bar: a summary (profit or loss, time-weighted % and the Dashboard's % of money put in, put in → worth now,
  the same money bought and held, days up/down, best and worst day, fees), worth against money put in over time, a year ×
  month returns grid, month statements (start + put in + profit = end), each strategy's part of the period and a strategy ×
  month table, plus a CSV. Since start is the Dashboard's number exactly and the months add up to it; deposits are never
  counted as a gain. Each strategy's Daily P&L tab gained a *By month* table, and the Dashboard's P&L card a *By month* link.
  The page has no "booked vs still open" split for months (the bot does not store a booked/open history per day); the
  buy-and-hold comparison was kept instead.
- **Good time to add money** (20 Nov 2026, your request): research on every strategy's backtest (each day ranked only
  against the days before it): at the 85th percentile below its high the Nasdaq/S&P strategies were more often up a year
  later, by more, and fell less first (ROM · Split 2C: 30 of 30 times up, typically +51% vs +40% on any day); gold, silver and
  USD · SMH had no edge; waiting for a dip with money you'd add anyway cost more than it saved. Now: a "Good time to add
  money?" card on every strategy's Overview (where it is, the past times as bars, $1,000 bad/typical/good year, the rule),
  "Where to put extra money now" on the Dashboard (replaces the Strong-buy banner), and the LINE message moved from the
  80th to the 85th percentile and only for strategies where it worked, with the odds in plain words. Pills: ▲ Buy zone
  70–84th, ▲▲ Good time to add 85th+, grey ▼ Deep fall where the signal has no edge. Docs → Buy zones: when to add money.
- **Dashboard add-money alert** (20 Nov 2026, your request): a green "… just got cheap" alert for a week after a strategy
  enters the add window (Add money to it / Why? / Dismiss), the add-window strategies as cards with $1,000 → typical, past
  times as dots and an Add money button each, "Less sure" lines for mixed ones, Hide (opens again on a new entry), and a
  green count badge next to Dashboard in the menu.
- **Add-money cards for every strategy, three colours, percent** (20 Nov 2026, your request): stopped strategies and
  strategies without money that are in the add window are shown too — green = money in it, blue = on, no money yet, grey
  dashed = stopped (Open to start) — and each card leads with the typical gain a year later in percent next to $1,000 →.
- **Buying power and 1-minute lots** (20 Nov 2026, after the Live open): (1) the money guard no longer blocks a buy as
  "money left the account" when the difference is buy orders already filled at Webull but not booked yet (it blocked lots
  2–3 of QLD · Split 2C and USD · Trend split with 1-minute spacing); (2) when Webull's buying power is below the cash
  ($15.70 of $21,497 that day), buys wait with one LINE message and a Dashboard/Money banner instead of an error per lot and
  a new top-up plan every few minutes; they resume when the buying power is back (+$100), and a short buying power is shared
  between the buying strategies by their cash; (3) orders under one share are priced at the market (Webull refused a 0.38
  GLD sell), and such a refusal no longer turns fractions off for the ETF (undone for GLD); (4) the Money page shows
  Webull's buying power next to the cash.
- **Restarts, weekend digests and splits** (23 Nov 2026, your request after a Saturday "Bot started."): the bot records a
  normal shutdown and its version (git commit); at the next start a new version is *Bot updated* and the same version a
  normal restart, both in Logs only. Only a start without a recorded shutdown (crash, out of memory, power loss) sends LINE
  (*Bot restarted unexpectedly*, its own event, instant). Digests pause from Saturday 12:00 to Monday 08:00 Bangkok (switch
  on the LINE page). The weekly report compared a ROM fill from before the 3-for-1 split with the split-adjusted open
  (−199.95%); fills at about 2×, 3×, 4× … (or ½, ⅓ …) of the open are now compared with the open before the split, other
  far-off fills are left out, and the stored reports were corrected once (no LINE).
- **Backups** (23 Nov 2026, your choice): nightly copies on the server kept 7 days (was 30) and small (prices the bot can
  download again left out; hourly gold/silver bars older than 700 days kept), each checked by SQLite. The download button
  makes a fresh compressed copy without secrets (Webull keys, LINE token, password hash, sign-ins, sign-in IPs) instead of
  the full database. The Dashboard reminds you when nothing was downloaded in 7 days. No automatic copy off the server: you
  download it.
- **Dashboard → Traded** (23 Nov 2026, your request): the last 3 US sessions side by side, one line per strategy (lots
  combined per ETF), with why it traded and a note when a signal's buys filled for less than 90%.
- **Fills seen in seconds, not minutes** (24 Nov 2026, Live): at the open Webull answered 429 *too many requests* to order-status
  checks; the bot skipped those orders and booked fills 7–13 minutes late (Webull's own times: filled 0.4 s to 2½ min after
  sending), so the next lots waited while USD fell about 4%. Now a separate 5-second order loop, one open-orders call per round,
  status calls one a second, a 3-second cooldown on 429 with the least-recently-checked order first, an alert after 2
  minutes without an answer, fresher Yahoo prices for orders (no Webull market data on this account), 0.5% price room
  for sells, no routine price refresh around the open, and the Webull library's request dumps (with the access token) off.
- **URAA · Uranium dip legs with a Cameco check (S1++) added** (27 Nov 2026, Strategy 1++ of the URAA research after four
  rounds; allowed on Live after a Webull test trade): new type `three_leg_dips` ([page](#/docs/strategy-uraa-s1pp)). Holds
  URAA only after sharp URA dips (about 6% of days): A a dip in a strong uptrend, B a 4% three-day drop in an uptrend (both
  confirmed by Cameco's RSI2 < 30), C an 8% crash at half size; each sold at the open after URA's first up close. URAA listed
  in Jun 2024, so the backtest models it as 2 × URA minus 14% a year before then. Without the research's T-bill parking
  (worse at 0.25% a side in the research itself). Expected return: the since-2011 figure with the research's Fukushima-weekend
  fall (−42.5%). New exposure group "Uranium".
- **AIBU · Breakout + calm + fast stop + dips (S2++) added** (27 Nov 2026, Strategy 2++ of the AIBU research, your
  choice over the recommended half S1++ / half S2++; allowed on Live after a Webull test trade): new type
  `breakout_calm_dip` ([page](#/docs/strategy-aibu-s2pp)). AIBU's own 30/20-day breakout while it is calm (80th
  percentile) and credit is healthy, sized 60% ÷ its volatility; a fast stop (AIBU −13% in 5 days → trend out 7 trading
  days); one-day buys after QQQ's RSI2 closes under 6. AIBU listed in May 2024; before then the backtest (and its signals)
  use a model, 2.26 × (70% IYW + 30% FDN) minus 4% a year. The research's T-bill parking is not used (it lowered every
  window after Webull's fee). The expected return is a planning figure: the since-2002 return with the research's
  2000–02 crash fall (−50%).
- **BIB · Rates + trend blend with IBS dips (Blend v) added** (27 Nov 2026, the BIB research's main pick after four
  rounds; allowed on Live after a Webull test trade): new type `rates_trend_blend` ([page](#/docs/strategy-bib-blend-v)).
  Half rule S3v (credit healthy, 10-year yield under its SMA50, TLT above its SMA100), half rule S2+v (XBI up over a year,
  credit, SPY and IWM above SMA200); a leg not holding buys a deep dip (BIB IBS < 0.05 while XBI is above SMA200) and
  one-day dips only while VIX is above 20. The research's T-bill interest on idle cash is not used: in the bot it means
  trading a T-bill ETF around about 56 trades a year, and the fees cost more than the interest. VIX settles at 16:15
  New York, so the engine fetches it again at 16:20 (LATE_FINAL) and the signal is decided again before the next open.
  New exposure group "Biotech" (IBB, XBI, BIB).
- **MAGX · Mag 7 trend + RSI2 dips (half S1+, half S2++) added** (27 Nov 2026, your choice of half Strategy 1+ and half
  Strategy 2++ of the MAGX research in one position; allowed on Live after a Webull test trade): new type `mag7_mix`
  ([page](#/docs/strategy-magx-s1p-s2pp)). Signals come from an equal-weight basket of the seven stocks that the bot builds
  (re-weighted each quarter): a 55/20-day breakout held while calm, credit healthy and SPY above SMA200, sized by MAGX's
  volatility (60% and 80% targets for the two halves, resized on 20-point moves); RSI2 dips out of the trend. MAGX listed in
  Feb 2024, so the backtest models it as 2 × the basket minus 8% a year before then. The expected return is the since-2004
  figure (45.3% / −39.1%), not the 10-year one, because the seven stocks are hindsight winners. New exposure group
  "Magnificent Seven" (counted in US tech).
- **CHAU · Half trend + half dip, yuan filter (S4) added** (27 Nov 2026, S4 of the CHAU research, kept after round 4;
  allowed on Live after a Webull test trade): new type `half_trend_dip` ([page](#/docs/strategy-chau-s4)). Half the money
  on ASHR's Supertrend 10/2 while FXI is above its SMA200, half on CHAU IBS < 0.2 dips (CHAU above SMA100, LQD ÷ IEF above
  SMA100, out at IBS > 0.8 or 5 closes), both only while USD/CNY is below its SMA50. The research's numbers use that
  day's USD/CNY close (the yuan's onshore market closes before the US one); with the previous day's close the 10-year
  result drops from 288% to 253%, so the bot uses that day's close, read at 16:05 New York. The exposure group "China
  internet" is now "China" (CWEB and CHAU).
- **TSXU · Trend + calm + credit + dips (2+) added** (27 Nov 2026, Strategy 2+ of the TSXU research, unbeaten after four
  rounds; allowed on Live after a Webull test trade, against the advice that it repeats the USD strategies): new type
  `trend_credit_dip` ([page](#/docs/strategy-tsxu-2plus)). Hold TSXU while SMH is above its EMA200 (1% band), calm and
  LQD ÷ IEF is above its SMA100; otherwise one-day buys after SMH closes with IBS < 0.25 (75% when SMH is stormy). TSXU
  listed on 1 Oct 2025, so the backtest models it as 2 × SMH minus 5% a year before then. The research started in 2013;
  the bot's backtest from 2002 shows the rules lost money in 2002–2012 (−7% a year, worst fall −82%), so the expected
  return is the since-2002 figure, not the 10-year one.
- **UWM · Trend + credit + calm dips (A3 + R3) added** (27 Nov 2026, your request to combine rules A3 and R3 into one strategy;
  allowed on Live after a Webull test trade): new type `two_rule_mix` ([page](#/docs/strategy-uwm-a3-r3)). Each day it
  holds half of what A3 holds and half of what R3 holds, in one UWM position.
  - **Backtest**: on UWM's real prices since 2007, with dividends added back to the signal prices as in the research (the
    bond ETFs in the credit checks pay monthly). 24.7% a year with a −33.3% worst fall over 10 years, 23.5% / −38.1% since
    2007; the research's half-and-half figure was 26.9% / −33.2%.
  - Added with no money.
- **RAM · Momentum + calm + one-day dips added** (26 Nov 2026, your choice of rule A over B; allowed on Live after a
  Webull test trade): new type `momentum_calm` ([page](#/docs/strategy-ram-mom-calm)). Holds RAM while Micron and SMH are
  above their close of 126 days ago, Micron above its close of 20 days ago and SMH calm; otherwise one-day dips after RAM
  closes near its low.
  - **Backtest**: RAM before its listing (Jun 2026) is modelled from US memory stocks. The bot's backtest made 73.7% a year
    over 10 years (−62.5% worst fall) and 34.9% / −71.1% since Dec 2002; since RAM listed −15.0% against −84.4% held.
  - **Expected return**: the Dashboard plans with the since-2002 figure, because the 2025–26 boom dominates the 10 years.
    Added with no money.
- **QPUX · Dip + trend + RSI, Bitcoin check (Safe) added** (26 Nov 2026, your choice of the Safe version after comparing
  three versions' growth and falls; allowed on Live after a Webull test trade): new type `quantum_mix`
  ([page](#/docs/strategy-qpux-safe)).
  - **Legs**: a one-day buy after a weak close of the quantum-stock basket (IONQ, RGTI, QBTS, QUBT), a volatility-sized trend leg
    (QPUX above SMA50, QQQ above SMA200) and an RSI(2) bounce leg.
  - **Bitcoin check**: every leg needs Bitcoin's previous daily close above its 100-day average.
  - **Backtest**: QPUX before its listing (Aug 2025) is modelled from the basket. The bot's backtest made 124% a year with a
    −23% worst fall since Jul 2022; on real QPUX only it made +122% against −95% held.
  - **Expected return**: because the real history is 1.3 years and the research's walk-forward check lost money, the
    Dashboard plans with a deliberately low 15% a year and a −40% fall. Added with no money.
- **CWEB · Trend + Hang Seng crash buys added** (26 Nov 2026, your choice of Pick 4+ after comparing the falls of Pick 4 and
  Pick 4+): the first strategy outside US markets ([page](#/docs/strategy-cweb-trend-crash)). New in the bot for it:
  - a Hang Seng check after Hong Kong's close (15:15 Bangkok) that plans a buy for that day's US open;
  - a take-profit read from the first minute's open;
  - day limit orders (one order at a fixed price, not re-priced, cancelled before the close);
  - a backtest that trades inside the day;
  - signals on dividend-adjusted KWEB and FXI, as in the research.
  The bot's backtest matches the research within about a point a year (40.5% / −24.7% over 10 years against 40.4% / −23.0%).
  The research advises planning on 17–24% a year, below what the haircut leaves (the page says so). Added with no money;
  run a Webull test trade of CWEB before any Live money.
- **Buying-power refusals are not fraction refusals** (25 Nov 2026): Webull's *Insufficient Buying Power* on a fractional lot
  had switched Live USD (6 Nov) and QLD (23 Nov) to whole shares for good, which left 0.99 and 0.95 QLD unsold in two
  strategies that were out. Now such a lot is re-read and sent again sized to 97% of the buying power Webull frees (at the
  highest re-priced limit), or the buys wait for buying power; the two switches are undone. The money guard subtracts buys
  sent after the (15-second cached) balance read. `app.webull_check` also reads the open-orders list, to confirm on the real
  account that the fast order loop can use it.

