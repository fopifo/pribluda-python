import json
# -*- coding: utf-8 -*-
"""
tools/tri_calc_ui.py — универсальный калькулятор 2-ногих и 3-ногих арбитражных связок.
"""
import tkinter as tk
from tkinter import messagebox, ttk

from tools import market_router as mr
from tools import paper_engine as pe

BG, BG2, BG3 = "#14161a", "#1c1f26", "#262b35"
FG, MUTED, ACCENT = "#e6e8ec", "#8b92a0", "#4ea1ff"
GREEN, RED, YELLOW = "#3fb950", "#f85149", "#d29922"
FONT, FONT_B, FONT_MONO = ("Segoe UI", 9), ("Segoe UI", 9, "bold"), ("Consolas", 9)

def _resolve_fut_token(tok):
    """Превращает 'FAM:ED:next' -> 'ED-6.27', 'FAM:CNY:cur' -> 'CNY-3.27' из futures_families.json."""
    if not str(tok).startswith("FAM:"):
        return str(tok).upper()
    _, fam, slot = str(tok).split(":", 2)
    fp = pe.DATA / "futures_families.json"
    if fp.exists():
        try:
            fcfg = (json.loads(fp.read_text(encoding="utf-8")).get("families") or {}).get(fam) or {}
            val = fcfg.get("next" if slot == "next" else "current")
            if val:
                return str(val).upper()
        except Exception:
            pass
    return f"{fam}-3.27"

def _preset_legs(pr):
    return tuple(_resolve_fut_token(x) for x in (pr.get("legs") or ()))

PRESETS_2 = {
    "Металлурги: Северсталь / ММК (CHMF / MAGN)": {"legs": ("CHMF", "MAGN"), "mode": "ratio_pct", "th": 0.60},
    "Металлурги: Северсталь / НЛМК (CHMF / NLMK)": {"legs": ("CHMF", "NLMK"), "mode": "ratio_pct", "th": 0.60},
    "Металлурги: НЛМК / ММК (NLMK / MAGN)": {"legs": ("NLMK", "MAGN"), "mode": "ratio_pct", "th": 0.60},
    "Мечел ао / ап (MTLR - MTLRP ₽)": {"legs": ("MTLR", "MTLRP"), "mode": "diff_rub", "th": 3.00},
    "Календарь Евро-Доллар (ED дальний / ближний %)": {"legs": ("FAM:ED:next", "FAM:ED:cur"), "mode": "ratio_pct", "th": 0.40},
    "Фандинг-арбитраж Юань (CNYRUBF - CNY ближний ₽)": {"legs": ("CNYRUBF", "FAM:CNY:cur"), "mode": "diff_rub", "th": 0.15},
    "Банки: Сбер ао / ап (SBER - SBERP ₽)": {"legs": ("SBER", "SBERP"), "mode": "diff_rub", "th": 2.00},
    "Нефтянка: Роснефть / Татнефть (ROSN / TATN %)": {"legs": ("ROSN", "TATN"), "mode": "ratio_pct", "th": 0.80},
}

PRESETS_3 = {
    "Валютный треугольник (Si / CNY / UCNY ближние)": {
        "legs": ("FAM:Si:cur", "FAM:CNY:cur", "FAM:UCNY:cur"),
        "hint_up": "Если Si > (CNY × UCNY): ▼ ПРОДАТЬ Si + ▲ КУПИТЬ CNY + ▲ КУПИТЬ UCNY",
        "hint_dn": "Если Si < (CNY × UCNY): ▲ КУПИТЬ Si + ▼ ПРОДАТЬ CNY + ▼ ПРОДАТЬ UCNY",
    },
    "Евро-Доллар-Юань (Eu / ED / Si ближние)": {
        "legs": ("FAM:Eu:cur", "FAM:ED:cur", "FAM:Si:cur"),
        "hint_up": "Если Eu > (ED × Si): ▼ ПРОДАТЬ Eu + ▲ КУПИТЬ ED + ▲ КУПИТЬ Si",
        "hint_dn": "Если Eu < (ED × Si): ▲ КУПИТЬ Eu + ▼ ПРОДАТЬ ED + ▼ ПРОДАТЬ Si",
    },
    "Золото-Доллар (GOLD / Si ближние + CNYRUBF)": {
        "legs": ("FAM:GOLD:cur", "FAM:Si:cur", "CNYRUBF"),
        "hint_up": "Если GOLD перегрето: ▼ ПРОДАТЬ GOLD + ▲ КУПИТЬ Si + ▲ КУПИТЬ CNYRUBF",
        "hint_dn": "Если GOLD перепродано: ▲ КУПИТЬ GOLD + ▼ ПРОДАТЬ Si + ▼ ПРОДАТЬ CNYRUBF",
    },
}

