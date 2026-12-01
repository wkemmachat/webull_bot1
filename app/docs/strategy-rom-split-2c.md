<!--{"title": "ROM · Three-way split + bear hedge (Strategy 3)", "group": "The strategies"}-->
# ROM · Three-way split + bear hedge (Strategy 3)

Trades **ROM (ProShares Ultra Technology, 2x US tech)** from the 1x tech ETF **IYW**. The money is split into **three legs, a third each**, and a **bear hedge** holds **TECS (Direxion Daily Technology Bear 3X, −3x tech)** with a third of the money when every leg is out and credit is weak.

This is **Strategy 3 of the ROM research, round 5** (1 Dec 2026). It replaced *ROM · Split 2C* **in place** on 1 Dec 2026 (same strategy, so it keeps its money, its pool place and its history; the old settings are in Logs).

**The hedge starts switched off.** It is shown (checks, chart, decision log) but not bought until you turn on *Parameters → Bear hedge: trade it*, after a small TECS test trade on Webull Thailand. Until then the strategy runs the three legs only.

## The three legs

After each US close, from the daily bars of IYW, ROM, LQD, IEF (and GLD, TECS). Each leg is a complete *Trend + calm gate* strategy.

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

- **On** after a close where **no leg holds ROM** and **LQD ÷ IEF** (dividend-adjusted) is **below its 100-day average**: buy **TECS with 33% of the money** at the next open. Leg B keeps its gold.
- **Off** at the next open after a close where a leg buys ROM or credit is OK again.
- The research's round 4 hedge also needed IYW below its SMA200; round 5 dropped that test (simpler, and ahead in 97–100% of the settings pairs it tried): at the start of a fall the calm tests take the legs out while IYW is still above its SMA200.
- **Risks:** the gain comes from a few bear markets (2008 +142 points, 2022, 2025); in 2020 it cost about 13 points. It needs next-open fills: with every order a day late the gain is gone. TECS's availability on Webull Thailand isn't checked yet.

## Backtest results

The bot's own code on Yahoo daily prices to 30 Nov 2026: decide at the close, trade at the next open, Webull's fee (0.11% a side), cash earns nothing. ROM before Feb 2007 is 2 × IYW and TECS before Dec 2008 is −3 × IYW, less fees. The research's numbers are in brackets. The **Backtest** tab follows your setting: with the hedge switched off it shows the "hedge off" column.

| Period | **Hedge on** | **Hedge off** (as set now) | Old Split 2C | ROM · Trend + Vol + RSI & IBS dips | ROM Trend + RSI(2) |
|---|---|---|---|---|---|
| 1 year | **+40.2% / −25.2%** (39.1 / −25.3) | +30.6% / −29.0% | +18.1% / −31.2% | +9.1% / −40.4% | +11.3% / −39.9% |
| 3 years | **+69.2% / −25.2%** (68.8 / −25.3) | +56.2% / −29.0% | +48.9% / −31.2% | +36.9% / −40.4% | +36.4% / −39.9% |
| 5 years | **+59.7% / −30.0%** (59.0 / −31.3) | +47.2% / −29.0% | +42.8% / −31.2% | +37.0% / −40.4% | +34.2% / −39.9% |
| 10 years | **+64.9% / −30.0%** (64.6 / −31.3) | +57.8% / −29.0% | +59.4% / −31.2% | +58.1% / −40.4% | +48.3% / −39.9% |
| Since 2006 | **+45.4% / −32.3%** (45.8 / −32.1) | +38.3% / −35.4% | +38.4% / −34.6% | +37.1% / −40.6% | +27.7% / −65.1% |

Each cell is the return a year / worst fall. 10-year Sharpe: 1.49 hedge on, 1.42 hedge off, 1.39 old Split 2C. About 54 trades a year.

**With the hedge off, the 10-year return is 1.6 points a year below the old Split 2C** (better over 1, 3 and 5 years, and a smaller fall); the edge over 10 years comes from the hedge.

### Stress tests (10 years, hedge on / hedge off)

| Test | Hedge on | Hedge off |
|---|---|---|
| Normal | 64.9% / −30.0% | 57.8% / −29.0% |
| Fee 0.25% a side | 57.5% / −32.7% | 51.9% / −31.7% |
| Every order a day late | 47.3% / −34.6% | 44.2% / −29.5% |

### Year by year (%)

| Year | Hedge on | Hedge off | Old Split 2C | ROM held |
|---|---|---|---|---|
| 2008 | **+144** | +26 | +26 | −73 |
| 2011 | −3 | −3 | −8 | −7 |
| 2018 | +32 | +17 | +14 | −10 |
| 2020 | +115 | +128 | **+156** | +80 |
| 2021 | +48 | +55 | **+71** | +78 |
| 2022 | **+39** | +12 | +7 | −64 |
| 2025 | **+126** | +93 | +87 | +36 |
| 2026 to 30 Nov | **+43** | +34 | +21 | +10 |

The Backtest tab has every year.

## Read before relying on it

- **Plan for about 39–41% a year and a fall of 50–80%.** The research's walk-forward check of ROM rules made about 39% a year, and on built prices of the 2000–2002 crash every ROM strategy tried fell about 80%.
- Keep *Entries start* on "as soon as the market is open": the one-day dips and the hedge both need the next open.

<!--expected:rom_split_2c-->
