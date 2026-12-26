# -*- coding: utf-8 -*-
"""
tools/detector_interval.py — обёртка над detectors/interval_robot.py (v13.7).

Читает data/pbsdk_trades_YYYY-MM-DD.jsonl (tail в live, или --file для реплея),
кормит IntervalRobotDetector по каждому активному тикеру из ticker_settings.json,
собирает активные кластеры (get_active_snapshot), делает дедупликацию 1-к-1
против data/entities_live.json (baseline) и пишет:
  - data/entities_live_interval.json  (уникальные, поле "detector": "interval")
  - data/challenger_matches.jsonl     (лог совпадений с baseline)

Проверка без моста:
  python tools/detector_interval.py --file data/pbsdk_trades_2026-12-11.jsonl --once --max-lines 50000 --no-dedup --out output/entities_live_interval_test.json
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from core.config import get_detector_configs
from core.ticker_settings import load_settings
from detectors.interval_robot import IntervalRobotDetector

DATA = BASE / "data"
SETTINGS_FILE = BASE / "detector_settings.json"
MSK = ZoneInfo("Europe/Moscow")

QTY_ABS_MIN = 1.0
QTY_REL = 0.15
INT_REL = 0.20
MAX_ROWS = 200


def now_ms():
    return int(time.time() * 1000)


def _get_active_source():
    if not SETTINGS_FILE.exists():
        return "bridge"
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8")).get("active_source", "bridge")
    except Exception:
        return "bridge"


def today_str():
    return datetime.now(MSK).strftime("%Y-%m-%d")


def _compatible(q1, q2, i1, i2):
    mq = max(q1, q2, 1.0)
    if abs(q1 - q2) > max(QTY_ABS_MIN, QTY_REL * mq):
        return False
    mi = max(i1, i2, 0.01)
    if abs(i1 - i2) > INT_REL * mi:
        return False
    return True


def _distance(q1, q2, i1, i2):
    mq = max(q1, q2, 1.0)
    mi = max(i1, i2, 0.01)
    return abs(q1 - q2) / mq + abs(i1 - i2) / mi


def dedup(challenger, baseline):
    pairs = []
    for ci, ch in enumerate(challenger):
        ch_sym = ch.get("symbol")
        ch_side = ch.get("side")
        ch_q = float(ch.get("qty") or 0)
        ch_i = float(ch.get("interval") or 0)
        for bi, bl in enumerate(baseline):
            if bl.get("symbol") != ch_sym or bl.get("side") != ch_side:
                continue
            bl_q = float(bl.get("qty") or 0)
            bl_i = float(bl.get("interval") or 0)
            if not _compatible(ch_q, bl_q, ch_i, bl_i):
                continue
            pairs.append((_distance(ch_q, bl_q, ch_i, bl_i), ci, bi))
    pairs.sort()
    used_c, used_b = set(), set()
    matches = []
    for dist, ci, bi in pairs:
        if ci in used_c or bi in used_b:
            continue
        used_c.add(ci)
        used_b.add(bi)
        matches.append({
            "c_idx": ci, "b_idx": bi, "dist": round(dist, 4),
            "symbol": challenger[ci].get("symbol"),
            "side": challenger[ci].get("side"),
            "c_qty": challenger[ci].get("qty"),
            "b_qty": baseline[bi].get("qty"),
            "c_iv": challenger[ci].get("interval"),
            "b_iv": baseline[bi].get("interval"),
        })
    unique = [c for i, c in enumerate(challenger) if i not in used_c]
    return unique, matches


GRACE_PERIOD_SEC = 5.0
MAX_WAIT_TIME_SEC = 300.0


def _calc_wait_debt(row, last_prices, now_sec):
    """(waiting_price, debt_lots) по логике aggregator'а."""
    if not last_prices:
        return False, 0
    sym = row.get("symbol")
    cur_p = last_prices.get(sym)
    if cur_p is None or cur_p <= 0:
        return False, 0
    side = row.get("side")
    price_last = row.get("price_last")
    if price_last is None:
        return False, 0
    try:
        cur_p = float(cur_p)
        price_last = float(price_last)
    except (TypeError, ValueError):
        return False, 0
    end_ts = row.get("end_ts")
    interval = row.get("interval")
    if not end_ts or not interval or interval <= 0:
        return False, 0
    elapsed = now_sec - float(end_ts)
    if elapsed <= 0:
        return False, 0
    overdue = elapsed > (float(interval) + GRACE_PERIOD_SEC)
    if not overdue:
        return False, 0
    if side == "buy":
        out_of_range = cur_p > price_last
    elif side == "sell":
        out_of_range = cur_p < price_last
    else:
        return False, 0
    if not out_of_range or elapsed > MAX_WAIT_TIME_SEC:
        return False, 0
    qv = row.get("qty_variants") or []
    try:
        qty = float(qv[0]) if qv else 0.0
    except (TypeError, ValueError):
        qty = 0.0
    missed = max(1, int(elapsed // float(interval)))
    return True, missed * qty


def row_to_cluster(row, waiting_price=False, debt_lots=0):
    qv = [float(x) for x in (row.get("qty_variants") or [])]
    qty = qv[0] if qv else 0.0
    min_q = min(qv) if qv else qty
    max_q = max(qv) if qv else qty
    p_first = row.get("price_first")
    p_last = row.get("price_last")
    prices = [p for p in (p_first, p_last) if p is not None]
    last_price = p_last if p_last is not None else (p_first or 0.0)
    min_price = min(prices) if prices else last_price
    max_price = max(prices) if prices else last_price
    return {
        "bot_id": "%s_%s_%d" % (row.get("symbol"), row.get("side"), int(row.get("start_ts") or 0)),
        "symbol": row.get("symbol"),
        "side": row.get("side"),
        "qty": qty,
        "min_qty": min_q,
        "max_qty": max_q,
        "interval": round(float(row.get("interval") or 0), 2),
        "count": int(row.get("repeats") or 0),
        "last_time": row.get("end_ts") or 0,
        "last_price": last_price,
        "min_price": min_price,
        "max_price": max_price,
        "waiting_price": bool(waiting_price),
        "debt_lots": int(round(debt_lots)),
        "ms_str": row.get("ms_str", "—"),
        "detector": "interval",
        "regularity": row.get("regularity"),
        "jitter_ms": row.get("jitter_ms"),
    }


def build_detectors(settings):
    dets = {}
    for sym, ov in settings.items():
        try:
            min_q = int(ov.get("min_qty", 1) or 1)
        except (TypeError, ValueError):
            min_q = 1
        configs = get_detector_configs(sym, min_q, ov)
        dl = [IntervalRobotDetector(sym, c) for c in configs]
        for d in dl:
            d._history_path = DATA / 'challenger_history.jsonl'
        dets[sym] = dl
    return dets


def feed_trade(dets, tr, last_prices=None):
    sym = tr.get("symbol")
    if not sym or sym not in dets:
        return
    if last_prices is not None:
        try:
            _p = float(tr.get("price") or 0)
            if _p > 0:
                last_prices[sym] = _p
        except (TypeError, ValueError):
            pass
    side = (tr.get("side") or "").lower()
    if side not in ("buy", "sell"):
        return
    try:
        trade = {
            "qty": tr.get("qty"),
            "side": side,
            "timestamp": int(tr.get("timestamp") or 0),
            "price": float(tr.get("price") or 0),
        }
    except (TypeError, ValueError):
        return
    if trade["timestamp"] <= 0 or trade["qty"] is None:
        return
    for d in dets[sym]:
        try:
            d.on_trade(trade)
        except Exception:
            pass


def _push_trade(dets, pending, tr, merge_ms, last_prices=None):
    sym = tr.get("symbol")
    if not sym or sym not in dets:
        return
    if last_prices is not None:
        try:
            _p = float(tr.get("price") or 0)
            if _p > 0:
                last_prices[sym] = _p
        except (TypeError, ValueError):
            pass
    side = (tr.get("side") or "").lower()
    if side not in ("buy", "sell"):
        return
    try:
        ts = int(tr.get("timestamp") or 0)
        qty = float(tr.get("qty") or 0)
        price = float(tr.get("price") or 0)
    except (TypeError, ValueError):
        return
    if ts <= 0 or qty <= 0:
        return
    if merge_ms <= 0:
        feed_trade(dets, tr, last_prices)
        return
    prev = pending.get(sym)
    if prev is not None and prev["side"] == side and (ts - prev["timestamp"]) <= merge_ms:
        prev["qty"] += qty
        prev["timestamp"] = ts
        prev["price"] = price
        return
    if prev is not None:
        feed_trade(dets, prev, last_prices)
    pending[sym] = {"symbol": sym, "side": side, "qty": qty, "timestamp": ts, "price": price}


def _flush_pending(dets, pending, sym):
    tr = pending.pop(sym, None)
    if tr is not None:
        feed_trade(dets, tr)


def _flush_all_pending(dets, pending):
    for sym in list(pending.keys()):
        _flush_pending(dets, pending, sym)


def _flush_stale_pending(dets, pending, max_age_ms, now_ms_val):
    for sym in list(pending.keys()):
        tr = pending.get(sym)
        if tr is None:
            continue
        if now_ms_val - tr["timestamp"] > max_age_ms:
            _flush_pending(dets, pending, sym)


def collect_snapshot(dets, now_sec, last_prices=None):
    rows = []
    for sym, dlist in dets.items():
        for d in dlist:
            try:
                d.check_overdue(now_sec)
            except Exception:
                pass
            try:
                snap = d.get_active_snapshot(now_sec)
            except Exception:
                snap = []
            for row in snap:
                wp, dl = _calc_wait_debt(row, last_prices, now_sec)
                rows.append(row_to_cluster(row, wp, dl))
    rows.sort(key=lambda c: (c.get("count") or 0,
                             (c.get("qty") or 0) * 60.0 / max(c.get("interval") or 1.0, 0.1)),
              reverse=True)
    return rows[:MAX_ROWS]


def load_baseline(path):
    if not path or not Path(path).exists():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            j = json.load(f)
        return j.get("clusters") or []
    except Exception:
        return []


def write_json(path, obj):
    tmp = str(path) + ".tmp"
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError as e:
        print("[detector_interval] write error %s: %s" % (path, e))


def append_matches(path, matches):
    if not matches:
        return
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Ротация: если файл > 50000 строк, оставить последние 25000
        MAX_LINES = 50000
        KEEP_LINES = 25000
        p = Path(path)
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                if len(lines) > MAX_LINES:
                    lines = lines[-KEEP_LINES:]
                    with open(p, "w", encoding="utf-8") as f:
                        f.writelines(lines)
            except OSError:
                pass
        with open(path, "a", encoding="utf-8") as f:
            for m in matches:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=None)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--max-lines", type=int, default=0)
    ap.add_argument("--out", default=None)
    ap.add_argument("--matches", default=None)
    ap.add_argument("--no-dedup", action="store_true")
    ap.add_argument("--baseline", default=str(DATA / "entities_live.json"))
    ap.add_argument("--symbols", default=None)
    ap.add_argument("--from-start", action="store_true")
    ap.add_argument("--merge-ms", type=int, default=60, help="склейка дробных сделок, мс (0=выкл)")
    args = ap.parse_args()

    settings = load_settings()
    if args.symbols:
        wanted = {s.strip().upper() for s in args.symbols.split(",") if s.strip()}
        settings = {k: v for k, v in settings.items() if k.upper() in wanted}
    if not settings:
        print("[detector_interval] no active tickers")
        return 1
    dets = build_detectors(settings)
    print("[detector_interval] detectors: %d symbols" % len(dets))

    out_path = Path(args.out) if args.out else (DATA / "entities_live_interval.json")
    matches_path = Path(args.matches) if args.matches else (DATA / "challenger_matches.jsonl")
    baseline = [] if args.no_dedup else load_baseline(args.baseline)

    if args.file:
        src = Path(args.file)
        if not src.exists():
            print("[detector_interval] file not found: %s" % src)
            return 1
        last_ts = 0
        n = 0
        pending = {}
        last_prices = {}
        with open(src, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    tr = json.loads(line)
                except Exception:
                    continue
                _push_trade(dets, pending, tr, args.merge_ms, last_prices)
                try:
                    last_ts = max(last_ts, int(tr.get("timestamp") or 0))
                except (TypeError, ValueError):
                    pass
                n += 1
                if args.max_lines and n >= args.max_lines:
                    break
        _flush_all_pending(dets, pending)
        now_sec = last_ts / 1000.0 if last_ts else time.time()
        rows = collect_snapshot(dets, now_sec, last_prices)
        if baseline:
            unique, matches = dedup(rows, baseline)
        else:
            unique, matches = rows, []
        write_json(out_path, {"updated_ms": now_ms(), "clusters": unique})
        if matches:
            append_matches(matches_path, matches)
        print("[detector_interval] replay done: trades=%d clusters=%d unique=%d matches=%d"
              % (n, len(rows), len(unique), len(matches)))
        print("[detector_interval] out: %s" % out_path)
        return 0

    source = _get_active_source()
    prefix = "tbank_trades" if source == "tbank" else "pbsdk_trades"
    src = DATA / ("%s_%s.jsonl" % (prefix, today_str()))
    print("[detector_interval] live mode, source=%s, waiting for %s" % (source, src.name))
    fh = None
    last_write = 0.0
    pending = {}
    last_prices = {}
    try:
        while True:
            try:
                if fh is None:
                    if src.exists():
                        fh = open(src, "r", encoding="utf-8", errors="ignore")
                        if not args.from_start:
                            fh.seek(0, 2)
                        print("[detector_interval] opened %s" % src.name)
                    else:
                        time.sleep(0.5)
                        continue
                while True:
                    line = fh.readline()
                    if not line:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        tr = json.loads(line)
                    except Exception:
                        continue
                    _push_trade(dets, pending, tr, args.merge_ms, last_prices)
                now = time.time()
                if pending:
                    _flush_stale_pending(dets, pending, args.merge_ms + 50, int(now * 1000))
                if now - last_write >= 0.5:
                    rows = collect_snapshot(dets, now, last_prices)
                    if baseline:
                        unique, matches = dedup(rows, baseline)
                    else:
                        unique, matches = rows, []
                    write_json(out_path, {"updated_ms": now_ms(), "clusters": unique})
                    if matches:
                        append_matches(matches_path, matches)
                    last_write = now
                time.sleep(0.1)
            except KeyboardInterrupt:
                break
            except Exception as e:
                print("[detector_interval] error: %s" % e)
                time.sleep(1)
    finally:
        try:
            _flush_all_pending(dets, pending)
        except Exception:
            pass
        try:
            if fh:
                fh.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())