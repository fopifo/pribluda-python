# -*- coding: utf-8 -*-
"""
tools/mini_dom_ui.py — компактный 10-уровневый стакан-привод на Canvas (без нагрузки на ОЗУ/CPU).
"""
import tkinter as tk
from tkinter import messagebox, ttk

from tools import market_router as mr
from tools import paper_engine as pe

BG, BG2, BG3 = "#14161a", "#1c1f26", "#262b35"
FG, MUTED, ACCENT = "#e6e8ec", "#8b92a0", "#4ea1ff"
GREEN, RED, YELLOW = "#3fb950", "#f85149", "#d29922"
FONT, FONT_B, FONT_MONO = ("Segoe UI", 9), ("Segoe UI", 9, "bold"), ("Consolas", 9)

def build_mini_dom(app, parent):
    box = tk.Frame(parent, bg=BG2, width=270)
    box.pack_propagate(False)

    hbar = tk.Frame(box, bg=BG3)
    hbar.pack(fill="x", padx=2, pady=2)
    tk.Label(hbar, text="Привод:", bg=BG3, fg=FG, font=FONT_B).pack(side="left", padx=4)
    app.dom_leg_var = tk.StringVar(value="A")
    tk.Radiobutton(hbar, text="Нога A", variable=app.dom_leg_var, value="A",
                   command=lambda: refresh_mini_dom(app), bg=BG3, fg=FG, selectcolor=BG,
                   activebackground=BG3, activeforeground=FG, font=FONT).pack(side="left", padx=2)
    tk.Radiobutton(hbar, text="Нога B", variable=app.dom_leg_var, value="B",
                   command=lambda: refresh_mini_dom(app), bg=BG3, fg=FG, selectcolor=BG,
                   activebackground=BG3, activeforeground=FG, font=FONT).pack(side="left", padx=2)

    app.dom_title_lbl = tk.Label(box, text="—", bg=BG2, fg=ACCENT, font=FONT_MONO, anchor="w")
    app.dom_title_lbl.pack(fill="x", padx=4, pady=(2, 0))

    cv = tk.Canvas(box, bg=BG, highlightthickness=0, height=340)
    cv.pack(fill="both", expand=True, padx=4, pady=4)
    app.dom_canvas = cv

    # Панель быстрых ручных заявок (тест на acc_main)
    b1 = tk.Frame(box, bg=BG2)
    b1.pack(fill="x", padx=4, pady=(0, 2))
    tk.Button(b1, text="Купить 1", command=lambda: _dom_market(app, "buy"),
              bg="#254e2b", fg="white", relief="flat", font=FONT, padx=6, pady=2).pack(side="left", fill="x", expand=True, padx=1)
    tk.Button(b1, text="Продать 1", command=lambda: _dom_market(app, "sell"),
              bg="#5a2a2a", fg="white", relief="flat", font=FONT, padx=6, pady=2).pack(side="left", fill="x", expand=True, padx=1)

    b2 = tk.Frame(box, bg=BG2)
    b2.pack(fill="x", padx=4, pady=(0, 4))
    tk.Button(b2, text="Лимит Bid", command=lambda: _dom_limit(app, "buy"),
              bg=BG3, fg=GREEN, relief="flat", font=FONT, padx=4, pady=2).pack(side="left", fill="x", expand=True, padx=1)
    tk.Button(b2, text="Лимит Ask", command=lambda: _dom_limit(app, "sell"),
              bg=BG3, fg=RED, relief="flat", font=FONT, padx=4, pady=2).pack(side="left", fill="x", expand=True, padx=1)
    tk.Button(b2, text="Закрыть", command=lambda: _dom_close(app),
              bg=BG3, fg=FG, relief="flat", font=FONT, padx=4, pady=2).pack(side="left", fill="x", expand=True, padx=1)

    app.dom_frame = box
    return box
def _active_dom_symbol(app):
    try:
        from tools import spread_chart_ui as scu
        pair = scu._selected_pair(app)
        if not pair:
            return None
        la, lb = scu._resolve_legs(pair)
        leg = app.dom_leg_var.get() if hasattr(app, "dom_leg_var") else "A"
        return la if leg == "A" else lb
    except Exception:
        return None

def _ensure_dom_robot(sym):
    st = pe.load_settings()
    for r in st.get("robots") or []:
        if r.get("strategy") == "manual_dom" and (r.get("ticker") or "").upper() == sym:
            return r["id"]
    ok, rid = pe.create_robot(f"Привод {sym}", "manual_dom", sym, account_id="acc_main", side="buy")
    if ok:
        pe.start_robot(rid)
        return rid
    return None

