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

PAPER_DIR = DATA / "paper"

def _paper_dir():
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    return PAPER_DIR

def _now_iso():
    return datetime.now(MSK).isoformat(timespec="seconds")

def _active_source():
    p = BASE / "detector_settings.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("active_source", "bridge")
    except Exception:
        return "bridge"

def _active_file():
    src = _active_source()
    prefix = "tbank_trades" if src == "tbank" else "pbsdk_trades"
    today = datetime.now(MSK).strftime("%Y-%m-%d")
    return DATA / (prefix + "_" + today + ".jsonl")

def _last_price(symbol):
    if not symbol:
        return None
    symbol = symbol.upper()
    fp = _active_file()
    if not fp.exists():
        return None
    try:
        with open(fp, "r", encoding="utf-8", errors="ignore") as fh:
            lines = fh.readlines()[-3000:]
        for line in reversed(lines):
            try:
                d = json.loads(line)
            except Exception:
                continue
            if (d.get("symbol") or "").upper() == symbol:
                try:
                    v = float(d.get("price") or 0)
                    if v > 0:
                        return v
                except (TypeError, ValueError):
                    pass
    except Exception:
        pass
    return None

def commission_per_lot(ticker):
    t = (ticker or "").upper()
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

def _multiplier(robot):
    try:
        return float(robot.get("params", {}).get("lot_multiplier", 1.0))
    except (TypeError, ValueError):
        return 1.0

def open_position(robot_id, qty, price=None, reason="manual"):
    s = load_settings()
    r = next((x for x in s["robots"] if x.get("id") == robot_id), None)
    if not r:
        return False, "робот не найден"
    if int(qty) <= 0:
        return False, "qty<=0"
    side = (r.get("side") or "buy").lower()
    px = float(price) if price else _last_price(r.get("ticker"))
    if not px:
        return False, "нет цены (источник молчит?)"
    cur = r.get("position") or {}
    if cur.get("qty") and cur.get("side") and cur.get("side") != side:
        ok, err = close_position(robot_id, price=px, reason="reverse")
        if not ok:
            return False, err
        s = load_settings()
        r = next((x for x in s["robots"] if x.get("id") == robot_id), None)
    r["position"] = {"qty": abs(int(qty)), "side": side,
                     "entry_price": float(px), "opened_at": _now_iso()}
    r["updated_at"] = _now_iso()
    save_settings(s)
    write_event(r.get("account_id"), robot_id, "open",
                "%s %s qty=%s @ %s (%s)" % (r.get("ticker"), side, qty, px, reason))
    return True, None

def close_position(robot_id, price=None, reason="manual"):
    s = load_settings()
    r = next((x for x in s["robots"] if x.get("id") == robot_id), None)
    if not r:
        return False, "робот не найден"
    pos = r.get("position") or {}
    q = int(pos.get("qty") or 0)
    if not q:
        return False, "нет открытой позиции"
    px = float(price) if price else _last_price(r.get("ticker"))
    if not px:
        return False, "нет цены для закрытия"
    entry = float(pos.get("entry_price") or 0)
    side = (pos.get("side") or "buy").lower()
    mult = _multiplier(r)
    gross = (px - entry) * q * mult * (1 if side == "buy" else -1)
    com_one = commission_per_lot(r.get("ticker"))
    commission = com_one * 2 * q
    net = gross - commission
    r["position"] = None
    r["realized_pnl"] = float(r.get("realized_pnl") or 0) + net
    r["trade_count"] = int(r.get("trade_count") or 0) + 1
    r["updated_at"] = _now_iso()
    save_settings(s)
    _write_jsonl("trades.jsonl", {
        "closed_at": _now_iso(), "account_id": r.get("account_id"),
        "robot_id": robot_id, "symbol": r.get("ticker"), "side": side,
        "qty": q, "entry_price": entry, "exit_price": px,
        "gross": round(gross, 2), "commission": round(commission, 2),
        "net": round(net, 2), "reason": reason,
        "opened_at": pos.get("opened_at"),
    })
    write_event(r.get("account_id"), robot_id, "close",
                "%s %s qty=%s %s->%s net=%.2f (%s)" %
                (r.get("ticker"), side, q, entry, px, net, reason))
    return True, None

def _unrealized(robot):
    pos = robot.get("position") or {}
    q = int(pos.get("qty") or 0)
    if not q:
        return 0.0
    px = _last_price(robot.get("ticker"))
    if not px:
        return 0.0
    entry = float(pos.get("entry_price") or 0)
    side = (pos.get("side") or "buy").lower()
    mult = _multiplier(robot)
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
                    "dd=%.2f >= limit=%.2f excess=%.2f penalty=%.2f" %
                    (d["drawdown_rub"], limit_rub, excess, penalty))
        return True
    return False

def session_reset(account_id):
    acc = get_account(account_id)
    if not acc:
        return False
    s = load_settings()
    for a in s["accounts"]:
        if a["id"] == account_id:
            a["status"] = "active"
            a["stop_until"] = None
            break
    for r in s["robots"]:
        if r.get("account_id") == account_id:
            r["realized_pnl"] = 0.0
            r["trade_count"] = 0
    save_settings(s)
    write_event(account_id, None, "session_reset", "")
    return True

def finalize_session(account_id):
    acc = get_account(account_id)
    if not acc:
        return None
    rs = list_robots(account_id)
    gross = sum(float(r.get("realized_pnl") or 0) for r in rs)
    payout = 0.0
    if gross > 0:
        payout = gross * float(acc.get("payout_pct") or 15) / 100.0
    net = gross - payout
    date = datetime.now(MSK).strftime("%Y-%m-%d")
    _write_jsonl("sessions.jsonl", {
        "date": date, "account_id": account_id,
        "gross": round(gross, 2), "payout": round(payout, 2),
        "net": round(net, 2),
        "capital_before": float(acc.get("capital") or 0),
        "capital_after": round(float(acc.get("capital") or 0) + net, 2),
        "trades": sum(int(r.get("trade_count") or 0) for r in rs),
    })
    s = load_settings()
    for a in s["accounts"]:
        if a["id"] == account_id:
            a["capital"] = round(float(a.get("capital") or 0) + net, 2)
            a["peak_capital"] = max(float(a.get("peak_capital") or 0), a["capital"])
            break
    save_settings(s)
    write_event(account_id, None, "session_finalized",
                "gross=%.2f payout=%.2f net=%.2f" % (gross, payout, net))
    return {"gross": gross, "payout": payout, "net": net}

