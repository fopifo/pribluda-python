# -*- coding: utf-8 -*-
"""
tools/paper_matcher.py — честный стаканно-тиковый матчер и проверка обеспечения (ГО / плечи).
"""
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from tools import market_router as mr

MSK = ZoneInfo("Europe/Moscow")

def _now_iso():
    return datetime.now(MSK).isoformat(timespec="seconds")

def get_rub_per_point(symbol, fallback=1.0):
    spec = mr.get_spec(symbol)
    v = float(spec.get("rub_per_point") or 0)
    return v if v > 0 else float(fallback)

def calc_required_margin(symbol, qty, price, account):
    spec = mr.get_spec(symbol)
    q = abs(int(qty))
    px = float(price or spec.get("ref_price") or 0)
    kind = spec.get("kind", "stock")
    lev_map = account.get("leverage") or {"stocks": 25, "futures": 5, "currency": 40}
    max_pos_map = account.get("max_position") or {"stocks": 500000000, "futures": 100000000, "currency": 800000000}

    if kind == "futures":
        im = float(spec.get("initial_margin") or 0)
        notional = px * get_rub_per_point(symbol) * q
        max_lim = float(max_pos_map.get("futures", 100000000))
        if notional > max_lim:
            return None, f"Превышен лимит позиции фьючерса ({notional:.0f} > {max_lim:.0f} ₽)"
        if im > 0:
            return round(im * q, 2), None
        lev = max(1.0, float(lev_map.get("futures", 5)))
        return round(notional / lev, 2), None

    lot = max(1, int(spec.get("lot_size") or 1))
    notional = px * lot * q
    max_lim = float(max_pos_map.get("stocks", 500000000))
    if notional > max_lim:
        return None, f"Превышен лимит позиции акций ({notional:.0f} > {max_lim:.0f} ₽)"
    lev = max(1.0, float(lev_map.get("stocks", 25)))
    return round(notional / lev, 2), None

def used_margin_for_account(account, robots, open_orders):
    used = 0.0
    for r in robots:
        if r.get("account_id") != account.get("id"):
            continue
        pos = r.get("position") or {}
        if pos.get("qty"):
            m, _ = calc_required_margin(r.get("ticker"), pos["qty"], pos.get("entry_price"), account)
            used += float(m or 0)
        for leg_sym, leg in (r.get("legs") or {}).items():
            if leg.get("qty"):
                m, _ = calc_required_margin(leg_sym, leg["qty"], leg.get("entry_price"), account)
                used += float(m or 0)
    for od in open_orders:
        if od.get("account_id") == account.get("id") and od.get("status") == "open":
            m, _ = calc_required_margin(od.get("symbol"), od.get("qty"), od.get("price"), account)
            used += float(m or 0)
    return round(used, 2)

def fill_market_order(symbol, side, qty):
    """Исполняет рыночную заявку по уровням стакана с реальным проскальзыванием."""
    q_need = abs(int(qty))
    if q_need <= 0:
        return None, "Объём заявки <= 0"
    bp = mr.get_best_prices(symbol)
    if not bp:
        return None, f"Нет котировок по {symbol} (источник {mr.get_active_source()} молчит)"

    levels = bp["asks"] if side.lower() == "buy" else bp["bids"]
    if not levels:
        px = bp["best_ask"] if side.lower() == "buy" else bp["best_bid"]
        return {"avg_price": px, "filled_qty": q_need, "has_book": bp["has_book"], "slippage": 0.0}, None

    if not bp["has_book"]:
        px = float(levels[0][0])
        return {"avg_price": px, "filled_qty": q_need, "has_book": False, "slippage": 0.0}, None

    rem = q_need
    cost = 0.0
    best_px = float(levels[0][0])
    for lvl_px, lvl_vol in levels:
        take = min(rem, int(lvl_vol))
        cost += float(lvl_px) * take
        rem -= take
        if rem <= 0:
            break
    if rem > 0:
        last_lvl = float(levels[-1][0])
        cost += last_lvl * rem
    avg_px = round(cost / q_need, 6)
    slip = abs(avg_px - best_px)
    return {"avg_price": avg_px, "filled_qty": q_need, "has_book": True, "slippage": round(slip, 6)}, None
def create_limit_order(account_id, robot_id, symbol, side, qty, limit_price, reason="limit"):
    """Создаёт виртуальную лимитную заявку, которая ждёт исполнения по ленте тиков/стакану."""
    ticks = mr.get_recent_ticks(symbol, limit=1, max_lines=2000)
    last_ts = int(ticks[-1].get("timestamp") or 0) if ticks else 0
    return {
        "id": "ord_" + uuid.uuid4().hex[:8],
        "account_id": account_id,
        "robot_id": robot_id,
        "symbol": symbol.upper(),
        "side": side.lower(),
        "qty": abs(int(qty)),
        "price": float(limit_price),
        "status": "open",
        "reason": reason,
        "created_at": _now_iso(),
        "since_ts": last_ts,
    }

def check_limit_order_fill(order):
    """Проверяет по ленте тиков и лучшему краю стакана, могла ли лимитная заявка исполниться."""
    if order.get("status") != "open":
        return None
    sym = order.get("symbol")
    side = (order.get("side") or "buy").lower()
    lim_px = float(order.get("price") or 0)
    since_ts = int(order.get("since_ts") or 0)
    if lim_px <= 0:
        return None

    # 1. Проверяем свежие тики ленты после момента выставления заявки
    ticks = mr.get_recent_ticks(sym, limit=200, max_lines=4000)
    for t in ticks:
        ts = int(t.get("timestamp") or 0)
        if ts <= since_ts:
            continue
        px = float(t.get("price") or 0)
        if px <= 0:
            continue
        if side == "buy" and px <= lim_px:
            return {"fill_price": lim_px, "trigger": f"tick {px} <= {lim_px}", "ts": ts}
        if side == "sell" and px >= lim_px:
            return {"fill_price": lim_px, "trigger": f"tick {px} >= {lim_px}", "ts": ts}

    # 2. Проверяем, не перешагнул ли встречный край стакана нашу лимитку
    bp = mr.get_best_prices(sym)
    if bp and bp.get("has_book"):
        if side == "buy" and float(bp["best_ask"]) <= lim_px:
            return {"fill_price": lim_px, "trigger": f"best_ask {bp['best_ask']} <= {lim_px}", "ts": bp.get("timestamp", 0)}
        if side == "sell" and float(bp["best_bid"]) >= lim_px:
            return {"fill_price": lim_px, "trigger": f"best_bid {bp['best_bid']} >= {lim_px}", "ts": bp.get("timestamp", 0)}

    return None
