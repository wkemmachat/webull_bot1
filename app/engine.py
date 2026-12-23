"""The bot's loop (every 30 seconds): refresh prices → evaluate every strategy → record new signals and
alert them → let each trading mode follow the targets → send due order lots → LINE → daily jobs."""
from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import brokers, db, execution, ledger, marketdata as md, markethours as mh, metals, notify, pool
from . import strategies as S
from .config import BACKUP_DIR, DB_PATH, DISPLAY_TZ

log = logging.getLogger("engine")
NY = ZoneInfo("America/New_York")
TZ = ZoneInfo(DISPLAY_TZ)
_lock = threading.Lock()
STALE_S = {"signal": 3 * 3600, "regime": 4 * 86400}


# ---------------------------------------------------------------- data
def _needs():
    out = set()
    for s in S.all_instances():
        for x in s.data_needs():
            out.add(x)
    return sorted(out)


RETRY_MAX_S = 30 * 60          # after failures: retry after 1, 2, 4 … minutes, at most every 30 minutes
ALERT_AFTER_S = 30 * 60        # only tell LINE when a feed has been failing this long while it matters


def _matters(sym, tf, now):
    """Is fresh data needed right now? 1h futures: COMEX open. Daily ETFs: a US trading day."""
    if tf == "1h":
        return metals.last_close(now) is None
    return mh.is_trading_day(now.astimezone(NY).date())


def refresh_data(now, force=False):
    status = db.get_state("data_status") or {}
    errors, alerts, fixed = [], [], []
    for sym, tf in _needs():
        key = f"{sym}:{tf}"
        last = md.last_update(sym, tf) or 0
        prev = status.get(key) or {}
        fails = int(prev.get("fails") or 0) if not prev.get("ok", True) else 0
        if fails and not force and time.time() - (prev.get("at") or 0) < min(RETRY_MAX_S, 60 * 2 ** (fails - 1)):
            continue                                  # back off: Yahoo is having a bad moment
        try:
            if tf == "1h":
                if force or metals.due(sym, now):
                    n = metals.update(sym)
                    status[key] = {"ok": True, "at": int(time.time()), "bars": n}
            else:
                if force or _daily_due(sym, now, last):
                    n = md.update(sym, "1d")
                    status[key] = {"ok": True, "at": int(time.time()), "bars": n}
        except Exception as e:
            log.warning("data %s: %s", key, e)
            since = prev.get("since") if fails else int(time.time())
            status[key] = {"ok": False, "at": int(time.time()), "error": str(e)[:300], "fails": fails + 1, "since": since,
                           "alerted": prev.get("alerted") if fails else None, "last_ok": prev.get("last_ok") or last}
            errors.append(f"{key}: {e}")
            if time.time() - since >= ALERT_AFTER_S and _matters(sym, tf, now) and not status[key]["alerted"]:
                status[key]["alerted"] = int(time.time())
                alerts.append(f"{key}: failing for {int((time.time() - since) // 60)} min ({e})")
        else:
            if prev.get("alerted"):
                fixed.append(key)
            if key in status and status[key].get("ok"):
                status[key]["last_ok"] = int(time.time())
    db.set_state("data_status", status)
    if errors:
        db.add_event("warn", "data", "Price data problem (retrying)", "\n".join(errors[:10]))
    if alerts:
        notify.send("data", "Price data problem — the bot keeps retrying and does not trade on old prices:\n" + "\n".join(alerts[:6]))
        db.set_state("data_alert_at", int(time.time()))
    if fixed:
        notify.send("data", "Price data OK again: " + ", ".join(fixed))
        db.add_event("info", "data", "Price data OK again", ", ".join(fixed))
    return errors


HK_INDEXES = {"^HSI": ("Asia/Hong_Kong", "16:15"),   # index → (time zone, when its daily close is final)
              "^NSEI": ("Asia/Kolkata", "15:50")}     # Nifty 50: decides INDL's trend before the US open (17:20 Bangkok)
LATE_FINAL = {"^VIX": "16:20"}   # US indexes that settle after 16:00 New York (VIX at 16:15): fetched again once settled


