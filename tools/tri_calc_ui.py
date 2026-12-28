# -*- coding: utf-8 -*-
"""
tools/tri_calc_ui.py — умный калькулятор и конструктор 3-ногих арбитражных связок
(валютный треугольник Si/CNY/UCNY, золотой треугольник GD/GOLD/Si и любые другие 3 инструмента).
Считает номиналы в рублях, идеальную пропорцию лотов, ГО по каждой ноге и подсказывает направления BUY/SELL.
"""
import math
import tkinter as tk
from tkinter import messagebox, ttk

from tools import market_router as mr
from tools import paper_engine as pe

BG, BG2, BG3 = "#14161a", "#1c1f26", "#262b35"
FG, MUTED, ACCENT = "#e6e8ec", "#8b92a0", "#4ea1ff"
GREEN, RED, YELLOW = "#3fb950", "#f85149", "#d29922"
FONT, FONT_B, FONT_MONO = ("Segoe UI", 9), ("Segoe UI", 9, "bold"), ("Consolas", 9)

PRESETS = {
    "Валютный треугольник (Si-3.27 / CNY-3.27 / UCNY-3.27)": {
        "legs": ("Si-3.27", "CNY-3.27", "UCNY-3.27"),
        "mode": "ratio_prod",  # Нога1 / (Нога2 * Нога3)
        "hint_up": "Если Si > (CNY × UCNY):  ▼ ПРОДАТЬ Si-3.27   +   ▲ КУПИТЬ CNY-3.27   +   ▲ КУПИТЬ UCNY-3.27",
        "hint_dn": "Если Si < (CNY × UCNY):  ▲ КУПИТЬ Si-3.27    +   ▼ ПРОДАТЬ CNY-3.27  +   ▼ ПРОДАТЬ UCNY-3.27",
    },
    "Золотой треугольник (GD-3.27 / GOLD-3.27 / Si-3.27)": {
        "legs": ("GD-3.27", "GOLD-3.27", "Si-3.27"),
        "mode": "gold_tri",  # Золото в $/унц * (Si / 31.1035) против GOLD в ₽/г
        "hint_up": "Если GOLD(₽/г) дороже GD($)×Si:  ▼ ПРОДАТЬ GOLD   +   ▲ КУПИТЬ GD   +   ▲ КУПИТЬ Si",
        "hint_dn": "Если GOLD(₽/г) дешевле GD($)×Si: ▲ КУПИТЬ GOLD    +   ▼ ПРОДАТЬ GD  +   ▼ ПРОДАТЬ Si",
    },
    "Евро-Доллар-Юань (Eu-3.27 / ED-3.27 / Si-3.27)": {
        "legs": ("Eu-3.27", "ED-3.27", "Si-3.27"),
        "mode": "ratio_prod",
        "hint_up": "Если Eu > (ED × Si):  ▼ ПРОДАТЬ Eu   +   ▲ КУПИТЬ ED   +   ▲ КУПИТЬ Si",
        "hint_dn": "Если Eu < (ED × Si):  ▲ КУПИТЬ Eu    +   ▼ ПРОДАТЬ ED  +   ▼ ПРОДАТЬ Si",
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
        "symbol": sym,
        "kind": kind,
        "price": px,
        "step": float(spec.get("min_step") or 0.01),
        "step_price": float(spec.get("step_price") or 0.01),
        "rub_pt": rub_pt,
        "notional": round(notional, 2),
        "im": round(im, 2),
    }

def calc_tri_proportions(m1, m2, m3, deposit=35000.0):
    """Подбирает целые пропорции контрактов, выравнивая рублёвый номинал ног и проверяя ГО под депозит."""
    n1, n2, n3 = m1["notional"], m2["notional"], m3["notional"]
    if n1 <= 0 or n2 <= 0 or n3 <= 0:
        return (1, 1, 1), 0.0, 0

    # База выравнивания: берём самую крупную ногу (обычно нога 1 или нога 3) за 1 контракт
    base_n = max(n1, n3)
    q1 = max(1, int(round(base_n / n1)))
    q2 = max(1, int(round(base_n / n2)))
    q3 = max(1, int(round(base_n / n3)))

    g = math.gcd(math.gcd(q1, q2), q3)
    q1, q2, q3 = q1 // g, q2 // g, q3 // g

    im_pack = round(q1 * m1["im"] + q2 * m2["im"] + q3 * m3["im"], 2)
    max_packs = int(deposit // im_pack) if im_pack > 0 else 0
    return (q1, q2, q3), im_pack, max_packs
def build_tri_calc_tab(app):
    f = ttk.Frame(app.nb)
    top = tk.Frame(f, bg=BG)
    top.pack(fill="x", padx=8, pady=(8, 4))

    tk.Label(top, text="Шаблон связки:", bg=BG, fg=MUTED, font=FONT).pack(side="left", padx=(0, 6))
    app.tri_preset_var = tk.StringVar(value=list(PRESETS.keys())[0])
    cb = ttk.Combobox(top, textvariable=app.tri_preset_var, values=list(PRESETS.keys()), state="readonly", width=48, font=FONT)
    cb.pack(side="left", padx=(0, 8))

    tk.Button(top, text="⟳ Обновить цены", command=lambda: _recalc_from_leg(app, 0),
              bg=BG3, fg=FG, relief="flat", font=FONT, padx=8, pady=3).pack(side="right", padx=2)
    tk.Button(top, text="➕ Создать счёт под связку", command=lambda: _create_acc_for_tri(app),
              bg="#254e2b", fg="white", relief="flat", font=FONT, padx=8, pady=3).pack(side="right", padx=2)

    # Панель ввода 3 тикеров и ручного количества контрактов (меняешь любую цифру — остальные считаются сами)
    grid_f = tk.Frame(f, bg=BG2, padx=10, pady=8)
    grid_f.pack(fill="x", padx=8, pady=4)

    headers = ["Нога", "Тикер (можно вписать любой)", "Кол-во (впиши цифру)", "Цена", "Номинал 1 контр.", "ГО 1 контр.", "Итого номинал", "Итого ГО"]
    for c_i, h_txt in enumerate(headers):
        tk.Label(grid_f, text=h_txt, bg=BG2, fg=MUTED, font=FONT_B).grid(row=0, column=c_i, padx=6, pady=(0, 4), sticky="w")

    app.tri_sym_vars = []
    app.tri_qty_vars = []
    app.tri_row_lbls = []
    app._tri_lock = False

    init_legs = PRESETS[list(PRESETS.keys())[0]]["legs"]
    for r_i in range(3):
        tk.Label(grid_f, text=f"Нога {r_i + 1}", bg=BG2, fg=ACCENT, font=FONT_B).grid(row=r_i + 1, column=0, padx=6, pady=3, sticky="w")
        sv = tk.StringVar(value=init_legs[r_i])
        qv = tk.StringVar(value="1")
        e_sym = tk.Entry(grid_f, textvariable=sv, bg=BG3, fg=FG, insertbackground=FG, relief="flat", font=FONT_MONO, width=18)
        e_sym.grid(row=r_i + 1, column=1, padx=6, pady=3, sticky="w")
        e_qty = tk.Entry(grid_f, textvariable=qv, bg="#1f3524", fg="white", insertbackground="white", relief="flat", font=FONT_MONO, width=12)
        e_qty.grid(row=r_i + 1, column=2, padx=6, pady=3, sticky="w")

        lbls = []
        for c_i in range(3, 8):
            lb = tk.Label(grid_f, text="—", bg=BG2, fg=FG, font=FONT_MONO)
            lb.grid(row=r_i + 1, column=c_i, padx=6, pady=3, sticky="w")
            lbls.append(lb)

        app.tri_sym_vars.append(sv)
        app.tri_qty_vars.append(qv)
        app.tri_row_lbls.append(lbls)

        e_sym.bind(chr(60) + "Return" + chr(62), lambda e, idx=r_i: _recalc_from_leg(app, idx))
        e_sym.bind(chr(60) + "FocusOut" + chr(62), lambda e, idx=r_i: _recalc_from_leg(app, idx))
        e_qty.bind(chr(60) + "KeyRelease" + chr(62), lambda e, idx=r_i: _recalc_from_leg(app, idx))

    def _on_preset(e=None):
        pr = PRESETS.get(app.tri_preset_var.get())
        if not pr:
            return
        for i in range(3):
            app.tri_sym_vars[i].set(pr["legs"][i])
        app.tri_qty_vars[0].set("1")
        _recalc_from_leg(app, 0)

    cb.bind(chr(60) * 2 + "ComboboxSelected" + chr(62) * 2, _on_preset)

    # Блок итогов (сколько нужно депозита)
    sum_f = tk.Frame(f, bg=BG3, padx=10, pady=8)
    sum_f.pack(fill="x", padx=8, pady=4)
    app.tri_total_lbl = tk.Label(sum_f, text="—", bg=BG3, fg=YELLOW, font=FONT_B, anchor="w")
    app.tri_total_lbl.pack(fill="x")
    app.tri_rec_dep_lbl = tk.Label(sum_f, text="—", bg=BG3, fg=GREEN, font=FONT_MONO, anchor="w")
    app.tri_rec_dep_lbl.pack(fill="x", pady=(2, 0))

    # Блок человеческих подсказок: что покупать, а что продавать
    hint_f = tk.Frame(f, bg=BG2, padx=10, pady=8)
    hint_f.pack(fill="x", padx=8, pady=4)
    tk.Label(hint_f, text="Подсказка по направлениям ног (что покупать, а что продавать):", bg=BG2, fg=MUTED, font=FONT_B).pack(anchor="w")
    app.tri_hint1_lbl = tk.Label(hint_f, text="—", bg=BG2, fg=RED, font=FONT_MONO, anchor="w")
    app.tri_hint1_lbl.pack(fill="x", pady=(4, 2))
    app.tri_hint2_lbl = tk.Label(hint_f, text="—", bg=BG2, fg=GREEN, font=FONT_MONO, anchor="w")
    app.tri_hint2_lbl.pack(fill="x")

    app._tri_last_rec_dep = 35000.0
    _recalc_from_leg(app, 0)
    return f

def _recalc_from_leg(app, driver_idx=0):
    if getattr(app, "_tri_lock", False):
        return
    app._tri_lock = True
    try:
        ms = [_leg_metrics(app.tri_sym_vars[i].get()) for i in range(3)]
        try:
            drv_qty = max(1, int(float(app.tri_qty_vars[driver_idx].get().strip().replace(",", "."))))
        except Exception:
            drv_qty = 1

        drv_notional = ms[driver_idx]["notional"] * drv_qty
        qtys = [1, 1, 1]
        for i in range(3):
            if i == driver_idx:
                qtys[i] = drv_qty
            else:
                n_i = ms[i]["notional"]
                qtys[i] = max(1, int(round(drv_notional / n_i))) if n_i > 0 else 1
                app.tri_qty_vars[i].set(str(qtys[i]))

        tot_im = 0.0
        tot_notional = 0.0
        for i in range(3):
            row_not = ms[i]["notional"] * qtys[i]
            row_im = ms[i]["im"] * qtys[i]
            tot_im += row_im
            tot_notional += row_not
            vals = [
                f"{ms[i]['price']}",
                f"{ms[i]['notional']:,.0f} ₽".replace(",", " "),
                f"{ms[i]['im']:,.2f} ₽".replace(",", " "),
                f"{row_not:,.0f} ₽".replace(",", " "),
                f"{row_im:,.2f} ₽".replace(",", " "),
            ]
            for c_i, txt in enumerate(vals):
                app.tri_row_lbls[i][c_i].config(text=txt)

        rec_dep = round(tot_im * 1.25, -2)  # ГО + 25% запас на колебания
        app._tri_last_rec_dep = max(5000.0, rec_dep)
        s1, s2, s3 = ms[0]["symbol"], ms[1]["symbol"], ms[2]["symbol"]

        app.tri_total_lbl.config(
            text=f"Пропорция: {qtys[0]} {s1}  :  {qtys[1]} {s2}  :  {qtys[2]} {s3}   |   Минимальное ГО (впритык): {tot_im:,.2f} ₽".replace(",", " ")
        )
        app.tri_rec_dep_lbl.config(
            text=f"Рекомендуемый депозит для теста (ГО + 25% запас): {app._tri_last_rec_dep:,.0f} ₽".replace(",", " ")
        )

        pr = PRESETS.get(app.tri_preset_var.get())
        if pr and tuple(x.upper() for x in pr["legs"]) == (s1, s2, s3):
            app.tri_hint1_lbl.config(text=pr["hint_up"])
            app.tri_hint2_lbl.config(text=pr["hint_dn"])
        else:
            app.tri_hint1_lbl.config(text=f"Если {s1} дорогой относительно {s2}/{s3}:  ▼ ПРОДАТЬ {qtys[0]} {s1}  +  ▲ КУПИТЬ {qtys[1]} {s2}  +  ▲ КУПИТЬ {qtys[2]} {s3}")
            app.tri_hint2_lbl.config(text=f"Если {s1} дешёвый относительно {s2}/{s3}: ▲ КУПИТЬ {qtys[0]} {s1}   +  ▼ ПРОДАТЬ {qtys[1]} {s2}  +  ▼ ПРОДАТЬ {qtys[2]} {s3}")
    finally:
        app._tri_lock = False

def _create_acc_for_tri(app):
    dep = float(getattr(app, "_tri_last_rec_dep", 35000.0))
    s1 = app.tri_sym_vars[0].get().strip().upper()
    aid = f"acc_tri_{s1.split('-')[0].lower()}"
    ok, res = pe.create_account(aid, f"3-ногий {s1}", capital=dep)
    if ok:
        try:
            from tools import paper_ui as pui
            pui.refresh_trade_tab(app)
        except Exception:
            pass
        messagebox.showinfo("Счёт создан", f"Создан тестовый счёт «{aid}» с депозитом {dep:,.0f} ₽.\nТеперь можно тестировать связку на вкладке «Торговля».".replace(",", " "), parent=app.root)
    else:
        messagebox.showwarning("Счёт", f"Не удалось создать счёт {aid}: {res}", parent=app.root)
