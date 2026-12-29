# -*- coding: utf-8 -*-
import json
import tkinter as tk
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from tools import paper_engine as pe
from tools import spread_chart_ui as scu

BASE = Path(__file__).resolve().parent.parent
BG, BG2, BG3 = "#14161a", "#1c1f26", "#262b35"
FG, MUTED, ACCENT = "#e6e8ec", "#8b92a0", "#4ea1ff"
GREEN, RED, YELLOW = "#3fb950", "#f85149", "#d29922"
FONT, FONT_B, FONT_MONO = ("Segoe UI", 9), ("Segoe UI", 9, "bold"), ("Consolas", 9)

def infobar_dd_events(events):
    try:
        for acc in pe.load_settings().get("accounts", []):
            eq = pe.account_equity(acc.get("id"))
            if not eq:
                continue
            dd = float(eq.get("drawdown_pct") or 0)
            lim = float(eq.get("max_drawdown_pct") or 10)
            nm = acc.get("name") or acc.get("id")
            if acc.get("status") != "active" or dd >= lim:
                events.append((3, f"STOP СЧЁТ {nm}: просадка {dd:.2f}% (лимит {lim:.0f}%)", RED))
            elif dd >= lim * 0.8:
                events.append((2, f"ВНИМАНИЕ {nm}: просадка {dd:.2f}% / {lim:.0f}%", YELLOW))
    except Exception:
        pass

    scu.infobar_spread_events(events)

def build_pult_robots(app, parent):
    rbar = tk.Frame(parent, bg=BG)
    rbar.pack(fill="x", padx=6, pady=(6, 2))
    tk.Label(rbar, text="Роботы (бумага):", bg=BG, fg=ACCENT, font=FONT_B).pack(side="left", padx=(0, 6))
    app.pult_eq_lbl = tk.Label(rbar, text="Счёт: —", bg=BG, fg=FG, font=FONT_MONO)
    app.pult_eq_lbl.pack(side="left", padx=6)

    tk.Button(rbar, text="⏹ Стоп", command=lambda: _pult_stop(app),
              bg="#5a2a2a", fg="white", relief="flat", font=FONT, padx=8, pady=2).pack(side="right", padx=2)
    tk.Button(rbar, text="⇄ Перевернуть", command=lambda: _pult_toggle(app),
              bg=BG3, fg=FG, relief="flat", font=FONT, padx=8, pady=2).pack(side="right", padx=2)
    tk.Button(rbar, text="🔴 Закрыть позу", command=lambda: _pult_close(app),
              bg=BG3, fg="white", relief="flat", font=FONT, padx=8, pady=2).pack(side="right", padx=2)
    tk.Button(rbar, text="🟢 Тест вход (1)", command=lambda: _pult_open(app),
              bg="#254e2b", fg="white", relief="flat", font=FONT, padx=8, pady=2).pack(side="right", padx=2)

    cols = ("name", "account", "ticker", "side", "status", "pos", "pnl", "dd")
    tv = ttk.Treeview(parent, columns=cols, show="headings", height=5)
    for c, ttl, w in [("name", "Робот", 150), ("account", "Счёт", 95), ("ticker", "Тикер", 75),
                      ("side", "Сторона", 70), ("status", "Статус", 105), ("pos", "Позиция", 140),
                      ("pnl", "PnL ₽", 90), ("dd", "Просадка счёта", 110)]:
        tv.heading(c, text=ttl)
        tv.column(c, width=w, anchor="center" if c != "name" else "w")
    tv.tag_configure("running", foreground=GREEN)
    tv.tag_configure("stopped", foreground=MUTED)
    tv.tag_configure("warn", foreground=YELLOW)
    tv.tag_configure("crit", foreground=RED)
    tv.bind(chr(60) + "Double-1" + chr(62), lambda e: _pult_dblclick(app))
    tv.pack(fill="x", padx=6, pady=(0, 4))
    app.pult_robots_tv = tv
def refresh_pult_robots(app):
    try:
        tv = getattr(app, "pult_robots_tv", None)
        if tv is None:
            return
        sel = tv.selection()
        sel_id = sel[0] if sel else None
        tv.delete(*tv.get_children())
        accs = pe.load_settings().get("accounts", [])
        eq_map = {a["id"]: (pe.account_equity(a["id"]) or {}) for a in accs}
        tot_eq = sum(float(v.get("equity") or 0) for v in eq_map.values())
        tot_fin = sum(float(v.get("realized") or 0) + float(v.get("unrealized") or 0) for v in eq_map.values())
        max_dd = max([float(v.get("drawdown_pct") or 0) for v in eq_map.values()] or [0.0])
        if hasattr(app, "pult_eq_lbl"):
            fg = RED if max_dd >= 10 else (YELLOW if max_dd >= 8 else FG)
            app.pult_eq_lbl.config(
                text=f"Счетов: {len(accs)} | Эквити: {tot_eq:.2f} ₽ | Финрез: {tot_fin:+.2f} ₽ | Макс. просадка: {max_dd:.2f}%",
                fg=fg)
        for r in pe.list_robots():
            st = r.get("status", "stopped")
            pos = r.get("position") or {}
            legs = r.get("legs") or {}
            if st != "running" and not pos.get("qty") and not legs:
                continue
            aid = r.get("account_id") or "acc_main"
            aeq = eq_map.get(aid) or {}
            dd = float(aeq.get("drawdown_pct") or 0)
            lim = float(aeq.get("max_drawdown_pct") or 10)
            if legs:
                pos_txt = " | ".join(f"{k}:{v['side'][0].upper()}{v['qty']}" for k, v in legs.items())
            else:
                pos_txt = f"{pos['side'].upper()} {pos['qty']} @ {pos['entry_price']}" if pos.get("qty") else "—"
            pnl = float(r.get("realized_pnl") or 0) + pe._unrealized(r)
            rside = (r.get("side") or "buy").lower()
            if r.get("strategy") == "pair_spread":
                legs_d = r.get("legs") or {}
                if legs_d:
                    side_lbl = " ".join(f"{k}{'▲' if v.get('side')=='buy' else '▼'}" for k, v in legs_d.items())
                else:
                    side_lbl = "⇄ ПАРА"
            else:
                side_lbl = ("▲ " + rside.upper()) if rside == "buy" else ("▼ " + rside.upper())
            tag = "crit" if (dd >= lim or pnl < -0.005) else ("warn" if dd >= lim * 0.8 else ("running" if pnl > 0.005 else "stopped"))
            tv.insert("", "end", iid=r["id"], tags=(tag,), values=(
                r.get("name"), aid, r.get("ticker"), side_lbl,
                st, pos_txt, f"{pnl:+.2f}", f"{dd:.2f}%"))
        if sel_id and tv.exists(sel_id):
            tv.selection_set(sel_id)
    except Exception as e:
        print("[paper_ui] refresh_pult_robots error:", e)

