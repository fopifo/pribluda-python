# -*- coding: utf-8 -*-
"""
tools/mini_dom_ui.py — честный стакан-привод: сплошная шкала по min_step (видны пустые тики спреда),
кружки последних тиков ленты и выставление лимитных заявок кликом по цене (ЛКМ = BUY, ПКМ = SELL).
"""
import tkinter as tk
from tkinter import messagebox

from tools import market_router as mr
from tools import paper_engine as pe

BG, BG2, BG3 = "#14161a", "#1c1f26", "#262b35"
FG, MUTED, ACCENT = "#e6e8ec", "#8b92a0", "#4ea1ff"
GREEN, RED, YELLOW = "#3fb950", "#f85149", "#d29922"
FONT, FONT_B, FONT_MONO = ("Segoe UI", 9), ("Segoe UI", 9, "bold"), ("Consolas", 9)

def build_mini_dom(app, parent):
    box = tk.Frame(parent, bg=BG2, width=300)
    box.pack_propagate(False)

    hbar = tk.Frame(box, bg=BG3)
    hbar.pack(fill="x", padx=2, pady=2)
    tk.Label(hbar, text="Привод:", bg=BG3, fg=FG, font=FONT_B).pack(side="left", padx=4)
    from tkinter import ttk
    app.dom_leg_var = tk.StringVar(value="Нога A")
    app.dom_sym_cb = ttk.Combobox(hbar, textvariable=app.dom_leg_var, width=14, font=FONT)
    app.dom_sym_cb["values"] = ["Нога A", "Нога B", "CNYRUBF", "SBER"]
    app.dom_sym_cb.pack(side="left", padx=4)
    app.dom_sym_cb.bind(chr(60) * 2 + "ComboboxSelected" + chr(62) * 2, lambda e: refresh_mini_dom(app))
    app.dom_sym_cb.bind(chr(60) + "Return" + chr(62), lambda e: refresh_mini_dom(app))

    app.dom_title_lbl = tk.Label(box, text="—", bg=BG2, fg=ACCENT, font=FONT_MONO, anchor="w")
    app.dom_title_lbl.pack(fill="x", padx=4, pady=(2, 0))
    app.dom_spread_lbl = tk.Label(box, text="Спред: —", bg=BG2, fg=YELLOW, font=("Consolas", 8, "bold"), anchor="w")
    app.dom_spread_lbl.pack(fill="x", padx=4, pady=(0, 2))

    cv = tk.Canvas(box, bg=BG, highlightthickness=0, height=340)
    cv.pack(fill="both", expand=True, padx=4, pady=2)
    cv.bind(chr(60) + "Button-1" + chr(62), lambda e: _on_dom_click(app, e, "buy"))
    cv.bind(chr(60) + "Button-3" + chr(62), lambda e: _on_dom_click(app, e, "sell"))
    cv.bind(chr(60) + "Button-2" + chr(62), lambda e: _on_dom_cancel_at_y(app, e))
    cv.bind(chr(60) + "Control-Button-1" + chr(62), lambda e: _on_dom_cancel_at_y(app, e))
    app.dom_canvas = cv
    app._dom_row_prices = []

    tk.Label(box, text="ЛКМ: Limit BUY | ПКМ: Limit SELL | Колёсико/Ctrl+ЛКМ: снять", bg=BG2, fg=MUTED, font=("Segoe UI", 8)).pack(fill="x", padx=4)

    b1 = tk.Frame(box, bg=BG2)
    b1.pack(fill="x", padx=4, pady=(2, 2))
    tk.Button(b1, text="Купить 1 (рын)", command=lambda: _dom_market(app, "buy"),
              bg="#254e2b", fg="white", relief="flat", font=FONT, padx=4, pady=2).pack(side="left", fill="x", expand=True, padx=1)
    tk.Button(b1, text="Продать 1 (рын)", command=lambda: _dom_market(app, "sell"),
              bg="#5a2a2a", fg="white", relief="flat", font=FONT, padx=4, pady=2).pack(side="left", fill="x", expand=True, padx=1)

    b2 = tk.Frame(box, bg=BG2)
    b2.pack(fill="x", padx=4, pady=(0, 4))
    tk.Button(b2, text="Снять лимитки", command=lambda: _dom_cancel_limits(app),
              bg=BG3, fg=ACCENT, relief="flat", font=FONT, padx=4, pady=2).pack(side="left", fill="x", expand=True, padx=1)
    tk.Button(b2, text="Закрыть позу", command=lambda: _dom_close(app),
              bg=BG3, fg=FG, relief="flat", font=FONT, padx=4, pady=2).pack(side="left", fill="x", expand=True, padx=1)

    app.dom_frame = box
    return box
