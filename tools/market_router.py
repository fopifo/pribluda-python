# -*- coding: utf-8 -*-
"""
tools/market_router.py — лёгкий единый роутер рыночных данных (кэш хвоста файлов без фризов).
Берёт данные строго из активного источника (tbank или bridge), не смешивая потоки.
"""
import json
from collections import deque
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
MSK = ZoneInfo("Europe/Moscow")
_SPEC_CACHE = None

# Кэш чтения файлов: {filepath: {"offset": int, "ticks": {sym: deque}, "books": {sym: dict}}}
_FILE_CACHE = {}

def get_active_source():
    try:
        from connectors.tbank.bridge_controller import get_active_source as _gas
        return _gas()
    except Exception:
        try:
            p = BASE / "detector_settings.json"
            return json.loads(p.read_text(encoding="utf-8")).get("active_source", "bridge")
        except Exception:
            return "bridge"

def get_spec(symbol):
    global _SPEC_CACHE
    if _SPEC_CACHE is None:
        fp = DATA / "instruments_spec.json"
        if fp.exists():
            try:
                _SPEC_CACHE = json.loads(fp.read_text(encoding="utf-8")).get("instruments") or {}
            except Exception:
                _SPEC_CACHE = {}
        else:
            _SPEC_CACHE = {}
    return _SPEC_CACHE.get((symbol or "").upper(), {
        "kind": "stock", "lot_size": 1, "min_step": 0.01,
        "step_price": 0.01, "rub_per_point": 1.0, "initial_margin": 0.0,
    })

def _today_str():
    return datetime.now(MSK).strftime("%Y-%m-%d")

def _trades_files(source=None):
    src = source or get_active_source()
    prefix = "tbank_trades" if src == "tbank" else "pbsdk_trades"
    today_fp = DATA / f"{prefix}_{_today_str()}.jsonl"
    files = sorted(DATA.glob(f"{prefix}_*.jsonl"))
    if today_fp.exists():
        others = [f for f in files if f != today_fp]
        return [today_fp] + others[-1:]
    return files[-2:]

def _orderbook_file(source=None):
    src = source or get_active_source()
    prefix = "tbank_orderbook" if src == "tbank" else "orderbook"
    today_fp = DATA / f"{prefix}_{_today_str()}.jsonl"
    if today_fp.exists():
        return today_fp
    files = sorted(DATA.glob(f"{prefix}_*.jsonl"))
    return files[-1] if files else today_fp

def _sync_file(fp, is_book=False):
    key = str(fp)
    if not fp.exists():
        return None
    try:
        size = fp.stat().st_size
    except Exception:
        return None

    st = _FILE_CACHE.get(key)
    if st is None or size < st["offset"]:
        # При первом чтении берём только последние 256 КБ файла, чтобы не грузить ОЗУ и диск
        start_pos = max(0, size - 262144)
        st = {"offset": start_pos, "ticks": {}, "books": {}}
        _FILE_CACHE[key] = st

    if size == st["offset"]:
        return st

    try:
        with open(fp, "rb") as fh:
            fh.seek(st["offset"])
            chunk = fh.read()
            st["offset"] = fh.tell()
    except Exception:
        return st

    text = chunk.decode("utf-8", errors="ignore")
    for line in text.splitlines():
        if not line or "{" not in line:
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        sym = (d.get("symbol") or "").upper()
        if not sym:
            continue
        if is_book:
            st["books"][sym] = d
            bb, ba = float(d.get("best_bid") or 0), float(d.get("best_ask") or 0)
            if bb > 0 and ba > 0:
                bdq = st.setdefault("book_ticks", {}).get(sym)
                if bdq is None:
                    bdq = deque(maxlen=400)
                    st["book_ticks"][sym] = bdq
                bdq.append({"symbol": sym, "price": round((bb + ba) / 2.0, 6), "timestamp": int(d.get("timestamp") or 0)})
        else:
            dq = st["ticks"].get(sym)
            if dq is None:
                dq = deque(maxlen=400)
                st["ticks"][sym] = dq
            dq.append(d)
    return st

def get_recent_ticks(symbol, limit=300, max_lines=6000):
    sym = (symbol or "").upper()
    if not sym:
        return []
    for fp in _trades_files():
        st = _sync_file(fp, is_book=False)
        if st and sym in st["ticks"] and st["ticks"][sym]:
            return list(st["ticks"][sym])[-limit:]
    ob_fp = _orderbook_file()
    st_ob = _sync_file(ob_fp, is_book=True)
    if st_ob and sym in (st_ob.get("book_ticks") or {}) and st_ob["book_ticks"][sym]:
        return list(st_ob["book_ticks"][sym])[-limit:]
    return []

def get_last_price(symbol):
    ob = get_orderbook(symbol)
    if ob and ob.get("best_bid") and ob.get("best_ask"):
        bb, ba = float(ob["best_bid"]), float(ob["best_ask"])
        if bb > 0 and ba > 0:
            return round((bb + ba) / 2.0, 6)
    ticks = get_recent_ticks(symbol, limit=1)
    if ticks:
        try:
            v = float(ticks[-1].get("price") or 0)
            if v > 0:
                return v
        except (TypeError, ValueError):
            pass
    return None

def get_orderbook(symbol, max_lines=3000):
    sym = (symbol or "").upper()
    fp = _orderbook_file()
    st = _sync_file(fp, is_book=True)
    if st and sym in st["books"]:
        return st["books"][sym]
    return None

def get_best_prices(symbol):
    sym = (symbol or "").upper()
    src = get_active_source()
    spec = get_spec(sym)
    ob = get_orderbook(sym)
    if ob and ob.get("best_bid") and ob.get("best_ask"):
        return {
            "symbol": sym, "source": src, "has_book": True,
            "best_bid": float(ob["best_bid"]), "best_ask": float(ob["best_ask"]),
            "bids": ob.get("bids") or [], "asks": ob.get("asks") or [],
            "timestamp": ob.get("timestamp", 0), "spec": spec,
        }
    lp = get_last_price(sym)
    step = float(spec.get("min_step") or 0.01)
    if lp and lp > 0:
        return {
            "symbol": sym, "source": src, "has_book": False,
            "best_bid": lp, "best_ask": round(lp + step, 6),
            "bids": [[lp, 1]], "asks": [[round(lp + step, 6), 1]],
            "timestamp": 0, "spec": spec,
        }
    return None