def _sel_robot(app):
    tv = getattr(app, "pult_robots_tv", None)
    if tv is None:
        return None
    sel = tv.selection()
    if sel:
        return sel[0]
    ch = tv.get_children()
    return ch[0] if len(ch) == 1 else None

def _pult_dblclick(app):
    rid = _sel_robot(app)
    if not rid:
        return
    r = pe.get_robot(rid)
    if not r:
        return
    if r.get("status") == "running":
        pe.stop_robot(rid)
        app._pult_log(f"Робот {rid} остановлен")
    else:
        ok, err = pe.start_robot(rid)
        app._pult_log(f"Робот {rid} запущен" if ok else f"Не запущен: {err}")
    refresh_pult_robots(app)
    if hasattr(app, "_robots_refresh"):
        app._robots_refresh()

def _pult_stop(app):
    rid = _sel_robot(app)
    if not rid:
        app._pult_log("Выбери робота в таблице")
        return
    pe.stop_robot(rid)
    app._pult_log(f"Робот {rid} остановлен")
    refresh_pult_robots(app)

def _pult_toggle(app):
    rid = _sel_robot(app)
    if not rid:
        app._pult_log("Выбери робота в таблице")
        return
    _, res = pe.toggle_robot_side(rid)
    app._pult_log(f"Переворот {rid}: {res}")
    refresh_pult_robots(app)

def _pult_open(app):
    rid = _sel_robot(app)
    if not rid:
        app._pult_log("Выбери робота в таблице")
        return
    r = pe.get_robot(rid)
    if r and r.get("strategy") == "pair_spread":
        from tools import pair_spread_runner as psr
        from tools import market_router as mr
        st = pe.load_settings()
        rb = next((x for x in st.get("robots") or [] if x.get("id") == rid), None)
        la, lb, _ = psr._resolve_pair_legs(rb)
        pa, pb = mr.get_last_price(la), mr.get_last_price(lb)
        sp = psr._calc_spread(pa, pb, (rb.get("params") or {}).get("mode", "diff_rub")) or 0.0
        delta = 1 if (rb.get("side") or "buy") == "buy" else -1
        rb["manual_hold"] = True
        ok, err = psr._add_both_legs(st, rb, la, lb, delta, sp)
        app._pult_log(f"Тест вход пара {la}/{lb}: OK" if ok else f"Ошибка пары: {err}")
    else:
        ok, err = pe.open_position(rid, 1, reason="pult_test")
        app._pult_log("Вход 1 лот: OK" if ok else f"Вход ошибка: {err}")
    refresh_pult_robots(app)

def _pult_close(app):
    rid = _sel_robot(app)
    if not rid:
        app._pult_log("Выбери робота в таблице")
        return
    r = pe.get_robot(rid)
    if r and r.get("strategy") == "pair_spread":
        from tools import pair_spread_runner as psr
        st = pe.load_settings()
        rb = next((x for x in st.get("robots") or [] if x.get("id") == rid), None)
        rb["manual_hold"] = False
        ok, err = psr._close_both_legs(st, rb, "pult_test")
        app._pult_log("Закрытие пары: OK" if ok else f"Закрытие ошибка: {err}")
    else:
        ok, err = pe.close_position(rid, reason="pult_test")
        app._pult_log("Закрытие: OK" if ok else f"Закрытие ошибка: {err}")
    refresh_pult_robots(app)
