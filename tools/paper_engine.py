# -*- coding: utf-8 -*-
"""
tools/paper_engine.py — база бумажной торговли: счета, роботы, запреты.
Без стратегий и сделок (следующий шаг).
"""
import json
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
SETTINGS = DATA / "trading_settings.json"
FAMILIES = DATA / "futures_families.json"
MSK = ZoneInfo("Europe/Moscow")

DEFAULT_SETTINGS = {
    "accounts": [{
        "id": "acc_main", "name": "Основной", "capital": 35000,
        "max_drawdown_pct": 10, "penalty_pct": 20,
        "leverage": {"stocks": 25, "futures": 5, "currency": 40},
        "max_position": {"stocks": 500000000, "futures": 100000000, "currency": 800000000},
        "payout_pct": 15, "status": "active", "stop_until": None,
        "peak_capital": 35000,
    }],
    "robots": [],
    "commission_mode": "taker",
}


def load_settings():
    if not SETTINGS.exists():
        save_settings(DEFAULT_SETTINGS)
        return json.loads(json.dumps(DEFAULT_SETTINGS))
    return json.loads(SETTINGS.read_text(encoding="utf-8"))


def save_settings(s):
    SETTINGS.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")


def _families():
    if not FAMILIES.exists():
        return {}
    try:
        return json.loads(FAMILIES.read_text(encoding="utf-8")).get("families") or {}
    except Exception:
        return {}


def get_account(account_id):
    for a in load_settings().get("accounts", []):
        if a.get("id") == account_id:
            return a
    return None


def create_account(name, capital=35000):
    s = load_settings()
    aid = "acc_" + uuid.uuid4().hex[:6]
    s["accounts"].append({
        "id": aid, "name": name, "capital": float(capital),
        "max_drawdown_pct": 10, "penalty_pct": 20,
        "leverage": {"stocks": 25, "futures": 5, "currency": 40},
        "max_position": {"stocks": 500000000, "futures": 100000000, "currency": 800000000},
        "payout_pct": 15, "status": "active", "stop_until": None,
        "peak_capital": float(capital),
    })
    save_settings(s)
    return aid


def set_account_capital(account_id, capital):
    s = load_settings()
    for a in s["accounts"]:
        if a["id"] == account_id:
            a["capital"] = float(capital)
            if a.get("peak_capital", 0) < float(capital):
                a["peak_capital"] = float(capital)
            save_settings(s)
            return True
    return False


def _expiring_today(ticker):
    fams = _families()
    for fam, cfg in fams.items():
        if cfg.get("current") == ticker and cfg.get("status") == "expiring_today":
            return True
    return False


def _ticker_taken(robots, account_id, ticker, exclude_id=None):
    for r in robots:
        if r.get("account_id") != account_id:
            continue
        if r.get("status") == "stopped":
            continue
        if exclude_id and r.get("id") == exclude_id:
            continue
        if r.get("ticker", "").upper() == ticker.upper():
            return r
    return None


def create_robot(name, strategy, ticker, account_id="acc_main", params=None, side="buy"):
    s = load_settings()
    if not get_account(account_id):
        return None, f"нет счёта {account_id}"
    taken = _ticker_taken(s["robots"], account_id, ticker)
    if taken:
        return None, f"на {ticker} с {account_id} уже работает робот {taken.get('id')}"
    rid = "robot_" + uuid.uuid4().hex[:8]
    p = dict(params or {})
    p.setdefault("allow_reversal", True)
    p.setdefault("leverage_class", "stocks")
    s["robots"].append({
        "id": rid, "name": name, "strategy": strategy,
        "ticker": ticker.upper(), "account_id": account_id,
        "side": side.lower() if side.lower() in ("buy", "sell") else "buy",
        "status": "stopped", "params": p,
        "created_at": datetime.now(MSK).isoformat(timespec="seconds"),
        "updated_at": datetime.now(MSK).isoformat(timespec="seconds"),
    })
    save_settings(s)
    return rid, None


def list_robots(account_id=None):
    rs = load_settings().get("robots", [])
    if account_id:
        rs = [r for r in rs if r.get("account_id") == account_id]
    return rs


def get_robot(robot_id):
    for r in load_settings().get("robots", []):
        if r.get("id") == robot_id:
            return r
    return None


