# -*- coding: utf-8 -*-
"""
tools/pair_spread_runner.py — робот парного спреда / арбитража (ED календарь, MTLR-MTLRP и др.).
Поддерживает многоступенчатый вход с добором (например 0.30 -> 0.40), выход на 0.00 или переворот.
"""
import json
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

def _resolve_pair_legs(robot):
    p = robot.get("params") or {}
    fam = (p.get("family") or "").strip()
    if fam:
        fp = DATA / "futures_families.json"
        if fp.exists():
            try:
                fcfg = (json.loads(fp.read_text(encoding="utf-8")).get("families") or {}).get(fam) or {}
                if fcfg.get("status") == "expiring_today":
                    return fcfg.get("next"), fcfg.get("current"), "expiring_today"
                if fcfg.get("next") and fcfg.get("current"):
                    return fcfg["next"].upper(), fcfg["current"].upper(), "ok"
            except Exception:
                pass
    la = (p.get("leg_a") or robot.get("ticker") or "").upper()
    lb = (p.get("leg_b") or "").upper()
    return la, lb, "ok"

def _calc_spread(pa, pb, mode):
    if not pa or not pb or pb <= 0:
        return None
    if mode == "ratio_pct":
        return (pa / pb - 1.0) * 100.0
    return pa - pb

def _desired_units(spread_val, cur_units, params):
    """
    Возвращает целевую позицию в юнитах (>0: BUY Leg A / SELL Leg B; <0: SELL Leg A / BUY Leg B; 0: закрыть).
    levels: список порогов, например [0.30, 0.40], lot_per_level: 1.
    """
    levels = sorted([abs(float(x)) for x in (params.get("levels") or [params.get("entry_th") or 0.4])])
    lot_step = max(1, int(params.get("lot_per_level") or 1))
    exit_th = abs(float(params.get("exit_th") or 0.0))
    hold_to_opposite = bool(params.get("hold_to_opposite", False))

    # Считаем, сколько ступеней пробито в плюс или в минус
    steps_up = sum(1 for lv in levels if spread_val >= lv)
    steps_dn = sum(1 for lv in levels if spread_val <= -lv)

    # 1. Спред вырос выше порогов -> продаём ногу A, покупаем ногу B (target < 0)
    if steps_up > 0:
        target = -steps_up * lot_step
        if cur_units < 0:
            return min(cur_units, target)  # только добор, не сокращаем раньше выхода
        return target

    # 2. Спред упал ниже порогов -> покупаем ногу A, продаём ногу B (target > 0)
    if steps_dn > 0:
        target = steps_dn * lot_step
        if cur_units > 0:
            return max(cur_units, target)
        return target

    # 3. Внутри коридора: проверяем условие выхода
    if cur_units < 0:
        # Были в шорте спреда (вошли на +): выходим при снижении до exit_th (или до противоположного края)
        target_exit = -levels[0] if hold_to_opposite else exit_th
        if spread_val <= target_exit:
            return 0
        return cur_units

    if cur_units > 0:
        # Были в лонге спреда (вошли на -): выходим при росте до -exit_th (или до +levels[0])
        target_exit = levels[0] if hold_to_opposite else -exit_th
        if spread_val >= target_exit:
            return 0
        return cur_units

    return 0
def _leg_unrealized(leg_sym, leg_pos):
    q = int((leg_pos or {}).get("qty") or 0)
    if not q:
        return 0.0
    px = mr.get_last_price(leg_sym)
    if not px:
        return 0.0
    entry = float(leg_pos.get("entry_price") or 0)
    side = (leg_pos.get("side") or "buy").lower()
    mult = pm.get_rub_per_point(leg_sym, fallback=1.0)
    return (px - entry) * q * mult * (1 if side == "buy" else -1)

def pair_unrealized_pnl(robot):
    legs = robot.get("legs") or {}
    return sum(_leg_unrealized(sym, pos) for sym, pos in legs.items())