def _leg_metrics(sym):
    sym = (sym or "").strip().upper()
    spec = mr.get_spec(sym)
    px = mr.get_last_price(sym) or float(spec.get("ref_price") or 0.0)
    rub_pt = float(spec.get("rub_per_point") or 1.0)
    lot_sz = max(1, int(spec.get("lot_size") or 1))
    kind = spec.get("kind", "stock")
    notional = px * rub_pt if kind == "futures" else px * lot_sz
    im = float(spec.get("initial_margin") or 0.0)
    if im <= 0 and notional > 0:
        im = round(notional / (5.0 if kind == "futures" else 25.0), 2)
    return {
        "symbol": sym, "kind": kind, "price": px, "lot_size": lot_sz,
        "rub_pt": rub_pt, "notional": round(notional, 2), "im": round(im, 2),
    }
def _live_2leg_signal(s1, s2, mode, q1, q2):
    from tools import spread_chart_ui as scu
    _, _, series = scu.compute_pair_series({"leg_a": s1, "leg_b": s2, "mode": mode}, max_points=60)
    unit = "%" if mode == "ratio_pct" else " ₽"
    if not series:
        return (
            f"На +отклонение:  ▼ ПРОДАТЬ {q1} {s1}  +  ▲ КУПИТЬ {q2} {s2}",
            f"На −отклонение:  ▲ КУПИТЬ {q1} {s1}   +  ▼ ПРОДАТЬ {q2} {s2}",
            FG,
        )
    vals = [x[1] for x in series]
    cur = vals[-1]
    sma = sum(vals) / len(vals)
    diff = cur - sma
    if diff > 1e-6:
        now_txt = f"СЕЙЧАС ({cur:+.3f}{unit}, выше средней {sma:+.3f}{unit}):  ▼ ПРОДАТЬ {q1} {s1} (дорогой)  +  ▲ КУПИТЬ {q2} {s2} (дешёвый)"
        col = RED
    elif diff < -1e-6:
        now_txt = f"СЕЙЧАС ({cur:+.3f}{unit}, ниже средней {sma:+.3f}{unit}):  ▲ КУПИТЬ {q1} {s1} (дешёвый)  +  ▼ ПРОДАТЬ {q2} {s2} (дорогой)"
        col = GREEN
    else:
        now_txt = f"СЕЙЧАС ({cur:+.3f}{unit} на средней {sma:+.3f}{unit}): ожидание расхождения"
        col = YELLOW
    alt_txt = f"Правило: выше средней → ▼ ПРОДАТЬ {q1} {s1} + ▲ КУПИТЬ {q2} {s2}  |  ниже → ▲ КУПИТЬ {q1} {s1} + ▼ ПРОДАТЬ {q2} {s2}"
    return now_txt, alt_txt, col