def _active_dom_symbol(app):
    try:
        from tools import spread_chart_ui as scu
        pair = scu._selected_pair(app)
        la, lb = scu._resolve_legs(pair) if pair else ("ED-6.27", "ED-3.27")
        extra = [r.get("ticker").upper() for r in (pe.load_settings().get("robots") or []) if r.get("ticker") and "/" not in r.get("ticker")]
        opts = ["Нога A", "Нога B"] + sorted(set(["CNYRUBF", "SBER"] + extra))
        if hasattr(app, "dom_sym_cb"):
            app.dom_sym_cb["values"] = opts
        sel = app.dom_leg_var.get() if hasattr(app, "dom_leg_var") else "Нога A"
        if sel in ("Нога A", "A"):
            return la
        if sel in ("Нога B", "B"):
            return lb
        res_sym = sel.strip().upper()
        if res_sym:
            wfp = pe.DATA / "dom_watch.json"
            try:
                old_w = wfp.read_text(encoding="utf-8") if wfp.exists() else ""
                if f'"{res_sym}"' not in old_w:
                    wfp.write_text('{"symbol": "' + res_sym + '"}', encoding="utf-8")
            except Exception:
                pass
        return res_sym
    except Exception:
        return "CNYRUBF"

def _on_dom_cancel_at_y(app, event):
    sym = _active_dom_symbol(app)
    rows = getattr(app, "_dom_row_prices", None) or []
    if not sym or not rows:
        return
    px = None
    for y1, y2, row_px in rows:
        if y1 <= event.y <= y2:
            px = row_px
            break
    if px is None:
        return
    spec = mr.get_spec(sym)
    step = max(float(spec.get("min_step") or 0.001), 1e-9)
    target_idx = int(round(px / step))
    st = pe.load_settings()
    changed = 0
    for od in st.get("open_orders") or []:
        if od.get("status") == "open" and (od.get("symbol") or "").upper() == sym:
            o_idx = int(round(float(od.get("price") or 0) / step))
            if o_idx == target_idx:
                od["status"] = "cancelled"
                changed += 1
    if changed:
        pe.save_settings(st)
    refresh_mini_dom(app)

def _ensure_dom_robot(sym):
    st = pe.load_settings()
    for r in st.get("robots") or []:
        if r.get("strategy") == "manual_dom" and (r.get("ticker") or "").upper() == sym:
            return r["id"], None
    ok, res = pe.create_robot(f"Привод {sym}", "manual_dom", sym, account_id="acc_main", side="buy")
    if ok:
        pe.start_robot(res)
        return res, None
    return None, res


def _show_actionable_warning(app, title, err_text):
    msg = (
        f"Причина: {err_text}\n\n"
        "Варианты решения:\n"
        "• Нажать «Да» — открыть окно изменения/сброса депозита счёта\n"
        "• Нажать «Нет» — оставить как есть и уменьшить объём или выбрать другой счёт"
    )
    if messagebox.askyesno(title, msg, parent=app.root):
        try:
            from tools import paper_ui as pui
            pui._edit_deposit(app)
        except Exception:
            pass

def _on_dom_click(app, event, side):
    sym = _active_dom_symbol(app)
    rows = getattr(app, "_dom_row_prices", None) or []
    if not sym or not rows:
        return
    px = None
    for y1, y2, row_px in rows:
        if y1 <= event.y <= y2:
            px = row_px
            break
    if px is None:
        return
    rid, rerr = _ensure_dom_robot(sym)
    if not rid:
        messagebox.showwarning("Привод", f"Не удалось создать слот для {sym}: {rerr}", parent=app.root)
        return
    oid, err = pe.place_limit_order(rid, side, 1, px, reason="dom_click")
    if err:
        _show_actionable_warning(app, "Заявка отклонена", err)
    refresh_mini_dom(app)