def can_start_robot(robot_id):
    r = get_robot(robot_id)
    if not r:
        return False, "робот не найден"
    acc = get_account(r.get("account_id"))
    if not acc:
        return False, "счёт не найден"
    if acc.get("status") != "active":
        return False, f"счёт {acc.get('id')} неактивен ({acc.get('status')})"
    if _expiring_today(r.get("ticker")):
        return False, "экспирация сегодня — запуск запрещён"
    return True, None


def start_robot(robot_id):
    ok, err = can_start_robot(robot_id)
    if not ok:
        if err and "экспирация" in err:
            s = load_settings()
            for r in s["robots"]:
                if r["id"] == robot_id:
                    r["status"] = "blocked_expiry"
                    r["updated_at"] = datetime.now(MSK).isoformat(timespec="seconds")
            save_settings(s)
        return False, err
    s = load_settings()
    for r in s["robots"]:
        if r["id"] == robot_id:
            r["status"] = "running"
            r["updated_at"] = datetime.now(MSK).isoformat(timespec="seconds")
            save_settings(s)
            return True, None
    return False, "не найден"


def stop_robot(robot_id):
    s = load_settings()
    for r in s["robots"]:
        if r["id"] == robot_id:
            r["status"] = "stopped"
            r["updated_at"] = datetime.now(MSK).isoformat(timespec="seconds")
            save_settings(s)
            return True, None
    return False, "не найден"


def update_robot_params(robot_id, new_params, new_name=None):
    s = load_settings()
    for r in s["robots"]:
        if r["id"] == robot_id:
            if new_name and str(new_name).strip():
                r["name"] = str(new_name).strip()
            p_cur = r.setdefault("params", {})
            p_cur.update(new_params or {})
            r["updated_at"] = datetime.now(MSK).isoformat(timespec="seconds")
            save_settings(s)
            write_event(r.get("account_id"), robot_id, "params_updated", str(new_params))
            return True, None
    return False, "не найден"


def delete_robot(robot_id, force=False):
    s = load_settings()
    r = next((x for x in s["robots"] if x.get("id") == robot_id), None)
    if not r:
        return False, "не найден"
    has_pos = bool((r.get("position") or {}).get("qty")) or bool(r.get("legs"))
    if has_pos and not force:
        return False, "has_position"
    if has_pos and force:
        if r.get("legs"):
            from tools import pair_spread_runner as psr
            psr._close_both_legs(s, r, "delete_robot")
            s = load_settings()
        else:
            close_position(robot_id, reason="delete_robot")
            s = load_settings()
    cancel_robot_orders(robot_id)
    s = load_settings()
    acc_id = r.get("account_id")
    rname = r.get("name")
    s["robots"] = [x for x in s["robots"] if x.get("id") != robot_id]
    save_settings(s)
    write_event(acc_id, robot_id, "robot_deleted", f"deleted {rname}")
    return True, None


def toggle_robot_side(robot_id):
    s = load_settings()
    for r in s["robots"]:
        if r["id"] == robot_id:
            if not r.get("params", {}).get("allow_reversal", True):
                return False, "переворот запрещён для этого робота"
            r["side"] = "sell" if r.get("side") == "buy" else "buy"
            r["updated_at"] = datetime.now(MSK).isoformat(timespec="seconds")
            save_settings(s)
            return True, r["side"]
    return False, "не найден"


def account_summary(account_id):
    acc = get_account(account_id)
    if not acc:
        return None
    rs = list_robots(account_id)
    return {
        "id": acc["id"], "name": acc.get("name"), "capital": acc.get("capital"),
        "max_drawdown_pct": acc.get("max_drawdown_pct"),
        "leverage": acc.get("leverage"),
        "robots_total": len(rs),
        "robots_running": sum(1 for r in rs if r.get("status") == "running"),
        "robots_blocked": sum(1 for r in rs if r.get("status", "").startswith("blocked")),
    }

# ---------- цены / комиссии / журналы / позиции / equity / сессия ----------

from tools import market_router as mr
from tools import paper_matcher as pm

PAPER_DIR = DATA / "paper"

def _paper_dir():
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    return PAPER_DIR

def _now_iso():
    return datetime.now(MSK).isoformat(timespec="seconds")

def _last_price(symbol):
    return mr.get_last_price(symbol)