def build_tri_calc_tab(app):
    f = ttk.Frame(app.nb)
    top = tk.Frame(f, bg=BG)
    top.pack(fill="x", padx=8, pady=(8, 4))

    app.calc_legs_mode = tk.IntVar(value=2)
    tk.Radiobutton(top, text="2 ноги (Парный)", variable=app.calc_legs_mode, value=2,
                   command=lambda: _switch_calc_mode(app), bg=BG, fg=ACCENT, selectcolor=BG3,
                   activebackground=BG, activeforeground=FG, font=FONT_B).pack(side="left", padx=(0, 6))
    tk.Radiobutton(top, text="3 ноги (Треугольник)", variable=app.calc_legs_mode, value=3,
                   command=lambda: _switch_calc_mode(app), bg=BG, fg=ACCENT, selectcolor=BG3,
                   activebackground=BG, activeforeground=FG, font=FONT_B).pack(side="left", padx=(0, 10))

    tk.Label(top, text="Шаблон:", bg=BG, fg=MUTED, font=FONT).pack(side="left", padx=(0, 4))
    app.tri_preset_var = tk.StringVar(value=list(PRESETS_2.keys())[0])
    cb = ttk.Combobox(top, textvariable=app.tri_preset_var, values=list(PRESETS_2.keys()), state="readonly", width=44, font=FONT)
    cb.pack(side="left", padx=(0, 6))
    app.tri_preset_cb = cb

    bbar = tk.Frame(f, bg=BG)
    bbar.pack(fill="x", padx=8, pady=(0, 4))
    tk.Button(bbar, text="⟳ Обновить цены", command=lambda: _recalc_from_leg(app, 0),
              bg=BG3, fg=FG, relief="flat", font=FONT, padx=8, pady=3).pack(side="left", padx=2)
    tk.Button(bbar, text="➕ Создать счёт под связку", command=lambda: _create_acc_for_tri(app),
              bg="#254e2b", fg="white", relief="flat", font=FONT, padx=8, pady=3).pack(side="left", padx=2)
    app.calc_chart_btn = tk.Button(bbar, text="📈 Открыть на графике", command=lambda: _open_pair_on_chart(app),
                                   bg=BG3, fg=ACCENT, relief="flat", font=FONT, padx=8, pady=3)
    app.calc_chart_btn.pack(side="left", padx=2)
    app.calc_bot_btn = tk.Button(bbar, text="🤖 Создать парного робота", command=lambda: _create_bot_from_calc(app),
                                 bg="#1f4e78", fg="white", relief="flat", font=FONT, padx=8, pady=3)
    app.calc_bot_btn.pack(side="left", padx=2)
    return _build_calc_body(app, f, cb)