def build_trade_tab(app):
    f = ttk.Frame(app.nb)
    top = tk.Frame(f, bg=BG)
    top.pack(fill="x", padx=6, pady=(6, 2))
    tk.Label(top, text="Счёт:", bg=BG, fg=MUTED, font=FONT).pack(side="left", padx=(2, 4))
    app.trade_acc_var = tk.StringVar(value="Все счета")
    app.trade_acc_cb = ttk.Combobox(top, textvariable=app.trade_acc_var, state="readonly", width=18, font=FONT)
    app.trade_acc_cb.pack(side="left", padx=(0, 8))
    app.trade_acc_cb.bind(chr(60)*2 + "ComboboxSelected" + chr(62)*2, lambda e: refresh_trade_tab(app))
    app.trade_summary_lbl = tk.Label(top, text="—", bg=BG, fg=FG, font=FONT_B, anchor="w")
    app.trade_summary_lbl.pack(side="left", padx=2)
    tk.Button(top, text="💰 Депозит / Сброс", command=lambda: _edit_deposit(app),
              bg=BG3, fg=FG, relief="flat", font=FONT, padx=8, pady=3).pack(side="right", padx=2)
    tk.Button(top, text="➕ Новый счёт", command=lambda: _new_account(app),
              bg="#254e2b", fg="white", relief="flat", font=FONT, padx=8, pady=3).pack(side="right", padx=2)
    tk.Button(top, text="Зафиксировать сессию (итог)", command=lambda: _finalize(app),
              bg="#1f4e78", fg="white", relief="flat", font=FONT, padx=8, pady=3).pack(side="right", padx=2)
    tk.Button(top, text="⟳ Обновить", command=lambda: refresh_trade_tab(app),
              bg=BG3, fg=FG, relief="flat", font=FONT, padx=8, pady=3).pack(side="right", padx=2)

    fbar = tk.Frame(f, bg=BG)
    fbar.pack(fill="x", padx=6, pady=(2, 2))
    tk.Label(fbar, text="Робот:", bg=BG, fg=MUTED, font=FONT).pack(side="left", padx=(2, 4))
    app.trade_rob_var = tk.StringVar(value="Все роботы")
    app.trade_rob_cb = ttk.Combobox(fbar, textvariable=app.trade_rob_var, state="readonly", width=26, font=FONT)
    app.trade_rob_cb.pack(side="left", padx=(0, 8))
    app.trade_rob_cb.bind("<<ComboboxSelected>>", lambda e: refresh_trade_tab(app))
    tk.Label(fbar, text="Тикер:", bg=BG, fg=MUTED, font=FONT).pack(side="left", padx=(0, 4))
    app.trade_sym_var = tk.StringVar(value="Все тикеры")
    app.trade_sym_cb = ttk.Combobox(fbar, textvariable=app.trade_sym_var, state="readonly", width=14, font=FONT)
    app.trade_sym_cb.pack(side="left", padx=(0, 10))
    app.trade_sym_cb.bind("<<ComboboxSelected>>", lambda e: refresh_trade_tab(app))
    app.trade_deals_group = tk.StringVar(value="flat")
    tk.Radiobutton(fbar, text="Лента сделок", variable=app.trade_deals_group, value="flat",
                   command=lambda: refresh_trade_tab(app), bg=BG, fg=FG, selectcolor=BG3, font=FONT).pack(side="left", padx=2)
    tk.Radiobutton(fbar, text="Группировка (Робот + Тикер)", variable=app.trade_deals_group, value="group",
                   command=lambda: refresh_trade_tab(app), bg=BG, fg=FG, selectcolor=BG3, font=FONT).pack(side="left", padx=4)
    tk.Button(fbar, text="Сброс фильтров", command=lambda: (app.trade_rob_var.set("Все роботы"), app.trade_sym_var.set("Все тикеры"), refresh_trade_tab(app)),
              bg=BG3, fg=FG, relief="flat", font=FONT, padx=6, pady=1).pack(side="right", padx=2)

    tnb = ttk.Notebook(f)
    tnb.pack(fill="both", expand=True, padx=6, pady=4)

    t1 = ttk.Frame(tnb)
    dcols = ("closed_at", "robot", "symbol", "side", "qty", "entry", "exit", "gross", "comm", "net", "reason")
    app.trade_deals_tv = ttk.Treeview(t1, columns=dcols, show="headings")
    for c, ttl, w in [("closed_at", "Закрыто / Сделок", 145), ("robot", "Робот", 155), ("symbol", "Тикер", 80),
                      ("side", "Сторона", 70), ("qty", "Лот", 55), ("entry", "Вход", 85),
                      ("exit", "Выход", 85), ("gross", "Грязн. ₽", 85), ("comm", "Ком. ₽", 75),
                      ("net", "Чист. ₽", 85), ("reason", "Причина / Итог", 115)]:
        app.trade_deals_tv.heading(c, text=ttl)
        app.trade_deals_tv.column(c, width=w, anchor="center" if c not in ("closed_at", "robot", "reason") else "w")
    app.trade_deals_tv.tag_configure("pos", foreground=GREEN)
    app.trade_deals_tv.tag_configure("neg", foreground=RED)
    app.trade_deals_tv.pack(fill="both", expand=True, padx=4, pady=4)
    tnb.add(t1, text="Сделки")

    t2 = ttk.Frame(tnb)
    app.trade_pos_summary = tk.Label(t2, text="Открытые позиции по тикерам: —", bg=BG3, fg=ACCENT, font=FONT_MONO, anchor="w", padx=8, pady=4)
    app.trade_pos_summary.pack(fill="x", padx=4, pady=(4, 0))
    pcols = ("robot", "symbol", "side", "qty", "entry", "last", "unreal", "opened_at")
    app.trade_pos_tv = ttk.Treeview(t2, columns=pcols, show="headings")
    for c, ttl, w in [("robot", "Робот / Контур", 180), ("symbol", "Тикер", 85), ("side", "Сторона", 75),
                      ("qty", "Лот", 60), ("entry", "Цена входа", 95), ("last", "Текущая", 95),
                      ("unreal", "Плавающий ₽", 110), ("opened_at", "Открыто", 150)]:
        app.trade_pos_tv.heading(c, text=ttl)
        app.trade_pos_tv.column(c, width=w, anchor="center" if c not in ("robot", "opened_at") else "w")
    app.trade_pos_tv.tag_configure("pos", foreground=GREEN)
    app.trade_pos_tv.tag_configure("neg", foreground=RED)
    app.trade_pos_tv.pack(fill="both", expand=True, padx=4, pady=4)
    tnb.add(t2, text="Позиции")

    t3 = ttk.Frame(tnb)
    acols = ("id", "name", "capital", "equity", "peak", "realized", "unreal", "dd_rub", "dd_pct", "status")
    app.trade_acc_tv = ttk.Treeview(t3, columns=acols, show="headings")
    for c, ttl, w in [("id", "ID", 85), ("name", "Счёт", 110), ("capital", "Депозит ₽", 95),
                      ("equity", "Эквити ₽", 95), ("peak", "Пик ₽", 95), ("realized", "Закрыто ₽", 90),
                      ("unreal", "Плавающий ₽", 90), ("dd_rub", "Просадка ₽", 90),
                      ("dd_pct", "Просадка %", 85), ("status", "Статус", 85)]:
        app.trade_acc_tv.heading(c, text=ttl)
        app.trade_acc_tv.column(c, width=w, anchor="center" if c not in ("id", "name") else "w")
    app.trade_acc_tv.pack(fill="both", expand=True, padx=4, pady=4)
    tnb.add(t3, text="Счета")

    t4 = ttk.Frame(tnb)
    sbar = tk.Frame(t4, bg=BG)
    sbar.pack(fill="x", padx=6, pady=4)
    app.trade_hist_mode = tk.StringVar(value="day")
    tk.Radiobutton(sbar, text="По дням", variable=app.trade_hist_mode, value="day",
                   command=lambda: _draw_hist(app), bg=BG, fg=FG, selectcolor=BG3,
                   activebackground=BG, activeforeground=FG, font=FONT).pack(side="left", padx=4)
    tk.Radiobutton(sbar, text="По месяцам", variable=app.trade_hist_mode, value="month",
                   command=lambda: _draw_hist(app), bg=BG, fg=FG, selectcolor=BG3,
                   activebackground=BG, activeforeground=FG, font=FONT).pack(side="left", padx=4)
    app.trade_period_lbl = tk.Label(sbar, text="Σ за период: 0.00 ₽", bg=BG, fg=ACCENT, font=FONT_B)
    app.trade_period_lbl.pack(side="right", padx=6)
    kpi = tk.Frame(t4, bg=BG3, padx=8, pady=5)
    kpi.pack(fill="x", padx=6, pady=(0, 4))
    app.trade_kpi_lbl = tk.Label(kpi, text="Закрыто: 0.00 ₽  |  Комиссии/Пейаут: 0.00 ₽  |  Плавающий: 0.00 ₽  |  Сделок: 0 (Винрейт: 0%)",
                                 bg=BG3, fg=FG, font=FONT_MONO, anchor="w")
    app.trade_kpi_lbl.pack(fill="x")

    split = tk.Frame(t4, bg=BG)
    split.pack(fill="both", expand=True, padx=6, pady=(0, 6))

    left_f = tk.Frame(split, bg=BG, width=380)
    left_f.pack(side="left", fill="y", padx=(0, 6))
    left_f.pack_propagate(False)
    app.trade_hist_tv = ttk.Treeview(left_f, columns=("period", "cnt", "gross", "comm", "net"), show="headings", height=10)
    for cid, htxt, wid, anc in [
        ("period", "Период", 85, "w"),
        ("cnt", "Сделок", 55, "center"),
        ("gross", "Грязн. ₽", 75, "e"),
        ("comm", "Расход ₽", 75, "e"),
        ("net", "Чист. ₽", 80, "e"),
    ]:
        app.trade_hist_tv.heading(cid, text=htxt)
        app.trade_hist_tv.column(cid, width=wid, anchor=anc)
    app.trade_hist_tv.tag_configure("pos", foreground=GREEN)
    app.trade_hist_tv.tag_configure("neg", foreground=RED)
    app.trade_hist_tv.pack(fill="both", expand=True)

    cv = tk.Canvas(split, bg=BG2, highlightthickness=0, height=240)
    cv.pack(side="right", fill="both", expand=True)
    cv.bind(chr(60) + "Configure" + chr(62), lambda e: _draw_hist(app))
    app.trade_hist_canvas = cv
    tnb.add(t4, text="Итоги")

    t5 = ttk.Frame(tnb)
    app.trade_moves_tv = ttk.Treeview(t5, columns=("ts", "acc", "robot", "kind", "msg"), show="headings", height=12)
    for cid, htxt, wid, anc in [
        ("ts", "Время", 145, "w"),
        ("acc", "Счёт", 95, "w"),
        ("robot", "Робот", 115, "w"),
        ("kind", "Действие", 110, "center"),
        ("msg", "Подробности движения (цена, лоты, остаток)", 520, "w"),
    ]:
        app.trade_moves_tv.heading(cid, text=htxt)
        app.trade_moves_tv.column(cid, width=wid, anchor=anc)
    app.trade_moves_tv.tag_configure("pos", foreground=GREEN)
    app.trade_moves_tv.tag_configure("neg", foreground=RED)
    app.trade_moves_tv.pack(fill="both", expand=True, padx=6, pady=6)
    tnb.add(t5, text="Движения")

    refresh_trade_tab(app)
    _loop(app)
    _pair_tick(app)
    bind_robots_dblclick(app)
    _attach_grid_btn(app)
    app.root.after(900, lambda: full_ui_sync(app, reason='startup'))
    from tools import robot_manage_ui as rmu
    rmu.bind_all_context_menus(app)
    app.tab_charts = scu.build_charts_tab(app)
    app.nb.add(app.tab_charts, text='Графики')
    from tools import tri_calc_ui as tcu
    app.tab_tri = tcu.build_tri_calc_tab(app)
    app.nb.add(app.tab_tri, text='Калькулятор связок')
    return f