def _daily_due(sym, now, last):
    if md.source() == "csv":
        return time.time() - last > 60
    if sym in HK_INDEXES:                             # Hong Kong (15:15 Bangkok) and India (17:20): before the US open
        tz = ZoneInfo(HK_INDEXES[sym][0])
        loc = now.astimezone(tz)
        fin = datetime.combine(loc.date(), datetime.strptime(HK_INDEXES[sym][1], "%H:%M").time(), tz)
        if loc.weekday() < 5 and now >= fin and last < fin.timestamp():
            return True
        return time.time() - last > 30 * 60
    ny = now.astimezone(NY)
    after_close = datetime.combine(ny.date(), datetime.strptime("16:07", "%H:%M").time(), NY)
    if ny >= after_close and last < after_close.timestamp() and mh.is_trading_day(ny.date()):
        return True                                   # the closing bar
    if sym in LATE_FINAL:
        fin = datetime.combine(ny.date(), datetime.strptime(LATE_FINAL[sym], "%H:%M").time(), NY)
        if ny >= fin and last < fin.timestamp() and mh.is_trading_day(ny.date()):
            return True                               # its settled close (the signal is decided again before the next open)
    b = mh.session_bounds(ny.date())
    if b and b[0] - timedelta(minutes=5) <= now <= b[0] + timedelta(minutes=20) and last:
        return False                                  # the open: orders first (signals are decided at the close anyway)
    return time.time() - last > 30 * 60               # charts during the day


# ---------------------------------------------------------------- evaluation + signals
def _signal_text(s, h):
    if hasattr(s, "signal_message"):
        return s.signal_message(h)
    if h["kind"] == "STATE":
        tgt = s.target_for(h["to"]) if hasattr(s, "target_for") else {}
        pos = " + ".join(f"{w * 100:.0f}% {k}" for k, w in sorted(tgt.items(), key=lambda x: -x[1]))
        return f"REGIME · {s.name}: {h['from']} → {h['to']}\n{h['text']}\nNew target: {pos}"
    word = "BUY" if h["kind"] == "BUY" else "SELL"
    tgt = s.params.get("etf") if word == "BUY" else (s.params.get("cash_etf") or "cash")
    return f"{word} · {s.name}\n{h['text']}\nMoves to {tgt}"


STOPPED_EVERY_S = 600       # stopped strategies (no money, no plans) are re-evaluated every 10 minutes, not every tick


def evaluate_all(now):
    out = {}
    for s in S.all_instances():
        prev = db.one("SELECT * FROM strategy_state WHERE strategy=?", (s.id,))
        if (s.row.get("control") == "stopped" and prev and prev.get("computed_at")
                and time.time() - prev["computed_at"] < STOPPED_EVERY_S):
            continue
        try:
            ev = s.evaluate(now)
        except Exception as e:
            ev = {"ok": False, "error": str(e)[:300]}
        ev["computed_at"] = int(time.time())
        if ev.get("ok"):
            first = prev is None or not prev.get("bar_time")
            last_bar = (prev or {}).get("bar_time") or 0
            for h in ev.get("history", []):
                live = (not first) and h["t"] > last_bar
                cur = db.run("INSERT OR IGNORE INTO signals(strategy,t,kind,from_state,to_state,price,text,source,created_at) "
                             "VALUES(?,?,?,?,?,?,?,?,?)", (s.id, h["t"], h["kind"], h["from"], h["to"], h["price"], h["text"],
                                                           "live" if live else "history", int(time.time())))
                if live and cur.rowcount:
                    late = time.time() - h["t"] > 8 * 3600
                    txt = ("LATE · " if late else "") + _signal_text(s, h)
                    notify.send("regime" if h["kind"] == "STATE" else "signal", txt, strategy=s.id)
                    db.add_event("info", "signal", f"{s.name}: {h['kind'].lower()} {h['from']} → {h['to']}", h["text"], strategy=s.id)
            db.run("INSERT INTO strategy_state(strategy,computed_at,bar_time,state,label,target,signal_time,ok,error,detail) "
                   "VALUES(?,?,?,?,?,?,?,1,NULL,?) ON CONFLICT(strategy) DO UPDATE SET computed_at=excluded.computed_at, "
                   "bar_time=excluded.bar_time, state=excluded.state, label=excluded.label, target=excluded.target, "
                   "signal_time=excluded.signal_time, ok=1, error=NULL, detail=excluded.detail",
                   (s.id, ev["computed_at"], ev["bar_time"], ev["state"], ev["label"], json.dumps(ev["target"]), ev.get("signal_time"),
                    json.dumps({"checks": ev.get("checks"), "price": ev.get("price"), "next_check": ev.get("next_check"),
                                **(ev.get("detail") or {})})))
        else:
            db.run("INSERT INTO strategy_state(strategy,computed_at,ok,error) VALUES(?,?,0,?) ON CONFLICT(strategy) DO UPDATE SET "
                   "computed_at=excluded.computed_at, ok=0, error=excluded.error", (s.id, ev["computed_at"], ev.get("error")))
        out[s.id] = (s, ev)
    return out