def _build_calc_body(app, f, cb):
    grid_f = tk.Frame(f, bg=BG2, padx=10, pady=8)
    grid_f.pack(fill="x", padx=8, pady=4)

    headers = ["Нога", "Тикер (любой)", "Лотов (впиши)", "Лотность", "Цена", "Номинал 1 лота", "ГО 1 лота", "Итого номинал", "Итого ГО"]
    for c_i, h_txt in enumerate(headers):
        tk.Label(grid_f, text=h_txt, bg=BG2, fg=MUTED, font=FONT_B).grid(row=0, column=c_i, padx=5, pady=(0, 4), sticky="w")

    app.tri_sym_vars, app.tri_qty_vars, app.tri_row_lbls, app.tri_row_widgets = [], [], [], []
    app._tri_lock = False
    init_legs = PRESETS_2[list(PRESETS_2.keys())[0]]["legs"]

    for r_i in range(3):
        tk.Label(grid_f, text=f"Нога {r_i + 1}", bg=BG2, fg=ACCENT, font=FONT_B).grid(row=r_i + 1, column=0, padx=5, pady=3, sticky="w")
        sv = tk.StringVar(value=init_legs[r_i] if r_i < 2 else "")
        qv = tk.StringVar(value="1")
        e_sym = tk.Entry(grid_f, textvariable=sv, bg=BG3, fg=FG, insertbackground=FG, relief="flat", font=FONT_MONO, width=15)
        e_sym.grid(row=r_i + 1, column=1, padx=5, pady=3, sticky="w")
        e_qty = tk.Entry(grid_f, textvariable=qv, bg="#1f3524", fg="white", insertbackground="white", relief="flat", font=FONT_MONO, width=10)
        e_qty.grid(row=r_i + 1, column=2, padx=5, pady=3, sticky="w")
        lbls = [tk.Label(grid_f, text="—", bg=BG2, fg=FG, font=FONT_MONO) for _ in range(6)]
        for c_i, lb in enumerate(lbls):
            lb.grid(row=r_i + 1, column=c_i + 3, padx=5, pady=3, sticky="w")
        app.tri_sym_vars.append(sv)
        app.tri_qty_vars.append(qv)
        app.tri_row_lbls.append(lbls)
        app.tri_row_widgets.append((e_sym, e_qty, lbls))
        e_sym.bind(chr(60) + "Return" + chr(62), lambda e, idx=r_i: _recalc_from_leg(app, idx))
        e_sym.bind(chr(60) + "FocusOut" + chr(62), lambda e, idx=r_i: _recalc_from_leg(app, idx))
        e_qty.bind(chr(60) + "KeyRelease" + chr(62), lambda e, idx=r_i: _recalc_from_leg(app, idx))

    def _on_preset(e=None):
        n_legs = app.calc_legs_mode.get()
        pr = (PRESETS_2 if n_legs == 2 else PRESETS_3).get(app.tri_preset_var.get())
        if pr:
            for i in range(n_legs):
                app.tri_sym_vars[i].set(_preset_legs(pr)[i])
            app.tri_qty_vars[0].set("1")
            _recalc_from_leg(app, 0)

    cb.bind(chr(60) * 2 + "ComboboxSelected" + chr(62) * 2, _on_preset)

    sum_f = tk.Frame(f, bg=BG3, padx=10, pady=8)
    sum_f.pack(fill="x", padx=8, pady=4)
    app.tri_total_lbl = tk.Label(sum_f, text="—", bg=BG3, fg=YELLOW, font=FONT_B, anchor="w")
    app.tri_total_lbl.pack(fill="x")
    app.tri_rec_dep_lbl = tk.Label(sum_f, text="—", bg=BG3, fg=GREEN, font=FONT_MONO, anchor="w")
    app.tri_rec_dep_lbl.pack(fill="x", pady=(2, 0))

    hint_f = tk.Frame(f, bg=BG2, padx=10, pady=8)
    hint_f.pack(fill="x", padx=8, pady=4)
    tk.Label(hint_f, text="Подсказка по направлениям ног (что покупать, а что продавать):", bg=BG2, fg=MUTED, font=FONT_B).pack(anchor="w")
    app.tri_hint1_lbl = tk.Label(hint_f, text="—", bg=BG2, fg=RED, font=FONT_MONO, anchor="w")
    app.tri_hint1_lbl.pack(fill="x", pady=(4, 2))
    app.tri_hint2_lbl = tk.Label(hint_f, text="—", bg=BG2, fg=FG, font=FONT_MONO, anchor="w")
    app.tri_hint2_lbl.pack(fill="x")

    app._tri_last_rec_dep = 20000.0
    _switch_calc_mode(app)
    return f

def _switch_calc_mode(app):
    n_legs = app.calc_legs_mode.get()
    presets = PRESETS_2 if n_legs == 2 else PRESETS_3
    keys = list(presets.keys())
    app.tri_preset_cb["values"] = keys
    app.tri_preset_var.set(keys[0])
    for i in range(n_legs):
        app.tri_sym_vars[i].set(_preset_legs(presets[keys[0]])[i])
    app.tri_qty_vars[0].set("1")
    e_sym3, e_qty3, lbls3 = app.tri_row_widgets[2]
    e_sym3.config(state="normal" if n_legs == 3 else "disabled")
    e_qty3.config(state="normal" if n_legs == 3 else "disabled")
    if n_legs == 2:
        app.tri_sym_vars[2].set("")
        app.tri_qty_vars[2].set("0")
        for lb in lbls3:
            lb.config(text="—")
    app.calc_chart_btn.config(state="normal" if n_legs == 2 else "disabled")
    app.calc_bot_btn.config(state="normal" if n_legs == 2 else "disabled")
    _recalc_from_leg(app, 0)