def _close_both_legs(s, robot, reason):
    legs = robot.get("legs") or {}
    if not legs:
        return True, None
    total_gross = 0.0
    total_comm = 0.0
    details = []
    for sym, pos in list(legs.items()):
        q = int(pos.get("qty") or 0)
        if q <= 0:
            continue
        side = (pos.get("side") or "buy").lower()
        exit_side = "sell" if side == "buy" else "buy"
        fill, err = pm.fill_market_order(sym, exit_side, q)
        if err:
            return False, f"{sym}: {err}"
        px = float(fill["avg_price"])
        entry = float(pos.get("entry_price") or 0)
        mult = pm.get_rub_per_point(sym, fallback=1.0)
        gross = (px - entry) * q * mult * (1 if side == "buy" else -1)
        comm = (pe.commission_per_lot(sym, "taker") * 2) * q
        total_gross += gross
        total_comm += comm
        details.append(f"{sym}:{side} {q}@{entry}->{px}")

    net = total_gross - total_comm
    robot["legs"] = {}
    robot["pair_units"] = 0
    robot["realized_pnl"] = float(robot.get("realized_pnl") or 0) + net
    robot["trade_count"] = int(robot.get("trade_count") or 0) + 1
    robot["updated_at"] = _now_iso()
    pe.save_settings(s)

    pe._write_jsonl("trades.jsonl", {
        "closed_at": _now_iso(), "account_id": robot.get("account_id"),
        "robot_id": robot.get("id"), "symbol": robot.get("ticker"),
        "side": "pair", "qty": 1, "entry_price": 0, "exit_price": 0,
        "gross": round(total_gross, 2), "commission": round(total_comm, 2),
        "net": round(net, 2), "reason": f"{reason} ({'; '.join(details)})",
    })
    pe.write_event(robot.get("account_id"), robot.get("id"), "pair_close",
                   f"net={net:+.2f} ₽ | {'; '.join(details)} ({reason})")
    return True, None

def _add_both_legs(s, robot, la, lb, delta_units, spread_val):
    p = robot.get("params") or {}
    mult_a = max(1, int(p.get("mult_a") or 1))
    mult_b = max(1, int(p.get("mult_b") or 1))
    add_u = abs(int(delta_units))
    qa = add_u * mult_a
    qb = add_u * mult_b
    side_a = "buy" if delta_units > 0 else "sell"
    side_b = "sell" if delta_units > 0 else "buy"

    max_sp_ticks = int(p.get("max_spread_ticks") or 20)
    if max_sp_ticks > 0:
        for leg_s in (la, lb):
            bp = mr.get_best_prices(leg_s)
            if bp and bp.get("has_book"):
                step = max(float((bp.get("spec") or {}).get("min_step") or 0.0001), 1e-9)
                sp_ticks = (float(bp["best_ask"]) - float(bp["best_bid"])) / step
                if sp_ticks > max_sp_ticks:
                    return False, f"Широкий стакан {leg_s}: {sp_ticks:.0f} шагов > {max_sp_ticks}"

    fill_a, err_a = pm.fill_market_order(la, side_a, qa)
    if err_a:
        return False, f"{la}: {err_a}"
    fill_b, err_b = pm.fill_market_order(lb, side_b, qb)
    if err_b:
        return False, f"{lb}: {err_b}"

    acc = next((a for a in s.get("accounts", []) if a.get("id") == robot.get("account_id")), None)
    if not acc or acc.get("status") != "active":
        return False, "счёт неактивен"

    m_a, e_a = pm.calc_required_margin(la, qa, fill_a["avg_price"], acc)
    m_b, e_b = pm.calc_required_margin(lb, qb, fill_b["avg_price"], acc)
    if e_a or e_b:
        return False, e_a or e_b

    eq_info = pe.account_equity(acc["id"]) or {"equity": float(acc.get("capital") or 0)}
    used_m = pm.used_margin_for_account(acc, s.get("robots") or [], s.get("open_orders") or [])
    free_m = float(eq_info.get("equity") or 0) - used_m
    if (m_a + m_b) > free_m:
        msg = f"Недостаточно ГО на пару: нужно {m_a + m_b:.2f} ₽, свободно {free_m:.2f} ₽"
        pe.write_event(acc["id"], robot.get("id"), "margin_reject", msg)
        return False, msg

    legs = robot.setdefault("legs", {})
    for sym, side, q_add, px in [(la, side_a, qa, fill_a["avg_price"]), (lb, side_b, qb, fill_b["avg_price"])]:
        cur = legs.get(sym) or {}
        old_q = int(cur.get("qty") or 0)
        if old_q > 0 and cur.get("side") == side:
            old_px = float(cur.get("entry_price") or px)
            new_q = old_q + q_add
            avg_px = round((old_px * old_q + float(px) * q_add) / new_q, 6)
            legs[sym] = {"qty": new_q, "side": side, "entry_price": avg_px, "opened_at": cur.get("opened_at") or _now_iso()}
        else:
            legs[sym] = {"qty": q_add, "side": side, "entry_price": float(px), "opened_at": _now_iso()}

    robot["pair_units"] = int(robot.get("pair_units") or 0) + int(delta_units)
    robot["updated_at"] = _now_iso()
    pe.save_settings(s)
    pe.write_event(acc["id"], robot.get("id"), "pair_open",
                   f"spread={spread_val:+.4f} | {la} {side_a} +{qa}@{fill_a['avg_price']} & {lb} {side_b} +{qb}@{fill_b['avg_price']}")
    return True, None