def _dom_market(app, side):
    sym = _active_dom_symbol(app)
    if not sym:
        return
    rid = _ensure_dom_robot(sym)
    if not rid:
        messagebox.showerror("Привод", f"Не удалось создать слот для {sym}", parent=app.root)
        return
    st = pe.load_settings()
    for r in st.get("robots") or []:
        if r["id"] == rid:
            r["side"] = side
    pe.save_settings(st)
    ok, err = pe.open_position(rid, 1, reason="mini_dom_mkt")
    if not ok:
        messagebox.showwarning("Отказ", str(err), parent=app.root)
    refresh_mini_dom(app)

def _dom_limit(app, side):
    sym = _active_dom_symbol(app)
    if not sym:
        return
    bp = mr.get_best_prices(sym)
    if not bp:
        messagebox.showwarning("Привод", f"Нет котировок по {sym}", parent=app.root)
        return
    rid = _ensure_dom_robot(sym)
    if not rid:
        return
    px = bp["best_bid"] if side == "buy" else bp["best_ask"]
    oid, err = pe.place_limit_order(rid, side, 1, px, reason="mini_dom_lim")
    if err:
        messagebox.showwarning("Отказ", str(err), parent=app.root)
    refresh_mini_dom(app)

def _dom_close(app):
    sym = _active_dom_symbol(app)
    if not sym:
        return
    rid = _ensure_dom_robot(sym)
    if rid:
        pe.cancel_robot_orders(rid)
        pe.close_position(rid, reason="mini_dom_close")
    refresh_mini_dom(app)

def refresh_mini_dom(app):
    cv = getattr(app, "dom_canvas", None)
    if cv is None:
        return
    cv.delete("all")
    w = max(cv.winfo_width(), 240)
    h = max(cv.winfo_height(), 260)
    sym = _active_dom_symbol(app)
    if not sym:
        return
    bp = mr.get_best_prices(sym)
    if hasattr(app, "dom_title_lbl"):
        tag_book = "стакан" if (bp and bp.get("has_book")) else "лента"
        app.dom_title_lbl.config(text=f"{sym} ({tag_book})")
    if not bp:
        cv.create_text(w // 2, h // 2, text=f"Нет данных по {sym}", fill=MUTED, font=FONT)
        return

    asks = list(reversed((bp.get("asks") or [])[:8]))
    bids = list((bp.get("bids") or [])[:8])
    rows = [("ask", float(p), int(v)) for p, v in asks] + [("bid", float(p), int(v)) for p, v in bids]
    if not rows:
        return

    # Активные лимитки по этому тикеру
    lim_map = {}
    for od in pe.load_settings().get("open_orders") or []:
        if od.get("status") == "open" and (od.get("symbol") or "").upper() == sym:
            p_key = round(float(od.get("price") or 0), 6)
            lim_map[p_key] = lim_map.get(p_key, 0) + int(od.get("qty") or 0)

    vols = [v for _, _, v in rows] or [1]
    avg_v = sum(vols) / len(vols)
    max_v = max(max(vols), 1)
    row_h = max(16, (h - 10) // max(len(rows), 1))

    for i, (kind, px, vol) in enumerate(rows):
        y1 = 4 + i * row_h
        y2 = y1 + row_h - 1
        bar_w = int((vol / max_v) * (w - 16))
        is_big = vol >= avg_v * 2.5 and vol > 1
        bg_col = ("#4a1f24" if is_big else "#2b191c") if kind == "ask" else ("#1d4528" if is_big else "#172b1e")
        fg_col = RED if kind == "ask" else GREEN
        cv.create_rectangle(w - 8 - bar_w, y1, w - 8, y2, fill=bg_col, outline="")
        cv.create_text(10, (y1 + y2) // 2, text=f"{px}", fill=fg_col, anchor="w", font=FONT_MONO)
        cv.create_text(w - 12, (y1 + y2) // 2, text=f"{vol}", fill=YELLOW if is_big else FG, anchor="e", font=FONT_MONO)
        lq = lim_map.get(round(px, 6), 0)
        if lq:
            cv.create_text(w // 2, (y1 + y2) // 2, text=f"[L:{lq}]", fill=ACCENT, font=("Consolas", 8, "bold"))