def _recalc_from_leg(app, driver_idx=0):
    if getattr(app, "_tri_lock", False):
        return
    app._tri_lock = True
    try:
        n_legs = app.calc_legs_mode.get() if hasattr(app, "calc_legs_mode") else 3
        driver_idx = 0 if driver_idx >= n_legs else driver_idx
        ms = [_leg_metrics(app.tri_sym_vars[i].get()) for i in range(n_legs)]
        try:
            drv_qty = max(1, int(float(app.tri_qty_vars[driver_idx].get().strip().replace(",", "."))))
        except Exception:
            drv_qty = 1
        drv_notional = ms[driver_idx]["notional"] * drv_qty
        qtys = [drv_qty if i == driver_idx else (max(1, int(round(drv_notional / ms[i]["notional"]))) if ms[i]["notional"] > 0 else 1) for i in range(n_legs)]
        for i in range(n_legs):
            if i != driver_idx:
                app.tri_qty_vars[i].set(str(qtys[i]))
        tot_im = sum(ms[i]["im"] * qtys[i] for i in range(n_legs))
        for i in range(n_legs):
            vals = [f"{ms[i]['lot_size']}", f"{ms[i]['price']}", f"{ms[i]['notional']:,.0f} ₽".replace(",", " "),
                    f"{ms[i]['im']:,.2f} ₽".replace(",", " "), f"{ms[i]['notional'] * qtys[i]:,.0f} ₽".replace(",", " "),
                    f"{ms[i]['im'] * qtys[i]:,.2f} ₽".replace(",", " ")]
            for c_i, txt in enumerate(vals):
                app.tri_row_lbls[i][c_i].config(text=txt)
        app._tri_last_rec_dep = max(3000.0, round(tot_im * 1.25, -2))
        if n_legs == 2:
            s1, s2 = ms[0]["symbol"], ms[1]["symbol"]
            app.tri_total_lbl.config(text=f"Пропорция пары: {qtys[0]} {s1} : {qtys[1]} {s2}  |  Мин. ГО: {tot_im:,.2f} ₽".replace(",", " "))
            app.tri_rec_dep_lbl.config(text=f"Рекомендуемый депозит (ГО + 25%): {app._tri_last_rec_dep:,.0f} ₽".replace(",", " "))
            pr = PRESETS_2.get(app.tri_preset_var.get()) or {}
            mode = pr.get("mode") if tuple(x.upper() for x in _preset_legs(pr)) == (s1, s2) else ("diff_rub" if ms[0]["kind"] == ms[1]["kind"] == "futures" else "ratio_pct")
            h1, h2, c1 = _live_2leg_signal(s1, s2, mode, qtys[0], qtys[1])
            app.tri_hint1_lbl.config(text=h1, fg=c1)
            app.tri_hint2_lbl.config(text=h2, fg=FG)
        else:
            s1, s2, s3 = ms[0]["symbol"], ms[1]["symbol"], ms[2]["symbol"]
            app.tri_total_lbl.config(text=f"Пропорция: {qtys[0]} {s1} : {qtys[1]} {s2} : {qtys[2]} {s3}  |  Мин. ГО: {tot_im:,.2f} ₽".replace(",", " "))
            app.tri_rec_dep_lbl.config(text=f"Рекомендуемый депозит (ГО + 25%): {app._tri_last_rec_dep:,.0f} ₽".replace(",", " "))
            pr = PRESETS_3.get(app.tri_preset_var.get())
            if pr and tuple(x.upper() for x in _preset_legs(pr)) == (s1, s2, s3):
                app.tri_hint1_lbl.config(text=pr["hint_up"], fg=RED)
                app.tri_hint2_lbl.config(text=pr["hint_dn"], fg=GREEN)
            else:
                app.tri_hint1_lbl.config(text=f"Если {s1} дорогой: ▼ ПРОДАТЬ {qtys[0]} {s1} + ▲ КУПИТЬ {qtys[1]} {s2} + ▲ КУПИТЬ {qtys[2]} {s3}", fg=RED)
                app.tri_hint2_lbl.config(text=f"Если {s1} дешёвый: ▲ КУПИТЬ {qtys[0]} {s1} + ▼ ПРОДАТЬ {qtys[1]} {s2} + ▼ ПРОДАТЬ {qtys[2]} {s3}", fg=GREEN)
    finally:
        app._tri_lock = False