def _pair_tick(app):
    try:
        from tools import pair_spread_runner as psr
        psr.step_all_pair_robots()
        from tools import funding_grid_runner as fgr
        fgr.step_all_funding_grids()
        from tools import funding_accrual as fa
        fa.process_daily_funding(getattr(app, '_fund_funding', None))
    except Exception as e:
        print("[pair_runner] error:", e)
    app.root.after(1500, lambda: _pair_tick(app))


def full_ui_sync(app, reason="startup"):
    try:
        from tools import market_router as mr
        if reason == "midnight":
            mr._FILE_CACHE.clear()
    except Exception:
        pass
    try:
        from tools import funding_accrual as fa
        fa.process_daily_funding(getattr(app, "_fund_funding", None))
    except Exception:
        pass
    try:
        refresh_trade_tab(app)
        refresh_pult_robots(app)
    except Exception:
        pass
    try:
        if hasattr(app, "_robots_refresh"):
            app._robots_refresh()
    except Exception:
        pass
    try:
        from tools import spread_chart_ui as scu
        scu.refresh_charts_tab(app)
    except Exception:
        pass
    try:
        from tools import tri_calc_ui as tcu
        if hasattr(app, "tri_sym_vars"):
            tcu._recalc_from_leg(app, 0)
    except Exception:
        pass
    try:
        if hasattr(app, "_fund_draw_hist"):
            app._fund_draw_hist()
    except Exception:
        pass