def commission_per_lot(ticker, order_type="taker"):
    t = (ticker or "").upper()
    spec = mr.get_spec(t)
    if order_type == "maker" and spec.get("kind") == "futures":
        meta_fp = DATA / "commissions_meta.json"
        if meta_fp.exists():
            try:
                mf = json.loads(meta_fp.read_text(encoding="utf-8")).get("futures", {}).get("maker_fixed")
                if mf is not None:
                    return float(mf)
            except Exception:
                pass
        return 0.18
    for fn in ("commissions_stocks.json", "commissions_futures.json"):
        fp = DATA / fn
        if not fp.exists():
            continue
        try:
            j = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if t in j and j[t].get("taker") is not None:
            return float(j[t]["taker"])
        fam = t.split("-", 1)[0]
        for k, v in j.items():
            if k.split("-", 1)[0] == fam and v.get("taker") is not None:
                return float(v["taker"])
    return 0.0

def _write_jsonl(name, rec):
    with open(_paper_dir() / name, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

def write_event(account_id, robot_id, kind, msg=""):
    _write_jsonl("events.jsonl", {"ts": _now_iso(), "account_id": account_id,
                                  "robot_id": robot_id, "kind": kind, "msg": msg})

def _multiplier(robot, ticker=None):
    sym = (ticker or robot.get("ticker") or "").upper()
    custom = robot.get("params", {}).get("lot_multiplier")
    if custom is not None:
        try:
            return float(custom)
        except (TypeError, ValueError):
            pass
    return pm.get_rub_per_point(sym, fallback=1.0)

def _check_margin_for_new(s, account_id, symbol, qty, price):
    acc = next((a for a in s.get("accounts", []) if a.get("id") == account_id), None)
    if not acc:
        return False, "счёт не найден"
    if acc.get("status") != "active":
        return False, f"счёт {account_id} заблокирован ({acc.get('status')})"
    req_m, err = pm.calc_required_margin(symbol, qty, price, acc)
    if err:
        return False, err
    eq_info = account_equity(account_id) or {"equity": float(acc.get("capital") or 0)}
    used_m = pm.used_margin_for_account(acc, s.get("robots") or [], s.get("open_orders") or [])
    free_m = float(eq_info.get("equity") or 0) - used_m
    if req_m > free_m:
        return False, f"Недостаточно ГО/маржи: нужно {req_m:.2f} ₽, свободно {free_m:.2f} ₽"
    return True, None
def open_position(robot_id, qty, price=None, reason="manual", order_type="taker"):
    s = load_settings()
    r = next((x for x in s["robots"] if x.get("id") == robot_id), None)
    if not r:
        return False, "робот не найден"
    q_add = abs(int(qty))
    if q_add <= 0:
        return False, "qty<=0"
    sym = (r.get("ticker") or "").upper()
    side = (r.get("side") or "buy").lower()

    if price is not None:
        px = float(price)
        slip = 0.0
    else:
        fill, err = pm.fill_market_order(sym, side, q_add)
        if err:
            return False, err
        px = float(fill["avg_price"])
        slip = float(fill.get("slippage") or 0.0)

    cur = r.get("position") or {}
    if cur.get("qty") and cur.get("side") and cur.get("side") != side:
        ok, err = close_position(robot_id, price=px, reason="reverse")
        if not ok:
            return False, err
        s = load_settings()
        r = next((x for x in s["robots"] if x.get("id") == robot_id), None)
        cur = r.get("position") or {}

    ok_m, err_m = _check_margin_for_new(s, r.get("account_id"), sym, q_add, px)
    if not ok_m:
        write_event(r.get("account_id"), robot_id, "margin_reject", f"{sym} qty={q_add}: {err_m}")
        return False, err_m

    old_q = int(cur.get("qty") or 0)
    if old_q > 0 and cur.get("side") == side:
        old_px = float(cur.get("entry_price") or px)
        new_q = old_q + q_add
        avg_px = round((old_px * old_q + px * q_add) / new_q, 6)
        r["position"] = {
            "qty": new_q, "side": side, "entry_price": avg_px,
            "opened_at": cur.get("opened_at") or _now_iso(),
            "order_type": order_type,
        }
    else:
        r["position"] = {
            "qty": q_add, "side": side, "entry_price": float(px),
            "opened_at": _now_iso(), "order_type": order_type,
        }
    r["updated_at"] = _now_iso()
    save_settings(s)
    write_event(r.get("account_id"), robot_id, "open",
                f"{sym} {side} +{q_add} (итого {r['position']['qty']}) @ {px} slip={slip} ({reason})")
    return True, None

def place_limit_order(robot_id, side, qty, limit_price, reason="limit"):
    s = load_settings()
    r = next((x for x in s["robots"] if x.get("id") == robot_id), None)
    if not r:
        return None, "робот не найден"
    sym = (r.get("ticker") or "").upper()
    ok_m, err_m = _check_margin_for_new(s, r.get("account_id"), sym, qty, limit_price)
    if not ok_m:
        write_event(r.get("account_id"), robot_id, "margin_reject", f"LIMIT {sym} qty={qty}: {err_m}")
        return None, err_m
    od = pm.create_limit_order(r.get("account_id"), robot_id, sym, side, qty, limit_price, reason=reason)
    s.setdefault("open_orders", []).append(od)
    save_settings(s)
    write_event(r.get("account_id"), robot_id, "order_new", f"LIMIT {sym} {side} {qty} @ {limit_price}")
    return od["id"], None

def cancel_robot_orders(robot_id):
    s = load_settings()
    changed = 0
    for od in s.get("open_orders") or []:
        if od.get("robot_id") == robot_id and od.get("status") == "open":
            od["status"] = "cancelled"
            changed += 1
    if changed:
        save_settings(s)
    return changed
def process_open_orders():
    s = load_settings()
    orders = s.get("open_orders") or []
    filled = []
    dirty_queue = False
    for od in orders:
        if od.get("status") != "open":
            continue
        prev_q = od.get("queue_ahead")
        prev_ts = od.get("since_ts")
        hit = pm.check_limit_order_fill(od)
        if od.get("queue_ahead") != prev_q or od.get("since_ts") != prev_ts:
            dirty_queue = True
        if not hit:
            continue
        od["status"] = "filled"
        od["filled_at"] = _now_iso()
        od["fill_info"] = hit["trigger"]
        filled.append((od["robot_id"], od["side"], od["qty"], hit["fill_price"], od.get("reason", "limit")))
    if dirty_queue and not filled:
        save_settings(s)
    if filled:
        save_settings(s)
        for rid, side, qty, fpx, reason in filled:
            r = get_robot(rid)
            if not r:
                continue
            pos = r.get("position") or {}
            if pos.get("qty") and (pos.get("side") or "").lower() != side:
                close_position(rid, price=fpx, reason=f"limit_close:{reason}", order_type="maker")
            else:
                st2 = load_settings()
                for x in st2["robots"]:
                    if x["id"] == rid:
                        x["side"] = side
                save_settings(st2)
                open_position(rid, qty, price=fpx, reason=f"limit_fill:{reason}", order_type="maker")
    return len(filled)

def close_position(robot_id, price=None, reason="manual", order_type="taker"):
    s = load_settings()
    r = next((x for x in s["robots"] if x.get("id") == robot_id), None)
    if not r:
        return False, "робот не найден"
    pos = r.get("position") or {}
    q = int(pos.get("qty") or 0)
    if not q:
        return False, "нет открытой позиции"
    sym = (r.get("ticker") or "").upper()
    side = (pos.get("side") or "buy").lower()
    exit_side = "sell" if side == "buy" else "buy"

    if price is not None:
        px = float(price)
    else:
        fill, err = pm.fill_market_order(sym, exit_side, q)
        if err:
            return False, err
        px = float(fill["avg_price"])

    entry = float(pos.get("entry_price") or 0)
    mult = _multiplier(r, sym)
    gross = (px - entry) * q * mult * (1 if side == "buy" else -1)
    com_in = commission_per_lot(sym, pos.get("order_type", "taker"))
    com_out = commission_per_lot(sym, order_type)
    commission = (com_in + com_out) * q
    net = gross - commission
    r["position"] = None
    r["realized_pnl"] = float(r.get("realized_pnl") or 0) + net
    r["trade_count"] = int(r.get("trade_count") or 0) + 1
    r["updated_at"] = _now_iso()
    save_settings(s)
    _write_jsonl("trades.jsonl", {
        "closed_at": _now_iso(), "account_id": r.get("account_id"),
        "robot_id": robot_id, "symbol": sym, "side": side,
        "qty": q, "entry_price": entry, "exit_price": px,
        "gross": round(gross, 2), "commission": round(commission, 2),
        "net": round(net, 2), "reason": reason,
        "opened_at": pos.get("opened_at"),
    })
    write_event(r.get("account_id"), robot_id, "close",
                f"{sym} {side} qty={q} {entry}->{px} net={net:.2f} ({reason})")
    return True, None

def _unrealized(robot):
    if robot.get("legs"):
        from tools import pair_spread_runner as psr
        return psr.pair_unrealized_pnl(robot)
    pos = robot.get("position") or {}
    q = int(pos.get("qty") or 0)
    if not q:
        return 0.0
    sym = (robot.get("ticker") or "").upper()
    px = _last_price(sym)
    if not px:
        return 0.0
    entry = float(pos.get("entry_price") or 0)
    side = (pos.get("side") or "buy").lower()
    mult = _multiplier(robot, sym)
    return (px - entry) * q * mult * (1 if side == "buy" else -1)

def account_equity(account_id):
    acc = get_account(account_id)
    if not acc:
        return None
    rs = list_robots(account_id)
    realized = sum(float(r.get("realized_pnl") or 0) for r in rs)
    unreal = sum(_unrealized(r) for r in rs)
    cap = float(acc.get("capital") or 0)
    equity = cap + realized + unreal
    peak = max(float(acc.get("peak_capital") or cap), equity)
    dd_rub = max(0.0, peak - equity)
    dd_pct = (dd_rub / cap * 100.0) if cap > 0 else 0.0
    return {"equity": round(equity, 2), "capital": cap,
            "realized": round(realized, 2), "unrealized": round(unreal, 2),
            "peak": round(peak, 2), "drawdown_rub": round(dd_rub, 2),
            "drawdown_pct": round(dd_pct, 3),
            "max_drawdown_pct": float(acc.get("max_drawdown_pct") or 10)}

def append_equity_snapshot(account_id):
    d = account_equity(account_id)
    if not d:
        return None
    _write_jsonl("equity.jsonl", {"ts": _now_iso(), "account_id": account_id, **d})
    return d

def check_drawdown_stop(account_id):
    acc = get_account(account_id)
    if not acc:
        return False
    d = account_equity(account_id)
    if not d:
        return False
    limit_rub = d["capital"] * d["max_drawdown_pct"] / 100.0
    if d["drawdown_rub"] >= limit_rub:
        excess = d["drawdown_rub"] - limit_rub
        penalty = excess * float(acc.get("penalty_pct") or 20) / 100.0
        s = load_settings()
        for a in s["accounts"]:
            if a["id"] == account_id:
                a["capital"] = max(0.0, float(a.get("capital") or 0) - penalty)
                a["status"] = "stopped"
                a["stop_until"] = "next_session"
                break
        for r in s["robots"]:
            if r.get("account_id") == account_id and r.get("status") in ("running", "paused"):
                r["status"] = "stopped"
                r["updated_at"] = _now_iso()
        save_settings(s)
        write_event(account_id, None, "drawdown_stop",
                    f"dd={d['drawdown_rub']:.2f} >= {limit_rub:.2f}, penalty={penalty:.2f}")
        return True
    return False

def session_reset(account_id):
    s = load_settings()
    for a in s["accounts"]:
        if a["id"] == account_id:
            a["status"] = "active"
            a["stop_until"] = None
            cap = float(a.get("capital") or 0)
            a["peak_capital"] = max(float(a.get("peak_capital") or cap), cap)
    save_settings(s)
    write_event(account_id, None, "session_reset", "новая сессия (пик и тянущаяся просадка сохранены)")

def finalize_session(account_id):
    acc = get_account(account_id)
    if not acc:
        return None
    rs = list_robots(account_id)
    gross = sum(float(r.get("realized_pnl") or 0) for r in rs)
    payout_pct = float(acc.get("payout_pct") or 15)
    payout = round(gross * payout_pct / 100.0, 2) if gross > 0 else 0.0
    net = round(gross - payout, 2)
    s = load_settings()
    for a in s["accounts"]:
        if a["id"] == account_id:
            a["capital"] = round(float(a.get("capital") or 0) + net, 2)
            a["peak_capital"] = max(float(a.get("peak_capital") or 0), a["capital"])
    for r in s["robots"]:
        if r.get("account_id") == account_id:
            r["realized_pnl"] = 0.0
    save_settings(s)
    rec = {"date": datetime.now(MSK).strftime("%Y-%m-%d"), "ts": _now_iso(),
           "account_id": account_id, "gross": round(gross, 2),
           "payout": payout, "net": net}
    _write_jsonl("sessions.jsonl", rec)
    write_event(account_id, None, "session_finalized",
                f"gross={gross:.2f} payout={payout:.2f} net={net:.2f}")
    return rec