def step_all_pair_robots():
    """Один проход по всем запущенным парным роботам + проверка лимиток и просадки."""
    try:
        pe.process_open_orders()
    except Exception:
        pass

    s = pe.load_settings()
    for r in s.get("robots") or []:
        if r.get("strategy") != "pair_spread" or r.get("status") != "running" or r.get("manual_hold"):
            continue
        la, lb, st_exp = _resolve_pair_legs(r)
        if st_exp == "expiring_today":
            _close_both_legs(s, r, "expiry_force_close")
            r["status"] = "blocked_expiry"
            pe.save_settings(s)
            continue
        if not la or not lb:
            continue
        pa = mr.get_last_price(la)
        pb = mr.get_last_price(lb)
        mode = (r.get("params") or {}).get("mode", "diff_rub")
        sp = _calc_spread(pa, pb, mode)
        if sp is None:
            continue

        if (r.get("params") or {}).get("flat_scalp"):
            _step_flat_scalp_pair(s, r, la, lb, sp, mode)
            continue
        cur_u = int(r.get("pair_units") or 0)
        tgt_u = _desired_units(sp, cur_u, r.get("params") or {})
        if tgt_u == cur_u:
            continue

        # Если нужно закрыть текущую позицию (или перевернуться через закрытие)
        if cur_u != 0 and (tgt_u == 0 or (cur_u > 0 and tgt_u < 0) or (cur_u < 0 and tgt_u > 0)):
            ok, err = _close_both_legs(s, r, f"spread_exit={sp:+.4f}")
            if not ok:
                continue
            cur_u = 0

        # Если нужно войти или добрать в ту же сторону
        delta = tgt_u - cur_u
        if delta != 0:
            _add_both_legs(s, r, la, lb, delta, sp)

    for acc in pe.load_settings().get("accounts") or []:
        pe.check_drawdown_stop(acc.get("id"))



def calc_min_profitable_tp(la, lb, mode="diff_rub", mult_a=1, mult_b=1):
    """Считает минимально-выгодный тейк (комиссия + 1 тик спреда стакана по обеим ногам + запас прибыли)."""
    spec_a, spec_b = mr.get_spec(la), mr.get_spec(lb)
    pa = mr.get_last_price(la) or float(spec_a.get("ref_price") or 1.0)
    pb = mr.get_last_price(lb) or float(spec_b.get("ref_price") or 1.0)
    rub_a = pm.get_rub_per_point(la, fallback=1.0)
    rub_b = pm.get_rub_per_point(lb, fallback=1.0)
    step_a = float(spec_a.get("min_step") or 0.01)
    step_b = float(spec_b.get("min_step") or 0.01)

    comm_rt = (pe.commission_per_lot(la, "taker") * 2 * mult_a) + (pe.commission_per_lot(lb, "taker") * 2 * mult_b)
    spread_cost = (step_a * rub_a * mult_a) + (step_b * rub_b * mult_b)
    # Требуем минимум 2.2x от суммарных издержек, чтобы после комиссии и спреда оставалась чистая прибыль
    need_rub = (comm_rt + spread_cost) * 2.2
    unit_rub = max(rub_a * mult_a, 1e-6)

    if mode == "ratio_pct":
        need_pct = (need_rub / max(pa * rub_a * mult_a, 1.0)) * 100.0
        return round(max(0.05, need_pct), 4)
    return round(max(0.10, need_rub / unit_rub), 2)