def _loop(app):
    try:
        cur_day = datetime.now().strftime("%Y-%m-%d")
        prev_day = getattr(app, "_paper_last_day", None)
        if prev_day is None:
            app._paper_last_day = cur_day
        elif cur_day != prev_day:
            app._paper_last_day = cur_day
            for a in (pe.load_settings().get("accounts") or []):
                pe.append_equity_snapshot(a.get("id"))
            full_ui_sync(app, reason="midnight")
        elif hasattr(app, "tab_trade") and app.nb.index("current") == app.nb.index(app.tab_trade):
            refresh_trade_tab(app)
    except Exception:
        pass
    app.root.after(4000, lambda: _loop(app))

def _selected_acc_id(app):
    val = app.trade_acc_var.get() if hasattr(app, "trade_acc_var") else "Все счета"
    if not val or val == "Все счета":
        return None
    return val.split(" ")[0].strip()

def _edit_deposit(app):
    aid = _selected_acc_id(app) or "acc_main"
    acc = pe.get_account(aid)
    if not acc:
        return
    cur = float(acc.get("capital") or 35000.0)
    val = simpledialog.askfloat(
        "Депозит счёта",
        f"Счёт {acc.get('name')} ({aid}). Новый депозит (₽):",
        initialvalue=cur, minvalue=100.0, parent=app.root
    )
    if val is None:
        return
    st = pe.load_settings()
    for a in st.get("accounts", []):
        if a["id"] == aid:
            a["capital"] = round(float(val), 2)
            a["peak_capital"] = round(float(val), 2)
            a["status"] = "active"
            a["stop_until"] = None
    for r in st.get("robots", []):
        if r.get("account_id") == aid:
            r["realized_pnl"] = 0.0
            r["position"] = None
    pe.save_settings(st)
    pe.write_event(aid, None, "deposit_reset", f"new_capital={val}")
    refresh_trade_tab(app)
    refresh_pult_robots(app)

def _new_account(app):
    name = simpledialog.askstring("Новый счёт", "Название счёта (например, ED спред):", parent=app.root)
    if not name:
        return
    cap = simpledialog.askfloat("Новый счёт", "Стартовый депозит (₽):", initialvalue=35000.0, minvalue=100.0, parent=app.root)
    if not cap:
        return
    aid = pe.create_account(name.strip(), cap)
    pe.write_event(aid, None, "open_account", f"{name.strip()} capital={cap}")
    refresh_trade_tab(app)
    refresh_pult_robots(app)

def _finalize(app):
    aid = _selected_acc_id(app) or "acc_main"
    res = pe.finalize_session(aid)
    if res:
        nl = chr(10)
        msg = f"Счёт: {aid}{nl}Gross: {res['gross']:+.2f} ₽{nl}Payout (15%): {res['payout']:.2f} ₽{nl}Net в депозит: {res['net']:+.2f} ₽"
        messagebox.showinfo("Итог сессии", msg)
    refresh_trade_tab(app)
    refresh_pult_robots(app)

