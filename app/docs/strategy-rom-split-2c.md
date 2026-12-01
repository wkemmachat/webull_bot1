<!--{"title": "ROM · Three-way split + bear hedge (Strategy 3)", "group": "The strategies"}-->
# ROM · Three-way split + bear hedge (Strategy 3)

Trades **ROM (ProShares Ultra Technology, 2x US tech)** from the 1x tech ETF **IYW**. The money is split into **three legs, a third each**, and a **bear hedge** holds **QID (ProShares UltraShort QQQ, −2x Nasdaq-100)** with half of the money when every leg is out and credit is weak.

This is **Strategy 3 of the ROM research, round 5** (1 Dec 2026). It replaced *ROM · Split 2C* **in place** on 1 Dec 2026 (same strategy, so it keeps its money, its pool place and its history; the old settings are in Logs).

**The hedge starts switched off.** It is shown (checks, chart, decision log) but not bought until you turn on *Parameters → Bear hedge: trade it*, after a QID test trade on Webull Thailand. Until then the strategy runs the three legs only.

**Why QID and not TECS:** the research hedged with TECS (−3x tech) at a third of the money. On 1 Dec 2026 Webull Thailand refused TECS: this account may trade only −2x, −1x and 2x leveraged and inverse ETFs (OPENAPI_LEVER_REVERSE_ETF_LIMIT). QID at half the money is the same −1x exposure. REW (−2x tech) follows the research's index more closely (10 years 65.5% / −30.4%) but trades only about $0.6M a day; QID trades about $490M a day.

## The three legs

After each US close, from the daily bars of IYW, ROM, LQD, IEF (and GLD, QID). Each leg is a complete *Trend + calm gate* strategy.

| | **A** · EMA150 trend + calm | **B** · ROC252 + credit | **C** · Supertrend + calm (new) |
|---|---|---|---|
| Trend | IYW above its **EMA150** | IYW above its close **252 trading days ago** | IYW **Supertrend (ATR 30, factor 5)** up |
| Gate | **Calm**: IYW 20-day volatility below its 90th percentile of 252 days | **Credit OK**: LQD ÷ IEF (dividend-adjusted) above its SMA100 | **Calm**: below its 80th percentile of 126 days |
| In the trend | 100% ROM | 100% ROM | 100% ROM |
| Dip trade (trend off) | RSI(2) < 5, sold on a close above SMA5 | 3 lower closes in a row, sold above SMA5 | RSI(2) < 5, sold above SMA5 |
| One-day dip (trend off) | ROM IBS < 0.15 | ROM IBS < 0.20 | ROM IBS < 0.15 |
| When out | cash | 50% GLD + 50% cash | cash |

- Leg A is the same rule as [ROM · Trend + Vol + RSI & IBS dips](#/docs/strategy-rom-vol-ibs); leg B is the second leg of the old Split 2C.
- Each leg is a sub-account. **On the first trading day of each year they are set back to a third each**; in between each grows with what it holds. The share in ROM is the sum of the legs that are in: 0, about a third, two-thirds or all.

## The bear hedge

- **On** after a close where **no leg holds ROM** and **LQD ÷ IEF** (dividend-adjusted) is **below its 100-day average**: buy **QID with 50% of the money** at the next open. Leg B keeps its gold.
- **Off** at the next open after a close where a leg buys ROM or credit is OK again.
- The research's round 4 hedge also needed IYW below its SMA200; round 5 dropped that test (simpler, and ahead in 97–100% of the settings pairs it tried): at the start of a fall the calm tests take the legs out while IYW is still above its SMA200.
- **Risks:** the gain comes from a few bear markets (2008, 2022, 2025); in 2020 it cost about 12 points. It needs next-open fills. QID follows the Nasdaq-100, not tech alone, so it hedges ROM a little less closely than the research's TECS.

## Backtest results

The bot's own code on Yahoo daily prices to 30 Nov 2026: decide at the close, trade at the next open, Webull's fee (0.11% a side), cash earns nothing. ROM before Feb 2007 is 2 × IYW and QID before Jul 2006 is −2 × QQQ, less fees. The research's numbers (TECS hedge) are in brackets. The **Backtest** tab follows your setting: with the hedge switched off it shows the "hedge off" column.

| Period | **Hedge on (QID 50%)** | **Hedge off** (as set now) | Old Split 2C | ROM · Trend + Vol + RSI & IBS dips | ROM Trend + RSI(2) |
|---|---|---|---|---|---|
| 1 year | **+36.8% / −25.7%** (39.1 / −25.3) | +30.6% / −29.0% | +18.1% / −31.2% | +9.1% / −40.4% | +11.3% / −39.9% |
| 3 years | **+65.9% / −25.7%** (68.8 / −25.3) | +56.2% / −29.0% | +48.9% / −31.2% | +36.9% / −40.4% | +36.4% / −39.9% |
| 5 years | **+58.0% / −30.9%** (59.0 / −31.3) | +47.2% / −29.0% | +42.8% / −31.2% | +37.0% / −40.4% | +34.2% / −39.9% |
| 10 years | **+63.8% / −30.9%** (64.6 / −31.3) | +57.8% / −29.0% | +59.4% / −31.2% | +58.1% / −40.4% | +48.3% / −39.9% |
| Since 2006 | **+44.3% / −33.9%** (45.8 / −32.1) | +38.3% / −35.4% | +38.4% / −34.6% | +37.1% / −40.6% | +27.7% / −65.1% |

Each cell is the return a year / worst fall. 10-year Sharpe: 1.48 hedge on, 1.42 hedge off, 1.39 old Split 2C. About 54 trades a year.

**With the hedge off, the 10-year return is 1.6 points a year below the old Split 2C** (better over 1, 3 and 5 years, and a smaller fall); the edge over 10 years comes from the hedge.

### Stress tests (10 years, hedge on / hedge off)

| Test | Hedge on | Hedge off |
|---|---|---|
| Normal | 63.8% / −30.9% | 57.8% / −29.0% |
| Fee 0.25% a side | 55.8% / −33.9% | 51.9% / −31.7% |
| Every order a day late | 48.4% / −31.3% | 44.2% / −29.5% |

### Year by year (%)

| Year | Hedge on | Hedge off | Old Split 2C | ROM held |
|---|---|---|---|---|
| 2008 | **+129** | +26 | +26 | −73 |
| 2011 | −7 | −3 | −8 | −7 |
| 2018 | +28 | +17 | +14 | −10 |
| 2020 | +116 | +128 | **+156** | +80 |
| 2021 | +48 | +55 | **+71** | +78 |
| 2022 | **+40** | +12 | +7 | −64 |
| 2025 | **+122** | +93 | +87 | +36 |
| 2026 to 30 Nov | **+40** | +34 | +21 | +10 |

The Backtest tab has every year.

## Read before relying on it

- **Plan for about 39–41% a year and a fall of 50–80%.** The research's walk-forward check of ROM rules made about 39% a year, and on built prices of the 2000–2002 crash every ROM strategy tried fell about 80%.
- Keep *Entries start* on "as soon as the market is open": the one-day dips and the hedge both need the next open.
- Before turning the hedge on: a QID test trade (Go-live → Test trade) must pass.

<!--expected:rom_split_2c-->