def _step_flat_scalp_pair(s, r, la, lb, sp, mode):
    """Парная пипсовка во флэте: набираем ступенями от скользящей средней (SMA) и скидываем на откате."""
    p = r.get("params") or {}
    win = max(10, int(p.get("sma_window") or 60))
    step_v = abs(float(p.get("scalp_step") or 0.20))
    min_tp = calc_min_profitable_tp(la, lb, mode, max(1, int(p.get("mult_a") or 1)), max(1, int(p.get("mult_b") or 1)))
    tp_v = max(min_tp, abs(float(p.get("scalp_tp") or min_tp)))
    max_u = max(1, int(p.get("scalp_max_units") or 5))

    from tools import spread_chart_ui as scu
    _, _, series = scu.compute_pair_series({"leg_a": la, "leg_b": lb, "mode": mode}, max_points=win)
    if len(series) < 5:
        return
    vals = [x[1] for x in series[-win:]]
    sma = sum(vals) / len(vals)

    slices = r.setdefault("scalp_slices", [])
    cur_u = int(r.get("pair_units") or 0)

    # 1. Проверяем фиксацию (скидывание) отдельных набранных ступеней при откате на tp_v
    kept = []
    closed_any = False
    for sl in slices:
        u_dir = int(sl.get("dir") or 0)  # -1: продали A / купили B; +1: купили A / продали B
        ent_sp = float(sl.get("entry_spread") or 0.0)
        if u_dir < 0 and sp <= (ent_sp - tp_v):
            # Спред снизился от точки продажи -> откупаем 1 ступень (закрываем часть позиции)
            ok, _ = _close_partial_pair(s, r, la, lb, 1, f"flat_tp {ent_sp:+.4f}->{sp:+.4f}")
            if ok:
                closed_any = True
                continue
        elif u_dir > 0 and sp >= (ent_sp + tp_v):
            ok, _ = _close_partial_pair(s, r, la, lb, 1, f"flat_tp {ent_sp:+.4f}->{sp:+.4f}")
            if ok:
                closed_any = True
                continue
        kept.append(sl)

    if closed_any:
        r["scalp_slices"] = kept
        pe.save_settings(s)
        return

    # 2. Проверяем набор новой ступени во флэте от скользящей средней sma
    if abs(cur_u) >= max_u:
        return

    # Если спред вырос выше sma + step_v (и выше последней ступени вверх) -> продаём A, покупаем B (-1)
    top_ent = max([float(x["entry_spread"]) for x in kept if x.get("dir", 0) < 0] + [sma])
    if sp >= (top_ent + step_v) and cur_u <= 0:
        ok, _ = _add_both_legs(s, r, la, lb, -1, sp)
        if ok:
            r.setdefault("scalp_slices", []).append({"dir": -1, "entry_spread": round(sp, 6)})
            pe.save_settings(s)
        return

    # Если спред упал ниже sma - step_v (и ниже последней ступени вниз) -> покупаем A, продаём B (+1)
    bot_ent = min([float(x["entry_spread"]) for x in kept if x.get("dir", 0) > 0] + [sma])
    if sp <= (bot_ent - step_v) and cur_u >= 0:
        ok, _ = _add_both_legs(s, r, la, lb, 1, sp)
        if ok:
            r.setdefault("scalp_slices", []).append({"dir": 1, "entry_spread": round(sp, 6)})
            pe.save_settings(s)

def _close_partial_pair(s, r, la, lb, units_to_close, reason):
    p = r.get("params") or {}
    mult_a = max(1, int(p.get("mult_a") or 1))
    mult_b = max(1, int(p.get("mult_b") or 1))
    legs = r.get("legs") or {}
    if la not in legs or lb not in legs:
        return False, "нет ног"
    tot_gross = 0.0
    tot_comm = 0.0
    for sym, u_mult in [(la, mult_a), (lb, mult_b)]:
        pos = legs.get(sym) or {}
        q_cur = int(pos.get("qty") or 0)
        q_cls = min(q_cur, units_to_close * u_mult)
        if q_cls <= 0:
            continue
        side = (pos.get("side") or "buy").lower()
        exit_side = "sell" if side == "buy" else "buy"
        fill, err = pm.fill_market_order(sym, exit_side, q_cls)
        if err:
            return False, err
        px = float(fill["avg_price"])
        entry = float(pos.get("entry_price") or 0)
        rub_pt = pm.get_rub_per_point(sym, fallback=1.0)
        tot_gross += (px - entry) * q_cls * rub_pt * (1 if side == "buy" else -1)
        tot_comm += (pe.commission_per_lot(sym, "taker") * 2) * q_cls
        rem = q_cur - q_cls
        if rem > 0:
            pos["qty"] = rem
        else:
            legs.pop(sym, None)

    net = tot_gross - tot_comm
    cur_u = int(r.get("pair_units") or 0)
    sign = 1 if cur_u > 0 else -1
    r["pair_units"] = max(0, abs(cur_u) - units_to_close) * sign
    r["realized_pnl"] = float(r.get("realized_pnl") or 0.0) + net
    r["trade_count"] = int(r.get("trade_count") or 0) + 1
    r["updated_at"] = _now_iso()
    pe.save_settings(s)
    pe._write_jsonl("trades.jsonl", {
        "closed_at": _now_iso(), "account_id": r.get("account_id"),
        "robot_id": r.get("id"), "symbol": r.get("ticker"),
        "side": "pair_scalp", "qty": units_to_close, "entry_price": 0, "exit_price": 0,
        "gross": round(tot_gross, 2), "commission": round(tot_comm, 2),
        "net": round(net, 2), "reason": reason,
    })
    pe.write_event(r.get("account_id"), r.get("id"), "pair_scalp_tp", f"net={net:+.2f} ₽ ({reason})")
    return True, None
