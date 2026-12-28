# -*- coding: utf-8 -*-
"""
tools/funding_grid_runner.py — сеточный пипсовщик в шорт по CNYRUBF под положительный фандинг.
Запоминает цену каждого проданного лота, откупает при снижении на tp_pts,
удерживает и постепенно наращивает ночующее ядро (1 -> 2 -> 3 лота) из накопленной прибыли.
"""
import json
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from tools import market_router as mr
from tools import paper_engine as pe
from tools import paper_matcher as pm

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
MSK = ZoneInfo("Europe/Moscow")

def _now_iso():
    return datetime.now(MSK).isoformat(timespec="seconds")

def _sync_robot_summary(robot):
    lots = robot.get("grid_lots") or []
    if not lots:
        robot["position"] = None
        return
    tot_q = sum(int(x.get("qty") or 1) for x in lots)
    avg_px = sum(float(x.get("entry_price") or 0) * int(x.get("qty") or 1) for x in lots) / max(tot_q, 1)
    robot["position"] = {
        "qty": tot_q,
        "side": "sell",
        "entry_price": round(avg_px, 6),
        "opened_at": lots[0].get("opened_at") or _now_iso(),
        "order_type": "taker",
    }

def _calc_target_core(robot):
    p = robot.get("params") or {}
    base_core = max(0, int(p.get("base_core_lots") or 1))
    max_core = max(base_core, int(p.get("max_core_lots") or 5))
    profit_per_core = float(p.get("profit_per_core_rub") or 150.0)
    realized = float(robot.get("realized_pnl") or 0.0)
    bonus = int(realized // profit_per_core) if (profit_per_core > 0 and realized > 0) else 0
    return min(max_core, base_core + bonus)

def _check_positive_funding(symbol):
    fp = DATA / "funding_history.json"
    if not fp.exists():
        return True
    try:
        j = json.loads(fp.read_text(encoding="utf-8"))
        rec = j.get(symbol.upper()) or j.get("last") or {}
        if isinstance(rec, dict) and "rate" in rec:
            return float(rec["rate"]) >= 0.0
    except Exception:
        pass
    return True
def _sell_one_grid_lot(s, robot, sym, px, reason):
    acc = next((a for a in s.get("accounts") or [] if a.get("id") == robot.get("account_id")), None)
    if not acc or acc.get("status") != "active":
        return False
    req_m, err = pm.calc_required_margin(sym, 1, px, acc)
    if err:
        return False
    eq_info = pe.account_equity(acc["id"]) or {"equity": float(acc.get("capital") or 0)}
    used_m = pm.used_margin_for_account(acc, s.get("robots") or [], s.get("open_orders") or [])
    if req_m > (float(eq_info.get("equity") or 0) - used_m):
        return False

    lots = robot.setdefault("grid_lots", [])
    lots.append({
        "id": uuid.uuid4().hex[:6],
        "qty": 1,
        "entry_price": float(px),
        "opened_at": _now_iso(),
    })
    _sync_robot_summary(robot)
    robot["updated_at"] = _now_iso()
    pe.save_settings(s)
    pe.write_event(acc["id"], robot.get("id"), "grid_sell",
                   f"{sym} SELL 1 @ {px} (всего {len(lots)} лотов, {reason})")
    return True

def _buyback_grid_lot(s, robot, sym, lot_idx, exit_px, reason):
    lots = robot.get("grid_lots") or []
    if lot_idx < 0 or lot_idx >= len(lots):
        return False
    lot = lots.pop(lot_idx)
    entry = float(lot.get("entry_price") or 0)
    mult = pm.get_rub_per_point(sym, fallback=1000.0)
    gross = (entry - float(exit_px)) * 1 * mult
    comm = pe.commission_per_lot(sym, "taker") * 2
    net = gross - comm

    robot["realized_pnl"] = float(robot.get("realized_pnl") or 0.0) + net
    robot["trade_count"] = int(robot.get("trade_count") or 0) + 1
    _sync_robot_summary(robot)
    robot["updated_at"] = _now_iso()
    pe.save_settings(s)

    pe._write_jsonl("trades.jsonl", {
        "closed_at": _now_iso(), "account_id": robot.get("account_id"),
        "robot_id": robot.get("id"), "symbol": sym, "side": "sell",
        "qty": 1, "entry_price": entry, "exit_price": float(exit_px),
        "gross": round(gross, 2), "commission": round(comm, 2),
        "net": round(net, 2), "reason": reason,
        "opened_at": lot.get("opened_at"),
    })
    pe.write_event(robot.get("account_id"), robot.get("id"), "grid_tp",
                   f"{sym} откуп 1 {entry}->{exit_px} net={net:+.2f} ₽ (осталось {len(lots)} лотов)")
    return True

def step_all_funding_grids():
    """Проход по всем запущенным пипсовщикам под фандинг (CNYRUBF и др.)."""
    s = pe.load_settings()
    for r in s.get("robots") or []:
        if r.get("strategy") != "funding_grid" or r.get("status") != "running" or r.get("manual_hold"):
            continue
        sym = (r.get("ticker") or "CNYRUBF").upper()
        bp = mr.get_best_prices(sym)
        if not bp:
            continue
        spec = bp.get("spec") or mr.get_spec(sym)
        min_step = max(float(spec.get("min_step") or 0.001), 1e-9)

        p = r.get("params") or {}
        step_pts = max(1, int(p.get("step_pts") or 10))
        tp_pts = max(1, int(p.get("tp_pts") or 10))
        max_lots = max(1, int(p.get("max_lots") or 10))
        step_dist = step_pts * min_step
        tp_dist = tp_pts * min_step

        bid_px = float(bp.get("best_bid") or 0)
        ask_px = float(bp.get("best_ask") or 0)
        if bid_px <= 0 or ask_px <= 0:
            continue

        lots = r.get("grid_lots") or []
        core_keep = _calc_target_core(r)

        # 1. Если позиция пустая или ниже целевого ядра — набираем базовое ядро по bid
        if len(lots) == 0:
            _sell_one_grid_lot(s, r, sym, bid_px, "init_core")
            continue

        # 2. Если цена пошла вверх от самой высокой продажи на step_pts и не достигли max_lots (10) -> продаём ещё 1
        highest_sell = max(float(x.get("entry_price") or 0) for x in lots)
        if len(lots) < max_lots and bid_px >= round(highest_sell + step_dist - 1e-9, 8):
            _sell_one_grid_lot(s, r, sym, bid_px, f"step_up+{step_pts}")
            continue

        # 3. Проверяем откуп: если лотов больше целевого ядра (core_keep), откупаем самый дорогой прибыльный лот
        if len(lots) > core_keep:
            # Сортируем индексы от самой высокой цены продажи вниз
            ranked = sorted(range(len(lots)), key=lambda i: float(lots[i].get("entry_price") or 0), reverse=True)
            for idx in ranked:
                entry = float(lots[idx].get("entry_price") or 0)
                if ask_px <= round(entry - tp_dist + 1e-9, 8):
                    _buyback_grid_lot(s, r, sym, idx, ask_px, f"tp-{tp_pts}")
                    break