def refresh_trade_tab(app):
    try:
        pdir = BASE / "data" / "paper"
        accs = list(pe.load_settings().get("accounts") or ())
        if hasattr(app, "trade_acc_cb"):
            opts = ["Все счета"] + [f"{a['id']} ({a.get('name')})" for a in accs]
            app.trade_acc_cb["values"] = opts
            if app.trade_acc_var.get() not in opts:
                app.trade_acc_var.set("Все счета")
        sel_aid = _selected_acc_id(app)

        if hasattr(app, "trade_acc_tv"):
            app.trade_acc_tv.delete(*app.trade_acc_tv.get_children())
            tot_eq = tot_fin = 0.0
            for a in accs:
                eq = pe.account_equity(a["id"]) or {}
                app.trade_acc_tv.insert("", "end", values=(
                    a["id"], a.get("name"), f"{eq.get('capital', 0):.2f}",
                    f"{eq.get('equity', 0):.2f}", f"{eq.get('peak', 0):.2f}",
                    f"{eq.get('realized', 0):+.2f}", f"{eq.get('unrealized', 0):+.2f}",
                    f"{eq.get('drawdown_rub', 0):.2f}", f"{eq.get('drawdown_pct', 0):.2f}%",
                    a.get("status", "active")))
                if sel_aid is None or a["id"] == sel_aid:
                    tot_eq += float(eq.get("equity") or 0)
                    tot_fin += float(eq.get("realized") or 0) + float(eq.get("unrealized") or 0)
            if hasattr(app, "trade_summary_lbl"):
                if sel_aid:
                    eq = pe.account_equity(sel_aid) or {}
                    app.trade_summary_lbl.config(
                        text=f"Эквити: {tot_eq:.2f} ₽ | Финрез: {tot_fin:+.2f} ₽ | Просадка: {eq.get('drawdown_pct', 0):.2f}% / {eq.get('max_drawdown_pct', 10):.0f}%")
                else:
                    app.trade_summary_lbl.config(
                        text=f"Все счета ({len(accs)}) | Общее эквити: {tot_eq:.2f} ₽ | Общий финрез: {tot_fin:+.2f} ₽")

        all_robs = pe.list_robots(sel_aid)
        rob_names = {r["id"]: f"{r.get('name')} ({r['id']})" for r in all_robs}
        sel_rob = None
        if hasattr(app, "trade_rob_cb"):
            ropts = ["Все роботы"] + [rob_names[r["id"]] for r in all_robs]
            app.trade_rob_cb["values"] = ropts
            if app.trade_rob_var.get() not in ropts:
                app.trade_rob_var.set("Все роботы")
            rv = app.trade_rob_var.get()
            if rv != "Все роботы" and "(" in rv and rv.endswith(")"):
                sel_rob = rv.rsplit("(", 1)[1][:-1]
        sel_sym = None
        syms_seen = set()
        for r in all_robs:
            if r.get("ticker"): syms_seen.add(r["ticker"])
            for k in ("leg_a", "leg_b"):
                lg = r.get(k) or {}
                if lg.get("symbol"): syms_seen.add(lg["symbol"])

        if hasattr(app, "trade_pos_tv"):
            app.trade_pos_tv.delete(*app.trade_pos_tv.get_children())
            pos_rows = []
            net_by_sym = {}
            for r in all_robs:
                rlabel = rob_names.get(r["id"], r["id"])
                pos = r.get("position") or {}
                if pos.get("qty"):
                    sym = (r.get("ticker") or "").upper()
                    q = int(pos.get("qty") or 0)
                    sd = (pos.get("side") or "buy").lower()
                    net_by_sym[sym] = net_by_sym.get(sym, 0) + (q if sd == "buy" else -q)
                    lp = pe._last_price(sym)
                    unr = pe._unrealized(r)
                    pos_rows.append((r["id"], rlabel, sym, sd, q, pos.get("entry_price"), lp, unr, pos.get("opened_at", "")))
                for lk in ("leg_a", "leg_b"):
                    lg = r.get(lk) or {}
                    if lg.get("qty"):
                        sym = (lg.get("symbol") or "").upper()
                        q = int(lg.get("qty") or 0)
                        sd = (lg.get("side") or "buy").lower()
                        net_by_sym[sym] = net_by_sym.get(sym, 0) + (q if sd == "buy" else -q)
                        lp = pe._last_price(sym)
                        ep = float(lg.get("entry_price") or 0)
                        unr = pe._leg_pnl(sym, sd, q, ep, lp) if hasattr(pe, "_leg_pnl") and lp else 0.0
                        pos_rows.append((r["id"], rlabel, sym, sd, q, ep, lp, unr, lg.get("opened_at") or r.get("started_at", "")))
            for a in accs:
                if sel_aid and a["id"] != sel_aid: continue
                for sym, pinfo in (a.get("positions") or {}).items():
                    q = int((pinfo.get("qty") if isinstance(pinfo, dict) else pinfo) or 0)
                    if not q: continue
                    sym_u = sym.upper()
                    sd = (pinfo.get("side") if isinstance(pinfo, dict) else ("buy" if q > 0 else "sell")).lower()
                    net_by_sym[sym_u] = net_by_sym.get(sym_u, 0) + abs(q) * (1 if sd == "buy" else -1)
                    lp = pe._last_price(sym_u)
                    ep = float(pinfo.get("entry_price") or 0) if isinstance(pinfo, dict) else 0.0
                    pos_rows.append(("manual", f"[Ручная] {a.get('name', a['id'])}", sym_u, sd, abs(q), ep, lp, 0.0, ""))
            if hasattr(app, "trade_pos_summary"):
                if net_by_sym:
                    parts = [f"{s}: {v:+d} ({'BUY ' + str(v) if v > 0 else 'SELL ' + str(abs(v))})" for s, v in sorted(net_by_sym.items()) if v != 0]
                    app.trade_pos_summary.config(text="Открытые позиции по тикерам: " + ("  |  ".join(parts) if parts else "нет открытых позиций"))
                else:
                    app.trade_pos_summary.config(text="Открытые позиции по тикерам: нет открытых позиций")
            cur_sym_f = app.trade_sym_var.get() if hasattr(app, "trade_sym_var") else "Все тикеры"
            sel_sym = None if cur_sym_f == "Все тикеры" else cur_sym_f
            for rid_r, rlabel, sym, sd, q, ep, lp, unr, oat in pos_rows:
                if sel_rob and rid_r != sel_rob: continue
                if sel_sym and sym != sel_sym: continue
                ptag = "pos" if unr > 0.005 else ("neg" if unr < -0.005 else "")
                app.trade_pos_tv.insert("", "end", tags=(ptag,), values=(
                    rlabel, sym, ("▲ BUY" if sd == "buy" else "▼ SELL"), q,
                    ep if ep else "—", lp if lp else "—", f"{unr:+.2f}", str(oat)[:19].replace("T", " ")))

        if hasattr(app, "trade_deals_tv"):
            app.trade_deals_tv.delete(*app.trade_deals_tv.get_children())
            tf = pdir / "trades.jsonl"
            deals = []
            if tf.exists():
                for line in reversed(tf.read_text(encoding="utf-8", errors="ignore").splitlines()[-400:]):
                    try: d = json.loads(line)
                    except Exception: continue
                    if sel_aid and d.get("account_id") != sel_aid: continue
                    if d.get("symbol"): syms_seen.add(str(d["symbol"]).upper())
                    if sel_rob and d.get("robot_id") != sel_rob: continue
                    if sel_sym and str(d.get("symbol") or "").upper() != sel_sym: continue
                    deals.append(d)
            gmode = app.trade_deals_group.get() if hasattr(app, "trade_deals_group") else "flat"
            if gmode == "group":
                grp = OrderedDict()
                for d in deals:
                    rk = d.get("robot_id") or "manual"
                    sk = str(d.get("symbol") or "").upper()
                    rec = grp.setdefault((rk, sk), {"cnt": 0, "qty": 0, "gross": 0.0, "comm": 0.0, "net": 0.0})
                    rec["cnt"] += 1
                    rec["qty"] += int(d.get("qty") or 0)
                    rec["gross"] += float(d.get("gross") or 0.0)
                    rec["comm"] += float(d.get("commission") or 0.0)
                    rec["net"] += float(d.get("net") or 0.0)
                for (rk, sk), rec in grp.items():
                    dtag = "pos" if rec["net"] > 0.005 else ("neg" if rec["net"] < -0.005 else "")
                    app.trade_deals_tv.insert("", "end", tags=(dtag,), values=(
                        f"Сделок: {rec['cnt']}", rob_names.get(rk, rk), sk, "ИТОГО", rec["qty"],
                        "—", "—", f"{rec['gross']:+.2f}", f"{rec['comm']:.2f}", f"{rec['net']:+.2f}", "сводка"))
            else:
                for d in deals[:200]:
                    net = float(d.get("net") or 0)
                    dside = (d.get("side") or "").lower()
                    dtag = "pos" if net > 0.005 else ("neg" if net < -0.005 else "")
                    app.trade_deals_tv.insert("", "end", tags=(dtag,), values=(
                        (d.get("closed_at") or "").replace("T", " "),
                        rob_names.get(d.get("robot_id"), d.get("robot_id")), d.get("symbol"),
                        ("▲ BUY" if dside == "buy" else ("▼ SELL" if dside == "sell" else dside.upper())),
                        d.get("qty"), d.get("entry_price"), d.get("exit_price"),
                        f"{float(d.get('gross') or 0):+.2f}", f"{float(d.get('commission') or 0):.2f}",
                        f"{net:+.2f}", d.get("reason", "")))

        if hasattr(app, "trade_sym_cb"):
            sopts = ["Все тикеры"] + sorted(syms_seen)
            app.trade_sym_cb["values"] = sopts
            if app.trade_sym_var.get() not in sopts:
                app.trade_sym_var.set("Все тикеры")

        if hasattr(app, "trade_moves_tv"):
            app.trade_moves_tv.delete(*app.trade_moves_tv.get_children())
            ef = pdir / "events.jsonl"
            if ef.exists():
                for line in reversed(ef.read_text(encoding="utf-8", errors="ignore").splitlines()[-150:]):
                    try: ev = json.loads(line)
                    except Exception: continue
                    if sel_aid and ev.get("account_id") != sel_aid: continue
                    if sel_rob and ev.get("robot_id") != sel_rob: continue
                    msg_s = str(ev.get("msg") or "")
                    if sel_sym and sel_sym not in msg_s.upper() and str(ev.get("symbol") or "").upper() != sel_sym: continue
                    kd = str(ev.get("kind") or "")
                    if kd in ("params_updated", "session_finalized"): continue
                    tag_m = "pos" if kd in ("grid_tp", "pair_close", "pair_scalp_tp", "funding_accrual") else ("neg" if "sell" in kd or "reject" in kd or "stop" in kd else "")
                    app.trade_moves_tv.insert("", "end", tags=(tag_m,), values=(
                        str(ev.get("ts") or "")[:19].replace("T", " "),
                        ev.get("account_id") or "", rob_names.get(ev.get("robot_id"), ev.get("robot_id") or ""),
                        kd, msg_s))
        _draw_hist(app)
    except Exception as e:
        print("[paper_ui] refresh error:", e)