def _dom_cancel_limits(app):
    sym = _active_dom_symbol(app)
    if not sym:
        return
    rid, _ = _ensure_dom_robot(sym)
    if rid:
        pe.cancel_robot_orders(rid)
    refresh_mini_dom(app)

def _dom_market(app, side):
    sym = _active_dom_symbol(app)
    if not sym:
        return
    rid, rerr = _ensure_dom_robot(sym)
    if not rid:
        messagebox.showwarning("Привод", f"Слот {sym}: {rerr}", parent=app.root)
        return
    st = pe.load_settings()
    for r in st.get("robots") or []:
        if r["id"] == rid:
            r["side"] = side
    pe.save_settings(st)
    ok, err = pe.open_position(rid, 1, reason="mini_dom_mkt")
    if not ok:
        _show_actionable_warning(app, "Вход отклонён", err)
    refresh_mini_dom(app)

def _dom_close(app):
    sym = _active_dom_symbol(app)
    if not sym:
        return
    rid, _ = _ensure_dom_robot(sym)
    if rid:
        pe.cancel_robot_orders(rid)
        pe.close_position(rid, reason="mini_dom_close")
    refresh_mini_dom(app)

def _fmt_px(px, step):
    s = f"{step:.8f}".rstrip("0").rstrip(".")
    dec = len(s.split(".")[1]) if "." in s else 0
    return f"{px:.{dec}f}"