def _create_acc_for_tri(app):
    dep = float(getattr(app, "_tri_last_rec_dep", 20000.0))
    s1, s2 = app.tri_sym_vars[0].get().strip().upper(), app.tri_sym_vars[1].get().strip().upper()
    aid = f"acc_{s1.split('-')[0].lower()}_{s2.split('-')[0].lower()}"
    ok, res = pe.create_account(aid, f"Связка {s1}/{s2}", capital=dep)
    if ok:
        messagebox.showinfo("Счёт создан", f"Создан счёт «{aid}» с депозитом {dep:,.0f} ₽.".replace(",", " "), parent=app.root)
    else:
        messagebox.showwarning("Счёт", f"Ошибка {aid}: {res}", parent=app.root)

def _open_pair_on_chart(app):
    from tools import spread_chart_ui as scu
    s1, s2 = app.tri_sym_vars[0].get().strip().upper(), app.tri_sym_vars[1].get().strip().upper()
    pr = PRESETS_2.get(app.tri_preset_var.get()) or {}
    mode = pr.get("mode") if tuple(x.upper() for x in _preset_legs(pr)) == (s1, s2) else "ratio_pct"
    th = float(pr.get("th") or (0.60 if mode == "ratio_pct" else 2.0))
    pname = f"{s1} / {s2} (%)" if mode == "ratio_pct" else f"{s1} - {s2} (₽)"
    pairs = scu.load_pairs()
    if not any(p.get("name") == pname for p in pairs):
        pairs.append({"id": f"{s1}_{s2}".lower(), "name": pname, "family": "", "leg_a": s1, "leg_b": s2, "mode": mode, "entry_th": th, "exit_th": 0.0, "alert": True})
        scu.save_pairs(pairs)
    if hasattr(app, "chart_pair_var") and hasattr(app, "tab_charts"):
        app.chart_pair_var.set(pname)
        app.nb.select(app.tab_charts)
        scu.refresh_charts_tab(app)

def _create_bot_from_calc(app):
    from tools import pair_spread_runner as psr
    s1, s2 = app.tri_sym_vars[0].get().strip().upper(), app.tri_sym_vars[1].get().strip().upper()
    q1, q2 = max(1, int(app.tri_qty_vars[0].get() or 1)), max(1, int(app.tri_qty_vars[1].get() or 1))
    pr = PRESETS_2.get(app.tri_preset_var.get()) or {}
    mode = pr.get("mode") if tuple(x.upper() for x in _preset_legs(pr)) == (s1, s2) else "ratio_pct"
    min_tp = psr.calc_min_profitable_tp(s1, s2, mode, q1, q2)
    th = max(float(pr.get("th") or 0.60), round(min_tp * 1.5, 4))
    accs = [a["id"] for a in (pe.load_settings().get("accounts") or [])] or ["acc_main"]
    params = {"family": "", "leg_a": s1, "leg_b": s2, "mode": mode, "levels": [round(th * 0.75, 4), th], "lot_per_level": 1, "mult_a": q1, "mult_b": q2, "exit_th": 0.0, "hold_to_opposite": False, "allow_reversal": True, "flat_scalp": False, "scalp_step": round(min_tp * 1.3, 4), "scalp_tp": min_tp, "scalp_max_units": 5}
    ok, res = pe.create_robot(f"Спред {s1}/{s2} ({q1}:{q2})", "pair_spread", f"{s1}/{s2}", account_id=accs[0], params=params, side="buy")
    if ok:
        if hasattr(app, "_robots_refresh"):
            app._robots_refresh()
        messagebox.showinfo("Робот создан", f"Создан парный робот {res} ({s1}/{s2}, {q1}:{q2}).", parent=app.root)
    else:
        messagebox.showerror("Ошибка", str(res), parent=app.root)