def _draw_hist(app):
    cv = getattr(app, "trade_hist_canvas", None)
    tv = getattr(app, "trade_hist_tv", None)
    if cv is None:
        return
    cv.delete("all")
    if tv is not None:
        tv.delete(*tv.get_children())

    w = max(cv.winfo_width(), 360)
    h = max(cv.winfo_height(), 220)
    mode = app.trade_hist_mode.get() if hasattr(app, "trade_hist_mode") else "day"
    sel_aid = _selected_acc_id(app)

    # Собираем статистику по дням/месяцам из trades.jsonl и sessions.jsonl
    by_period = OrderedDict()
    tot_gross = 0.0
    tot_comm = 0.0
    tot_net_closed = 0.0
    tot_deals = 0
    win_deals = 0

    tf = BASE / "data" / "paper" / "trades.jsonl"
    if tf.exists():
        for line in tf.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                d = json.loads(line)
            except Exception:
                continue
            if sel_aid and d.get("account_id") != sel_aid:
                continue
            dt = str(d.get("closed_at") or "")
            if len(dt) < 10:
                continue
            key = dt[:7] if mode == "month" else dt[5:10]
            rec = by_period.setdefault(key, {"cnt": 0, "gross": 0.0, "comm": 0.0, "net": 0.0})
            g = float(d.get("gross") or 0.0)
            c = float(d.get("commission") or 0.0)
            n = float(d.get("net") or 0.0)
            rec["cnt"] += 1
            rec["gross"] += g
            rec["comm"] += c
            rec["net"] += n
            tot_gross += g
            tot_comm += c
            tot_net_closed += n
            tot_deals += 1
            if n > 0:
                win_deals += 1

    # Добавляем плавающий результат текущей незакрытой сессии (*)
    accs = [pe.get_account(sel_aid)] if sel_aid else list(pe.load_settings().get("accounts") or ())
    cur_unreal = 0.0
    for a in accs:
        if not a:
            continue
        eq = pe.account_equity(a["id"]) or {}
        cur_unreal += float(eq.get("unrealized") or 0.0)

    today_str = datetime.now().strftime("%Y-%m-%d")
    tkey = (today_str[:7] if mode == "month" else today_str[5:10])
    if abs(cur_unreal) > 1e-6:
        rec_t = by_period.setdefault(tkey, {"cnt": 0, "gross": 0.0, "comm": 0.0, "net": 0.0})
        rec_t["net"] += cur_unreal

    winrate = (win_deals / tot_deals * 100.0) if tot_deals > 0 else 0.0
    if hasattr(app, "trade_kpi_lbl"):
        app.trade_kpi_lbl.config(
            text=f"Закрыто Net: {tot_net_closed:+.2f} ₽  |  Расходы (ком/пейаут): {tot_comm:.2f} ₽  |  Плавающий: {cur_unreal:+.2f} ₽  |  Сделок: {tot_deals} (Винрейт: {winrate:.0f}%)"
        )

    items = list(by_period.items())[-16:]
    total_period = sum(v["net"] for _, v in items)
    if hasattr(app, "trade_period_lbl"):
        app.trade_period_lbl.config(
            text=f"Σ за период (с учётом плавающего): {total_period:+.2f} ₽",
            fg=GREEN if total_period >= 0 else RED
        )

    if tv is not None:
        for k, v in reversed(items):
            lbl_k = f"{k} *" if (k == tkey and abs(cur_unreal) > 1e-6) else k
            tag = "pos" if v["net"] > 0.005 else ("neg" if v["net"] < -0.005 else "")
            tv.insert("", "end", tags=(tag,), values=(
                lbl_k, v["cnt"], f"{v['gross']:+.2f}", f"{v['comm']:.2f}", f"{v['net']:+.2f}"
            ))

    if not items:
        cv.create_text(w // 2, h // 2, text="Нет сделок за выбранный период", fill=MUTED, font=FONT)
        return

    left_m, right_m, top_m, bot_m = 56, w - 16, 20, h - 26
    mid_y = (top_m + bot_m) // 2
    max_abs = max(max(abs(v["net"]) for _, v in items), 1.0)
    half_h = max((bot_m - top_m) // 2 - 8, 20)

    # Горизонтальная сетка и подписи шкалы ₽ слева
    for mult, lbl in [(1.0, f"+{max_abs:.0f} ₽"), (0.5, f"+{max_abs * 0.5:.0f}"), (0.0, "0 ₽"), (-0.5, f"-{max_abs * 0.5:.0f}"), (-1.0, f"-{max_abs:.0f} ₽")]:
        yy = mid_y - mult * half_h
        cv.create_line(left_m, yy, right_m, yy, fill="#2c323d" if mult == 0 else "#20242c", dash=() if mult == 0 else (2, 3), width=1)
        cv.create_text(left_m - 6, yy, text=lbl, fill=MUTED, anchor="e", font=("Consolas", 8))

    plot_w = max(right_m - left_m, 60)
    slot_w = plot_w / len(items)
    bar_w = min(38, max(10, int(slot_w * 0.55)))

    for i, (k, v) in enumerate(items):
        val = v["net"]
        cx = left_m + slot_w * (i + 0.5)
        bh = max(2, int(abs(val) / max_abs * half_h))
        if val >= 0:
            y1, y2, col = mid_y - bh, mid_y, GREEN
            ty = y1 - 8
        else:
            y1, y2, col = mid_y, mid_y + bh, RED
            ty = y2 + 8
        cv.create_rectangle(cx - bar_w // 2, y1, cx + bar_w // 2, y2, fill=col, outline="")
        cv.create_text(cx, ty, text=f"{val:+.1f}", fill=col, font=("Consolas", 8, "bold"))
        lbl_x = f"{k}*" if (k == tkey and abs(cur_unreal) > 1e-6) else k
        cv.create_text(cx, bot_m + 12, text=lbl_x, fill=MUTED, font=("Consolas", 8))
def bind_robots_dblclick(app):
    tv = getattr(app, "robots_tv", None)
    if tv is None:
        return
    def _on_dbl(e):
        iid = tv.identify_row(e.y)
        if not iid:
            return
        tv.selection_set(iid)
        r = pe.get_robot(iid)
        if not r:
            return
        if r.get("status") == "running":
            pe.stop_robot(iid)
        else:
            pe.start_robot(iid)
        if hasattr(app, "_robots_refresh"):
            app._robots_refresh()
        refresh_pult_robots(app)
    tv.bind(chr(60) + "Double-1" + chr(62), _on_dbl)

def _create_funding_grid_dialog(app):
    accs = [a["id"] for a in (pe.load_settings().get("accounts") or [])] or ["acc_main"]
    aid = simpledialog.askstring("Пипсовщик фандинга", f"Счёт из {accs}:", initialvalue=accs[0], parent=app.root)
    if not aid:
        return
    sym = simpledialog.askstring("Инструмент", "Вечный фьючерс (например CNYRUBF):", initialvalue="CNYRUBF", parent=app.root)
    if not sym:
        return
    step_p = simpledialog.askinteger("Шаг набора", "Продавать 1 лот каждые N пунктов вверх (выгодный мин. 5):", initialvalue=10, minvalue=5, parent=app.root)
    tp_p = simpledialog.askinteger("Тейк откупа", "Откупать лот при снижении на N пунктов (выгодный мин. 5):", initialvalue=10, minvalue=5, parent=app.root)
    if not step_p or not tp_p:
        return
    params = {
        "step_pts": int(step_p), "tp_pts": int(tp_p), "max_lots": 10,
        "base_core_lots": 1, "max_core_lots": 5, "profit_per_core_rub": 150.0,
        "allow_reversal": False,
    }
    ok, res = pe.create_robot(f"Фандинг-сетка {sym.upper()}", "funding_grid", sym.upper(), account_id=aid.strip(), params=params, side="sell")
    if ok:
        if hasattr(app, "_robots_refresh"):
            app._robots_refresh()
        refresh_pult_robots(app)
        messagebox.showinfo("Готово", f"Создан пипсовщик {res} ({sym.upper()}). Запусти его двойным кликом или ПКМ.")
    else:
        messagebox.showerror("Ошибка", str(res))

def _attach_grid_btn(app):
    tab = getattr(app, "tab_robots", None)
    if tab is None:
        return
    bars = [w for w in tab.winfo_children() if isinstance(w, tk.Frame)]
    if bars:
        tk.Button(bars[0], text="💰 Пипсовщик фандинга", command=lambda: _create_funding_grid_dialog(app),
                  bg="#1f4e78", fg="white", relief="flat", font=FONT, padx=8, pady=4).pack(side="left", padx=2)

def _bind_pult_services_dblclick(app):
    pass
