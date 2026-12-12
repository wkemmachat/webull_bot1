"""Write synthetic price files to data/csv so the app can run offline (DATA_SOURCE=csv): tests and demos.

  python scripts/make_demo_data.py [--dir data/csv] [--days 500]

GC/SI: hourly futures bars in COMEX session hours. ETFs: daily bars (QQQ, SMH, QLD, USD, GLD, BIL, SGOV, UGL, AGQ, SLV, IYW, ROM, DIA, DDM, SSO, XLV, RXL, LQD, IEF, KWEB, CWEB, FXI)
and the Hang Seng (^HSI).
The prices are random walks, NOT real market data.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd


def walk(seed, n, drift, vol, start):
    rng = np.random.default_rng(seed)
    r = rng.normal(drift, vol, n)
    c = start * np.exp(np.cumsum(r))
    o = np.r_[start, c[:-1]]
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, vol * 0.5, n)))
    l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, vol * 0.5, n)))
    return o, h, l, c


def hourly(seed, days, start, drift, vol, now):
    idx = pd.date_range(now - timedelta(days=days), now, freq="1h", tz="UTC")
    ny = idx.tz_convert("America/New_York")
    wd, hr = ny.weekday, ny.hour
    keep = ~((wd == 5) | ((wd == 6) & (hr < 18)) | ((wd == 4) & (hr >= 17)) | (hr == 17))
    idx = idx[keep][:-1]
    o, h, l, c = walk(seed, len(idx), drift, vol, start)
    return pd.DataFrame({"t": (idx.astype("int64") // 10 ** 9), "o": o, "h": h, "l": l, "c": c, "v": 1000})


def daily(seed, days, start, drift, vol, now):
    idx = pd.bdate_range(end=(now - timedelta(days=1)).date(), periods=days, tz="UTC")
    o, h, l, c = walk(seed, len(idx), drift, vol, start)
    return pd.DataFrame({"t": (idx.astype("int64") // 10 ** 9), "o": o, "h": h, "l": l, "c": c, "v": 1e6})


def lever(base: pd.DataFrame, k: float, start: float):
    r = base["c"].pct_change().fillna(0).values
    c = start * np.cumprod(1 + k * r)
    o = np.r_[start, c[:-1]]
    rng = np.random.default_rng(int(start))
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.004, len(c))))
    l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.004, len(c))))
    return pd.DataFrame({"t": base["t"], "o": o, "h": h, "l": l, "c": c, "v": 1e6})


def main(out: Path, days: int, now=None):
    now = now or datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    out.mkdir(parents=True, exist_ok=True)
    gc = hourly(1, min(days, 700), 3600, 0.00006, 0.0028, now)
    si = hourly(2, min(days, 700), 44, 0.00008, 0.0045, now)
    gc.to_csv(out / "GC_1h.csv", index=False)
    si.to_csv(out / "SI_1h.csv", index=False)
    nd = int(days * 5 / 7) + 260
    qqq = daily(3, nd, 380, 0.0007, 0.012, now)
    smh = daily(4, nd, 180, 0.0008, 0.018, now)
    gld = daily(5, nd, 200, 0.0004, 0.009, now)
    for name, df in {"QQQ": qqq, "SMH": smh, "GLD": gld, "QLD": lever(qqq, 2, 70), "QID": lever(qqq, -2, 40), "USD": lever(smh, 2, 50), "TSXU": lever(smh, 2, 60), "SSG": lever(smh, -2, 25),
                     "UGL": lever(gld, 2, 40), "AGQ": lever(daily(6, nd, 30, 0.0004, 0.016, now), 2, 35),
                     "BIL": daily(7, nd, 91.0, 0.00015, 0.0003, now), "SGOV": daily(8, nd, 100.2, 0.00015, 0.0003, now),
                     "SPY": daily(9, nd, 500, 0.0005, 0.01, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    slv = daily(6, nd, 30, 0.0004, 0.016, now)                       # 1x silver (the same path AGQ is built from)
    slv.to_csv(out / "SLV_1d.csv", index=False)
    iyw = daily(10, nd, 150, 0.0008, 0.014, now)                     # US technology (ROM's index) and ROM itself
    for name, df in {"IYW": iyw, "ROM": lever(iyw, 2, 60), "AIBU": lever(iyw, 2, 30), "FDN": daily(45, nd, 200, 0.0004, 0.016, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    dia = daily(11, nd, 420, 0.0004, 0.010, now)                     # Dow 1x and DDM
    for name, df in {"DIA": dia, "DDM": lever(dia, 2, 80)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    spy = daily(9, nd, 500, 0.0005, 0.01, now)                       # SSO from the same S&P 500 path; health care 1x (XLV) and RXL
    xlv = daily(12, nd, 140, 0.0003, 0.009, now)
    for name, df in {"SSO": lever(spy, 2, 90), "XLV": xlv, "RXL": lever(xlv, 2, 100)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    for name, df in {"LQD": daily(13, nd, 110, 0.0001, 0.004, now), "IEF": daily(14, nd, 96, 0.00005, 0.004, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)                # credit check of USD · Trend split (LQD ÷ IEF)
    kweb = daily(15, nd, 30, 0.0003, 0.022, now)                    # China internet 1x, CWEB (2x), FXI and the Hang Seng
    for name, df in {"KWEB": kweb, "CWEB": lever(kweb, 2, 25), "FXI": daily(16, nd, 32, 0.0002, 0.015, now),
                     "^HSI": daily(17, nd, 22000, 0.0001, 0.016, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    qb = {s: daily(18 + k, nd, 10 + 5 * k, 0.0005, 0.05, now) for k, s in enumerate(("IONQ", "RGTI", "QBTS", "QUBT"))}
    for name, df in {**qb, "QPUX": lever(qb["IONQ"], 2, 20), "BTC-USD": daily(22, nd, 60000, 0.0005, 0.03, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)               # quantum stocks, QPUX (2x) and Bitcoin
    mu = daily(23, nd, 100, 0.0006, 0.03, now)                      # memory: Micron, Seagate, Western Digital and RAM (2x)
    for name, df in {"MU": mu, "STX": daily(24, nd, 90, 0.0005, 0.025, now), "WDC": daily(25, nd, 60, 0.0005, 0.025, now),
                     "RAM": lever(mu, 2, 15)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    iwm = daily(26, nd, 200, 0.0003, 0.014, now)                    # small caps (IWM, UWM 2x) and the UWM checks
    for name, df in {"IWM": iwm, "UWM": lever(iwm, 2, 30), "SPY": daily(27, nd, 450, 0.0004, 0.01, now), "HYG": daily(28, nd, 80, 0.0001, 0.004, now),
                     "XLY": daily(29, nd, 180, 0.0004, 0.012, now), "XLP": daily(30, nd, 75, 0.0002, 0.008, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    ashr = daily(31, nd, 28, 0.0002, 0.015, now)                    # China A-shares (ASHR, CHAU 2x) and the yuan (USD/CNY)
    for name, df in {"ASHR": ashr, "CHAU": lever(ashr, 2, 15), "CNY=X": daily(32, nd, 7.1, 0.0, 0.002, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    mag = {s: daily(33 + k, nd, 100 + 40 * k, 0.0008, 0.02, now) for k, s in enumerate(("AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA"))}
    for name, df in {**mag, "MAGX": lever(mag["NVDA"], 2, 40)}.items():   # the Magnificent Seven and MAGX (2x)
        df.to_csv(out / f"{name}_1d.csv", index=False)
    ibb = daily(40, nd, 140, 0.0003, 0.015, now)                    # biotech (IBB, XBI, BIB 2x), rates (TLT, ^TNX) and VIX
    for name, df in {"IBB": ibb, "BIB": lever(ibb, 2, 50), "XBI": daily(41, nd, 90, 0.0003, 0.02, now), "TLT": daily(42, nd, 90, 0.0001, 0.009, now),
                     "^TNX": daily(43, nd, 4.2, 0.0, 0.015, now), "^VIX": daily(44, nd, 20, 0.0, 0.06, now), "^VIX3M": daily(45, nd, 21, 0.0, 0.045, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    ura = daily(46, nd, 30, 0.0002, 0.022, now)                     # uranium (URA, URAA 2x) and Cameco
    for name, df in {"URA": ura, "URAA": lever(ura, 2, 20), "CCJ": daily(47, nd, 50, 0.0003, 0.028, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    inda = daily(48, nd, 50, 0.0004, 0.011, now)                    # India (INDA, EPI, INDL 2x), the Nifty 50 and USD/INR
    for name, df in {"INDA": inda, "EPI": daily(49, nd, 42, 0.0004, 0.012, now), "INDL": lever(inda, 2, 45), "EEM": daily(50, nd, 45, 0.0001, 0.011, now),
                     "^NSEI": daily(51, nd, 22000, 0.0004, 0.01, now), "INR=X": daily(52, nd, 83, 0.0001, 0.003, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    ewz = daily(53, nd, 30, 0.0003, 0.018, now)                     # Brazil (EWZ, BRZU 2x)
    for name, df in {"EWZ": ewz, "BRZU": lever(ewz, 2, 40)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    eem = pd.read_csv(out / "EEM_1d.csv")                            # emerging markets 2x (EET, from EEM's path) and the dollar index
    for name, df in {"EET": lever(eem, 2, 30), "DX-Y.NYB": daily(54, nd, 100, 0.0, 0.004, now)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    xlp = pd.read_csv(out / "XLP_1d.csv")                            # staples 2x (UGE, from XLP's path) and communication services (XLC, LTL 2x)
    xlc = daily(56, nd, 100, 0.0004, 0.013, now)
    for name, df in {"UGE": lever(xlp, 2, 20), "XLC": xlc, "LTL": lever(xlc, 2, 23)}.items():
        df.to_csv(out / f"{name}_1d.csv", index=False)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data/csv")
    ap.add_argument("--days", type=int, default=500)
    a = ap.parse_args()
    print("wrote", main(Path(a.dir), a.days))