def fresh(s, ev, now) -> bool:
    """Only trade on a signal whose bar is recent enough (a data outage must not trade on old signals)."""
    if not ev.get("ok"):
        return False
    age = now.timestamp() - (ev.get("bar_time") or 0)
    return age <= STALE_S.get(s.family, 3 * 3600) or md.source() == "csv"


# ---------------------------------------------------------------- daily jobs
def _once(key: str, day: str) -> bool:
    done = db.get_state(f"job:{key}")
    if done == day:
        return False
    db.set_state(f"job:{key}", day)
    return True


def daily_jobs(now):
    ny = now.astimezone(NY)
    day = ny.strftime("%Y-%m-%d")
    hh = ny.strftime("%H:%M")
    if mh.is_trading_day(ny.date()) and hh >= "16:40" and _once("report", day):
        queue_reports(now)
    if mh.is_trading_day(ny.date()) and hh >= "17:30" and _once("preview", day):
        from . import preview                               # LINE: orders waiting for the next open
        try:
            preview.send_preview(now)
        except Exception as e:
            log.warning("next-open preview: %s", e)
    htime = db.get_setting("health_time_ny") or "16:45"
    if hh >= htime and _once("health", day):
        from . import health
        try:
            health.run(now)
        except Exception as e:
            log.exception("health")
            db.add_event("error", "health", "Health check crashed", str(e))
    # dip zones: each strategy's underwater percentile, after the close (and once on start when none is stored yet)
    if md.source() != "csv":
        from . import dip
        # missing (none stored, or stored by an older version): try again each hour, because right after a restart a
        # strategy's prices may not be loaded yet and its backtest fails (7 Nov 2026: 3 of 7 metals kept the old numbers)
        if (mh.is_trading_day(ny.date()) and hh >= "16:50" and _once("dip", day)) or (dip.missing() and _once("dip_first", f"{day}-{hh[:2]}")):
            try:
                dip.refresh_all(now)
            except Exception as e:
                log.warning("dip zones: %s", e)
        # Backtest tab extras (range of outcomes, stress test): worked out once a day after the close and saved, in the
        # background (a few minutes) so the tab opens at once; also once on start when none is saved yet
        from . import btview
        if (mh.is_trading_day(ny.date()) and hh >= "17:00" and _once("btwarm", day)) or (btview.missing() and _once("btwarm_first", day)):
            btview.start_warm()
    local = now.astimezone(TZ)
    # Webull login reminders (5, 3, 1 days before the token ends, and when it has ended): checked every 30 minutes
    if _once("tokenwatch", local.strftime("%Y-%m-%d %H:") + str(local.minute // 30)):
        from . import tokenwatch
        try:
            tokenwatch.refresh()          # once a day: the real end date from Webull, so the reminders follow it
            tokenwatch.check()
        except Exception as e:
            log.warning("token reminders: %s", e)
    if local.strftime("%H:%M") >= "03:30" and _once("backup", local.strftime("%Y-%m-%d")):
        try:
            backup()
        except Exception as e:
            db.add_event("error", "server", "Backup failed", str(e))
    # weekly Live report: Saturday from 09:00 Bangkok, after Friday's US close (real prices only)
    wk = local.strftime("%G-%V")
    if (md.source() != "csv" and local.weekday() == 5 and local.strftime("%H:%M") >= "09:00" and db.get_state("job:weekly") != wk
            and time.time() - float(db.get_state("job:weekly_try") or 0) >= 1800):
        from . import weekly
        db.set_state("job:weekly_try", time.time())
        if weekly.job(now, wk):
            db.set_state("job:weekly", wk)
    if _once("prune", local.strftime("%Y-%W")):
        db.prune()
    # expected returns: first / yearly backtest check and the review reminder (real prices only)
    if md.source() != "csv" and _once("expected", local.strftime("%Y-%m-%d")):
        from . import expected
        try:
            expected.daily(now)
        except Exception as e:
            log.warning("expected returns: %s", e)
    # the stored backtest check follows the fee and the strategies' settings (checked every 10 minutes)
    if md.source() != "csv" and _once("expected_fp", local.strftime("%Y-%m-%d %H:") + str(local.minute // 10)):
        from . import expected
        try:
            expected.recheck_if_stale()
        except Exception as e:
            log.warning("expected returns re-check: %s", e)
    # pool alerts (add-money zone, monthly reminder, real vs backtest): every 5 minutes; the backtest behind them is
    # worked out once a day in the background
    if md.source() != "csv" and _once("poolalert", local.strftime("%Y-%m-%d %H:") + str(local.minute // 5)):
        from . import poolalert
        try:
            poolalert.run(now)
        except Exception as e:
            log.warning("pool alerts: %s", e)
    from . import etfwatch                                   # 2x ETF watch: Saturday 09:40 Bangkok, reports only
    try:
        if md.source() != "csv" and etfwatch.due(now):
            etfwatch.start()
    except Exception as e:
        log.warning("etf watch: %s", e)
    # weekly Nasdaq-100 ranking for the momentum baskets, after the Friday close
    if (ny.weekday() == 5 or (ny.weekday() == 4 and hh >= "17:30") or ny.weekday() == 6) and \
            any(s.type == "momentum_basket" for s in S.all_instances()):
        fri = (ny.date() - timedelta(days=(ny.weekday() - 4) % 7)).isoformat()
        if time.time() >= (db.get_state("c27rank_retry_at") or 0) and _once("c27rank", fri):
            threading.Thread(target=_rank_job, daemon=True).start()


def _rank_job():
    from . import basket
    try:
        basket.update_live()
        from . import etf2x
        etf2x.scan_all()                                     # suggest 2x ETFs for this week's largest stocks (never adds)
    except Exception as e:
        log.warning("nasdaq-100 ranking: %s", e)
        db.set_state("job:c27rank", None)                    # try again in an hour
        db.set_state("c27rank_retry_at", int(time.time()) + 3600)
        db.add_event("warn", "data", "Nasdaq-100 ranking failed (retrying in 1 h)", str(e)[:300])


def queue_reports(now):
    for mode in brokers.enabled_modes():
        for s in S.all_instances():
            v = ledger.value(mode, s.id)
            if (v["net_in"] or 0) <= 0 and not v["positions"]:
                continue
            st = db.one("SELECT label FROM strategy_state WHERE strategy=?", (s.id,)) or {}
            since = int((now - timedelta(hours=24)).timestamp())
            fills = db.rows("SELECT side, symbol, SUM(filled_qty) q, SUM(filled_qty*avg_price) v FROM orders WHERE mode=? AND strategy=? "
                            "AND filled_qty>0 AND updated_at>=? GROUP BY side, symbol", (mode, s.id, since))
            hold = ", ".join(f"{brokers.qty_text(round(p['qty'], 4))} {k}" for k, p in v["positions"].items()) or "cash only"
            ret = f"{v['ret'] * 100:+.1f}%" if v["ret"] is not None else "—"
            lines = [f"{s.name} · {brokers.MODE_LABEL[mode]}", f"${v['value']:,.0f} ({ret} on ${v['net_in']:,.0f}) · {st.get('label', '—')}",
                     f"Holds {hold}"]
            try:
                from . import perf
                tp = perf.today_pnl(mode, s.id, v["value"], v["net_in"] or 0)
                if tp:
                    lines.insert(2, f"Today {'+' if tp['pnl'] >= 0 else '−'}${abs(tp['pnl']):,.0f}"
                                    + (f" ({tp['pct'] * 100:+.2f}%)" if tp["pct"] is not None else ""))
            except Exception as e:
                log.warning("today pnl %s: %s", s.id, e)
            if fills:
                lines.append("Trades: " + "; ".join(f"{f['side'].lower()} {brokers.qty_text(round(f['q'], 4))} {f['symbol']}" for f in fills))
            notify.send("report", "\n".join(lines), strategy=s.id)


KEEP_HOURLY_DAYS = 700        # Yahoo keeps ~730 days of hourly bars: older ones could not be downloaded again


def slim_copy(dst_path, no_secrets: bool) -> dict:
    """A copy of the database at dst_path without the prices the bot can download again (daily bars, hourly bars of the
    last ~2 years, the backtests' full histories) and without the 'last downloaded' marks, so a restored copy downloads
    them at once. no_secrets also blanks the Webull keys and LINE token, the password hash, sign-ins and sign-in IPs.
    Returns {'size', 'ok'} (ok = SQLite's quick_check of the copy)."""
    from pathlib import Path
    dst_path = Path(dst_path)
    dst_path.unlink(missing_ok=True)
    src = sqlite3.connect(str(DB_PATH))
    dst = sqlite3.connect(str(dst_path))
    with dst:
        src.backup(dst)
    src.close()
    try:
        cut = int(time.time()) - KEEP_HOURLY_DAYS * 86400
        with dst:
            dst.execute("DELETE FROM bars WHERE NOT (tf='1h' AND t<?)", (cut,))
            dst.execute("DELETE FROM state WHERE k LIKE 'bt_upd:%' OR k LIKE 'data_updated:%'")
            if no_secrets:
                q = ",".join("?" * len(db.SECRET_KEYS))
                dst.execute(f"UPDATE settings SET v='' WHERE k IN ({q})", tuple(db.SECRET_KEYS))
                dst.execute("UPDATE users SET pw_hash=''")
                dst.execute("DELETE FROM sessions")
                dst.execute("DELETE FROM login_attempts")
        dst.execute("VACUUM")
        ok = dst.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    finally:
        dst.close()
    return {"size": dst_path.stat().st_size, "ok": ok}


def backup():
    """Nightly copy on the server (03:30 Bangkok): small (no prices the bot can download again), secrets kept because it
    never leaves the server, checked, the last `backup_keep_days` (7) kept."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    name = BACKUP_DIR / f"bot-{datetime.now(TZ).strftime('%Y-%m-%d')}.db"
    r = slim_copy(name, no_secrets=False)
    keep = int(db.get_setting("backup_keep_days") or 7)
    files = sorted(BACKUP_DIR.glob("bot-*.db"))
    for f in files[:-keep]:
        f.unlink(missing_ok=True)
    if r["ok"]:
        db.add_event("info", "server", "Database backup", f"{name.name} · {r['size'] / 1e6:.1f} MB · checked")
    else:
        db.add_event("error", "server", "Database backup check failed", f"{name.name}: SQLite's check of the copy failed")
        notify.send("health_warning", f"Last night's database backup ({name.name}) failed its check. Settings → Download backup "
                    "makes a new one; if that fails too, the database itself may be damaged.")
    db.set_state("backup_last", {"at": int(time.time()), "name": name.name, "size": r["size"], "ok": r["ok"]})
    _ = shutil
    return name


def backup_download():
    """A fresh, compressed, secret-free copy for you to keep off the server. Returns the .gz path (a temporary file)."""
    import gzip
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="wbbak-"))
    day = datetime.now(TZ).strftime("%Y-%m-%d")
    raw = tmp / f"webull-bot-{day}-no-secrets.db"
    r = slim_copy(raw, no_secrets=True)
    if not r["ok"]:
        raise RuntimeError("The backup copy failed SQLite's check; the database may be damaged.")
    gz = tmp / (raw.name + ".gz")
    with open(raw, "rb") as fi, gzip.open(gz, "wb", compresslevel=6) as fo:
        shutil.copyfileobj(fi, fo, 1 << 20)
    raw.unlink(missing_ok=True)
    db.set_state("backup_downloaded", {"at": int(time.time()), "name": gz.name, "size": gz.stat().st_size})
    db.add_event("info", "server", "Backup downloaded", f"{gz.name} · {gz.stat().st_size / 1e6:.1f} MB · no secrets")
    return gz


def backup_reminder() -> dict | None:
    """Dashboard reminder: no backup downloaded in the last 7 days (or never)."""
    d = db.get_state("backup_downloaded") or {}
    at = d.get("at")
    if at and time.time() - at < 7 * 86400:
        return None
    last = db.get_state("backup_last") or {}
    return {"last": at, "days": int((time.time() - at) // 86400) if at else None, "size": last.get("size")}


# ---------------------------------------------------------------- the tick
def heartbeat():
    now = int(time.time())
    hb = db.get_state("heartbeat") or {}
    last = hb.get("last")
    gaps = [g for g in hb.get("gaps", []) if now - g[0] < 3 * 86400]
    if last and now - last > 600:
        gaps.append([last, now])
    db.set_state("heartbeat", {"last": now, "since": hb.get("since") or now, "gaps": gaps[-50:], "ticks": (hb.get("ticks") or 0) + 1})


def tick(now=None):
    if not _lock.acquire(blocking=False):
        return {"busy": True}
    started = time.time()
    try:
        now = now or md.now_utc()
        heartbeat()
        errors = refresh_data(now)
        evs = evaluate_all(now)
        settings = db.get_settings()
        for mode in brokers.enabled_modes(settings):
            try:
                broker = brokers.get(mode, settings)
            except Exception as e:
                log.warning("broker %s: %s", mode, e)
                continue
            pc = pool.cfg(mode)
            if pc.get("on"):
                try:
                    pool.repair_equity(mode)               # once per pool start: '*' records written without the pool's cash
                    pool.step(mode, evs, now, fresh)      # finished trades give their money back; starting ones get theirs
                    pc = pool.cfg(mode)                    # as the step left it
                except Exception as e:
                    log.exception("pool %s", mode)
                    db.add_event("error", "money", "Strategy pool step failed", str(e)[:300], mode=mode)
            for sid, (s, ev) in evs.items():
                if not fresh(s, ev, now):
                    continue
                if pc.get("on"):
                    ev = {**ev, "target": pool.pool_target(mode, s, ev.get("target") or {}, pc)}
                try:
                    execution.reconcile(mode, s, ev, now, broker, settings)
                except Exception as e:
                    log.exception("reconcile %s %s", mode, sid)
                    db.add_event("error", "orders", f"{s.name}: could not plan orders", str(e), strategy=sid, mode=mode)
        execution.process(now, settings)
        try:
            execution.finish_stops()
        except Exception:
            log.exception("finish stops")
        try:
            notify.sync_auto()                     # LINE follows the money (Automatic)
        except Exception:
            log.exception("line auto")
        try:
            notify.dispatch()
        except Exception as e:
            log.exception("line dispatch")
            db.add_event("error", "line", "LINE dispatcher error", str(e))
        daily_jobs(now)
        db.set_state("last_tick", {"at": int(time.time()), "took": round(time.time() - started, 2), "errors": errors})
        return {"ok": True, "errors": errors}
    finally:
        _lock.release()


def startup():
    """Called once when the app starts."""
    S.load_plugins()
    new = S.seed()
    from . import moneyops
    moneyops.seed_paper()
    for sid in new:
        moneyops.seed_new_paper(sid)
        db.add_event("info", "strategy", f"New default strategy added: {sid}", "Created by the update", strategy=sid)
    _single_stock_rule_from_tests()
    db.run("UPDATE settings SET v='7' WHERE k='backup_keep_days' AND v='30'")      # 23 Nov 2026: 7 days (was 30)
    _note_restart()
    threading.Thread(target=_repair_weekly, daemon=True, name="weekly-repair").start()


def _repair_weekly():
    try:
        from . import weekly
        weekly.repair_stored()
    except Exception:
        log.exception("weekly report repair")


def code_version() -> str | None:
    """The deployed git commit (short), read from the checkout's .git folder; None when there is none."""
    from pathlib import Path
    g = Path(__file__).resolve().parents[1] / ".git"
    try:
        head = (g / "HEAD").read_text().strip()
        if head.startswith("ref:"):
            ref = head.split(None, 1)[1].strip()
            f = g / ref
            if f.exists():
                head = f.read_text().strip()
            else:
                head = next((ln.split()[0] for ln in (g / "packed-refs").read_text().splitlines()
                             if ln.strip().endswith(" " + ref)), "")
        return head[:7] or None
    except Exception:
        return None


def mark_stop():
    """Called on a normal shutdown (deploy, systemctl restart, server reboot): the next start knows it was planned."""
    try:
        db.set_state("run_stop", {"at": int(time.time()), "version": code_version()})
    except Exception:
        log.exception("could not record the shutdown")


def _note_restart():
    """Logs every start; LINE only when the last run did not shut down normally (crash, out of memory, power loss).
    A deploy (new version) or a normal restart is written to Logs only."""
    now, ver = int(time.time()), code_version()
    prev, stop = db.get_state("run_start"), db.get_state("run_stop")
    src = f"data source: {md.source()}"
    if not prev:                                            # first start with this check: nothing to compare with yet
        db.add_event("info", "server", "Bot started", f"version {ver or '?'} · {src}")
    elif stop and stop.get("at", 0) >= prev.get("at", 0):
        if ver and prev.get("version") and ver != prev["version"]:
            db.add_event("info", "server", "Bot started", f"Bot updated {prev['version']} → {ver} · {src}")
        else:
            db.add_event("info", "server", "Bot started", f"Bot restarted (shut down normally) · version {ver or '?'} · {src}")
    else:
        tick = (db.get_state("last_tick") or {}).get("at") or 0
        seen = max(int(tick), int(prev.get("at", 0)))
        hm = lambda t: datetime.fromtimestamp(t, notify.TZ).strftime("%H:%M")
        mins = max(0, round((now - seen) / 60))
        off = f"{mins} min" if mins < 120 else f"{mins / 60:.1f} hours"
        day = "" if datetime.fromtimestamp(seen, notify.TZ).date() == datetime.fromtimestamp(now, notify.TZ).date() \
            else datetime.fromtimestamp(seen, notify.TZ).strftime(" %a %d %b")
        db.add_event("info", "server", "Bot started", f"after an unexpected stop · version {ver or '?'} · {src}")
        db.add_event("warn", "server", "Bot restarted unexpectedly",
                     f"No normal shutdown was recorded. Last seen running{day} {hm(seen)}, back {hm(now)} (off {off}).")
        notify.send("restart", "⚠️ Bot restarted unexpectedly\n"
                    "It didn't shut down normally (a crash, out of memory or the server lost power).\n"
                    f"Last seen running{day} {hm(seen)} · back {hm(now)} (off {off})\n"
                    "Plans and orders carry on from where they were; Health check flags anything missed. Details: Logs.")
    db.set_state("run_start", {"at": now, "version": ver})


def _single_stock_rule_from_tests():
    """A Test trade refused with Webull's single-stock leveraged-ETF rule (before this version treated it as one ETF only):
    apply the account rule now, so no strategy keeps trying those ETFs."""
    try:
        like = f"%{brokers.SINGLE_STOCK_LEV_CODE}%"
        rows = db.rows("SELECT mode, symbol, error, result FROM test_trades WHERE code=? OR error LIKE ? OR result LIKE ? ORDER BY id",
                       (brokers.SINGLE_STOCK_LEV_CODE, like, like))
    except Exception:
        return
    for r in rows:
        if not execution.single_stock_refused(r["mode"]):
            execution.block_symbol(r["mode"], r["symbol"], brokers.SINGLE_STOCK_LEV_CODE,
                                   r["result"] or r["error"] or brokers.SINGLE_STOCK_LEV_CODE)
