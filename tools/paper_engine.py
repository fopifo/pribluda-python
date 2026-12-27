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