def refresh_mini_dom(app):
    cv = getattr(app, "dom_canvas", None)
    if cv is None:
        return
    cv.delete("all")
    app._dom_row_prices = []
    w = max(cv.winfo_width(), 270)
    h = max(cv.winfo_height(), 280)
    sym = _active_dom_symbol(app)
    if not sym:
        return

    bp = mr.get_best_prices(sym)
    spec = (bp or {}).get("spec") or mr.get_spec(sym)
    step = max(float(spec.get("min_step") or 0.01), 1e-9)
    step_rub = float(spec.get("step_price") or step)

    if hasattr(app, "dom_title_lbl"):
        tag_book = "стакан" if (bp and bp.get("has_book")) else "лента"
        app.dom_title_lbl.config(text=f"{sym} ({tag_book} | шаг {step})")

    if not bp:
        cv.create_text(w // 2, h // 2, text=f"Нет данных по {sym}", fill=MUTED, font=FONT)
        return

    bb = float(bp.get("best_bid") or 0)
    ba = float(bp.get("best_ask") or 0)
    if bb > 0 and ba > 0 and hasattr(app, "dom_spread_lbl"):
        sp_ticks = max(0, int(round((ba - bb) / step)))
        sp_rub = sp_ticks * step_rub
        app.dom_spread_lbl.config(
            text=f"Спред: {sp_ticks} тик. ({sp_rub:.2f} ₽)",
            fg=RED if sp_ticks >= 5 else YELLOW
        )

    ask_map = {int(round(float(p) / step)): int(v) for p, v in (bp.get("asks") or [])}
    bid_map = {int(round(float(p) / step)): int(v) for p, v in (bp.get("bids") or [])}

    lim_buy, lim_sell = {}, {}
    q_buy, q_sell = {}, {}
    for od in pe.load_settings().get("open_orders") or []:
        if od.get("status") == "open" and (od.get("symbol") or "").upper() == sym:
            k = int(round(float(od.get("price") or 0) / step))
            qa = int(od.get("queue_ahead") or 0)
            if od.get("side") == "buy":
                lim_buy[k] = lim_buy.get(k, 0) + int(od.get("qty") or 0)
                q_buy[k] = max(q_buy.get(k, 0), qa)
            else:
                lim_sell[k] = lim_sell.get(k, 0) + int(od.get("qty") or 0)
                q_sell[k] = max(q_sell.get(k, 0), qa)

    # Строим сплошную шкалу на 18 шагов вокруг середины стакана
    n_rows = 18
    mid_idx = int(round(((ba + bb) / 2.0) / step)) if (ba > 0 and bb > 0) else int(round(bb / step))
    top_idx = mid_idx + (n_rows // 2)
    ba_idx = int(round(ba / step)) if ba > 0 else top_idx + 1
    bb_idx = int(round(bb / step)) if bb > 0 else 0

    all_vols = list(ask_map.values()) + list(bid_map.values()) or [1]
    avg_v = sum(all_vols) / len(all_vols)
    max_v = max(max(all_vols), 1)
    row_h = max(16, (h - 6) // n_rows)
    ticks_x_end = 78  # левая зона под кружки последних тиков ленты

    for i in range(n_rows):
        idx = top_idx - i
        px = round(idx * step, 8)
        y1 = 3 + i * row_h
        y2 = y1 + row_h - 1
        app._dom_row_prices.append((y1, y2, px))

        a_vol = ask_map.get(idx, 0)
        b_vol = bid_map.get(idx, 0)
        in_spread = (bb_idx < idx < ba_idx)

        if in_spread:
            cv.create_rectangle(ticks_x_end, y1, w - 4, y2, fill="#1a1d24", outline="")
        elif a_vol > 0:
            is_big = a_vol >= avg_v * 2.5 and a_vol > 1
            bw = int((a_vol / max_v) * (w - ticks_x_end - 8))
            cv.create_rectangle(w - 4 - bw, y1, w - 4, y2, fill="#4a1f24" if is_big else "#2b191c", outline="")
            cv.create_text(w - 8, (y1 + y2) // 2, text=str(a_vol), fill=YELLOW if is_big else RED, anchor="e", font=FONT_MONO)
        elif b_vol > 0:
            is_big = b_vol >= avg_v * 2.5 and b_vol > 1
            bw = int((b_vol / max_v) * (w - ticks_x_end - 8))
            cv.create_rectangle(w - 4 - bw, y1, w - 4, y2, fill="#1d4528" if is_big else "#172b1e", outline="")
            cv.create_text(w - 8, (y1 + y2) // 2, text=str(b_vol), fill=YELLOW if is_big else GREEN, anchor="e", font=FONT_MONO)

        px_col = RED if idx >= ba_idx else (GREEN if idx <= bb_idx else MUTED)
        cv.create_text(ticks_x_end + 6, (y1 + y2) // 2, text=_fmt_px(px, step), fill=px_col, anchor="w", font=FONT_MONO)

        lb_q = lim_buy.get(idx, 0)
        ls_q = lim_sell.get(idx, 0)
        if lb_q:
            qb_txt = f" | оч:{q_buy.get(idx, 0)}" if q_buy.get(idx, 0) > 0 else " | 1-й"
            cv.create_rectangle(ticks_x_end + 54, y1 + 1, w - 38, y2 - 1, fill="#1f4e78", outline=GREEN, width=1)
            cv.create_text((ticks_x_end + 54 + w - 38) // 2, (y1 + y2) // 2, text=f"BUY {lb_q}{qb_txt}", fill="white", font=("Consolas", 8, "bold"))
        if ls_q:
            qs_txt = f" | оч:{q_sell.get(idx, 0)}" if q_sell.get(idx, 0) > 0 else " | 1-й"
            cv.create_rectangle(ticks_x_end + 54, y1 + 1, w - 38, y2 - 1, fill="#5a2a2a", outline=RED, width=1)
            cv.create_text((ticks_x_end + 54 + w - 38) // 2, (y1 + y2) // 2, text=f"SELL {ls_q}{qs_txt}", fill="white", font=("Consolas", 8, "bold"))

    # Левая колонка: кружки последних 6 тиков ленты
    cv.create_line(ticks_x_end - 2, 2, ticks_x_end - 2, h - 2, fill=BG3, width=1)
    recent = mr.get_recent_ticks(sym, limit=6)
    if recent:
        slot = (ticks_x_end - 8) / max(len(recent), 1)
        for j, t in enumerate(recent):
            t_px = float(t.get("price") or 0)
            t_qty = int(t.get("qty") or 1)
            t_side = (t.get("side") or "buy").lower()
            t_idx = int(round(t_px / step))
            row_i = max(0, min(n_rows - 1, top_idx - t_idx))
            cy = 3 + row_i * row_h + row_h // 2
            cx = int(6 + slot * (j + 0.5))
            r_px = min(8, max(5, row_h // 2 - 1))
            ccol = GREEN if t_side == "buy" else RED
            cv.create_oval(cx - r_px, cy - r_px, cx + r_px, cy + r_px, fill=ccol, outline="")
            cv.create_text(cx, cy, text=str(t_qty if t_qty < 100 else "99+"), fill="white", font=("Consolas", 7, "bold"))
