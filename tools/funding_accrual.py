# -*- coding: utf-8 -*-
"""
tools/funding_accrual.py — ежедневное начисление/списание фандинга в вечерний клиринг (18:50 МСК)
по открытым позициям вечных фьючерсов (CNYRUBF и др.) из data/funding_history.jsonl.
"""
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from tools import paper_engine as pe

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
MSK = ZoneInfo("Europe/Moscow")

def _latest_funding_per_contract(symbol):
    """Возвращает (fpc_rub, date_str) из data/funding_history.jsonl для указанного тикера."""
    sym = (symbol or "").upper()
    fp = DATA / "funding_history.jsonl"
    if not sym or not fp.exists():
        return None, None
    last_val = None
    last_dt = None
    try:
        with open(fp, "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if sym not in line:
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if (r.get("symbol") or "").upper() != sym:
                    continue
                fpc = r.get("funding_per_contract")
                if fpc is None:
                    s = r.get("settled_rub") if r.get("settled_rub") is not None else r.get("funding_per_unit")
                    lot = float(r.get("lot") or 0)
                    if s is not None and lot > 0:
                        fpc = float(s) * lot
                if fpc is not None:
                    last_val = float(fpc)
                    ts = str(r.get("timestamp") or "")
                    last_dt = ts[:10] if len(ts) >= 10 else None
    except Exception:
        pass
    return last_val, last_dt

def _target_clearing_date(now_msk):
    """Определяет дату клиринга, за которую пора начислить фандинг (сегодня после 18:50 или вчера)."""
    if now_msk.hour > 18 or (now_msk.hour == 18 and now_msk.minute >= 50):
        return now_msk.strftime("%Y-%m-%d")
    prev = now_msk - timedelta(days=1)
    if prev.weekday() < 5:
        return prev.strftime("%Y-%m-%d")
    return None

def process_daily_funding(live_funding=None):
    now_msk = datetime.now(MSK)
    clr_date = _target_clearing_date(now_msk)
    if not clr_date:
        return 0

    s = pe.load_settings()
    acc_map = {a.get("id"): a for a in (s.get("accounts") or [])}
    changed = 0

    for r in s.get("robots") or []:
        if r.get("last_funding_date") == clr_date:
            continue
        pos = r.get("position") or {}
        qty = int(pos.get("qty") or 0)
        if qty <= 0:
            continue
        sym = (r.get("ticker") or "").upper()
        fpc = None
        if live_funding and sym in live_funding:
            lv = live_funding.get(sym) or {}
            fpc = lv.get("funding_per_contract")
            if fpc is None and lv.get("settled_rub") is not None and lv.get("lot"):
                fpc = float(lv["settled_rub"]) * float(lv["lot"])
        if fpc is None:
            fpc, _ = _latest_funding_per_contract(sym)
        if fpc is None or abs(fpc) < 1e-6:
            continue

        side = (pos.get("side") or "sell").lower()
        # Положительный fpc: шорт (sell) получает (+), лонг (buy) платит (-)
        gross = fpc * qty * (1.0 if side == "sell" else -1.0)
        acc = acc_map.get(r.get("account_id")) or {}
        payout_pct = float(acc.get("payout_pct") or 15.0)
        payout = round(gross * payout_pct / 100.0, 2) if gross > 0 else 0.0
        net = round(gross - payout, 2)

        r["realized_pnl"] = round(float(r.get("realized_pnl") or 0.0) + net, 2)
        r["last_funding_date"] = clr_date
        r["updated_at"] = now_msk.isoformat(timespec="seconds")
        changed += 1

        pe._write_jsonl("trades.jsonl", {
            "closed_at": now_msk.isoformat(timespec="seconds"),
            "account_id": r.get("account_id"),
            "robot_id": r.get("id"),
            "symbol": sym,
            "side": f"funding_{side}",
            "qty": qty,
            "entry_price": float(pos.get("entry_price") or 0),
            "exit_price": float(pos.get("entry_price") or 0),
            "gross": round(gross, 2),
            "commission": payout,
            "net": net,
            "reason": f"клиринг фандинг {clr_date} (ставка {fpc:+.2f} ₽/контр.)",
        })
        pe.write_event(
            r.get("account_id"), r.get("id"), "funding_accrual",
            f"{sym} {side.upper()} {qty} контр. за {clr_date}: gross={gross:+.2f} ₽, payout={payout:.2f} ₽, net={net:+.2f} ₽"
        )

    if changed:
        pe.save_settings(s)
        for aid in acc_map:
            pe.check_drawdown_stop(aid)
    return changed
