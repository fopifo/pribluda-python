# -*- coding: utf-8 -*-
"""
tools/spread_chart_ui.py — лёгкие живые графики парных спредов (Canvas) и алерты.
Поддерживает двойной клик по линиям для ввода точной цены, плавное перетаскивание и смену ног.
"""
import json
import math
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from tools import market_router as mr

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
CFG = DATA / "spread_pairs.json"

BG, BG2, BG3 = "#14161a", "#1c1f26", "#262b35"
FG, MUTED, ACCENT = "#e6e8ec", "#8b92a0", "#4ea1ff"
GREEN, RED, YELLOW = "#3fb950", "#f85149", "#d29922"
FONT, FONT_B, FONT_MONO = ("Segoe UI", 9), ("Segoe UI", 9, "bold"), ("Consolas", 9)

DEFAULT_PAIRS = [
    {
        "id": "ed_cal",
        "name": "ED календарный (дальний / ближний %)",
        "family": "ED",
        "leg_a": "ED-6.27",
        "leg_b": "ED-3.27",
        "mode": "ratio_pct",
        "entry_th": 0.40,
        "exit_th": 0.0,
        "alert": True,
    },
    {
        "id": "mtlr_pair",
        "name": "MTLR - MTLRP (₽)",
        "family": "",
        "leg_a": "MTLR",
        "leg_b": "MTLRP",
        "mode": "diff_rub",
        "entry_th": 3.00,
        "exit_th": 0.0,
        "alert": True,
    },
]

_ALERT_STATE = {}

EXTRA_PRESET_PAIRS = [
    {"id": "chmf_magn", "name": "CHMF / MAGN (%)", "family": "", "leg_a": "CHMF", "leg_b": "MAGN", "mode": "ratio_pct", "entry_th": 0.60, "exit_th": 0.0, "alert": False},
    {"id": "chmf_nlmk", "name": "CHMF / NLMK (%)", "family": "", "leg_a": "CHMF", "leg_b": "NLMK", "mode": "ratio_pct", "entry_th": 0.60, "exit_th": 0.0, "alert": False},
    {"id": "nlmk_magn", "name": "NLMK / MAGN (%)", "family": "", "leg_a": "NLMK", "leg_b": "MAGN", "mode": "ratio_pct", "entry_th": 0.60, "exit_th": 0.0, "alert": False},
    {"id": "cny_fund_arb", "name": "CNYRUBF - CNY ближний (₽)", "family": "", "leg_a": "CNYRUBF", "leg_b": "CNY-3.27", "mode": "diff_rub", "entry_th": 0.15, "exit_th": 0.0, "alert": False},
    {"id": "sber_pair", "name": "SBER - SBERP (₽)", "family": "", "leg_a": "SBER", "leg_b": "SBERP", "mode": "diff_rub", "entry_th": 2.00, "exit_th": 0.0, "alert": False},
    {"id": "rosn_tatn", "name": "ROSN / TATN (%)", "family": "", "leg_a": "ROSN", "leg_b": "TATN", "mode": "ratio_pct", "entry_th": 0.80, "exit_th": 0.0, "alert": False},
]

def load_pairs():
    if not CFG.exists():
        base_list = json.loads(json.dumps(DEFAULT_PAIRS)) + json.loads(json.dumps(EXTRA_PRESET_PAIRS))
        save_pairs(base_list)
        return base_list
    try:
        j = json.loads(CFG.read_text(encoding="utf-8"))
        cur = j.get("pairs") or json.loads(json.dumps(DEFAULT_PAIRS))
        have_ids = {p.get("id") for p in cur}
        added = False
        for ep in EXTRA_PRESET_PAIRS:
            if ep["id"] not in have_ids:
                cur.append(dict(ep))
                added = True
        if added:
            save_pairs(cur)
        return cur
    except Exception:
        return json.loads(json.dumps(DEFAULT_PAIRS))

def save_pairs(pairs):
    DATA.mkdir(exist_ok=True)
    CFG.write_text(json.dumps({"pairs": pairs}, ensure_ascii=False, indent=2), encoding="utf-8")

def _resolve_legs(pair):
    fam = (pair.get("family") or "").strip()
    if fam:
        fp = DATA / "futures_families.json"
        if fp.exists():
            try:
                fcfg = (json.loads(fp.read_text(encoding="utf-8")).get("families") or {}).get(fam) or {}
                if fcfg.get("next") and fcfg.get("current"):
                    return fcfg["next"].upper(), fcfg["current"].upper()
            except Exception:
                pass
    return (pair.get("leg_a") or "").upper(), (pair.get("leg_b") or "").upper()

def _formula_text(la, lb, mode):
    if mode == "ratio_pct":
        return f"({la} / {lb} - 1) × 100%"
    return f"{la} − {lb} (₽)"

def _calc_val(pa, pb, mode):
    if not pa or not pb or pb <= 0:
        return None
    if mode == "ratio_pct":
        return (pa / pb - 1.0) * 100.0
    return pa - pb

def compute_pair_series(pair, max_points=180):
    la, lb = _resolve_legs(pair)
    mode = pair.get("mode", "diff_rub")
    ta = mr.get_recent_ticks(la, limit=max_points * 2)
    tb = mr.get_recent_ticks(lb, limit=max_points * 2)
    merged = []
    for t in ta:
        merged.append((int(t.get("timestamp") or 0), "A", float(t.get("price") or 0)))
    for t in tb:
        merged.append((int(t.get("timestamp") or 0), "B", float(t.get("price") or 0)))
    merged.sort(key=lambda x: x[0])

    pa = pb = None
    series = []
    for ts, side, px in merged:
        if px <= 0:
            continue
        if side == "A":
            pa = px
        else:
            pb = px
        if pa is not None and pb is not None:
            v = _calc_val(pa, pb, mode)
            if v is not None:
                series.append((ts, v, pa, pb))
    if not series:
        pa2 = mr.get_last_price(la)
        pb2 = mr.get_last_price(lb)
        v2 = _calc_val(pa2, pb2, mode)
        if v2 is not None:
            series.append((0, v2, pa2, pb2))
    return la, lb, series[-max_points:]
def infobar_spread_events(events):
    try:
        for p in load_pairs():
            if not p.get("alert", True):
                continue
            la, lb = _resolve_legs(p)
            pa = mr.get_last_price(la)
            pb = mr.get_last_price(lb)
            val = _calc_val(pa, pb, p.get("mode", "diff_rub"))
            if val is None:
                continue
            th = abs(float(p.get("entry_th") or 0))
            unit = "%" if p.get("mode") == "ratio_pct" else " ₽"
            pid = p.get("id") or f"{la}_{lb}"
            if th > 0 and abs(val) >= th:
                side_txt = "ВЫШЕ +" if val > 0 else "НИЖЕ -"
                events.append((2, f"АЛЕРТ {la}/{lb}: {val:+.3f}{unit} ({side_txt}{th:.2f}{unit})", YELLOW))
                if not _ALERT_STATE.get(pid):
                    _ALERT_STATE[pid] = True
                    try:
                        import winsound
                        winsound.Beep(950, 220)
                    except Exception:
                        pass
            else:
                _ALERT_STATE[pid] = False
                events.append((0, f"{la}/{lb}: {val:+.3f}{unit}", FG))
    except Exception:
        pass

def build_charts_tab(app):
    from tools import mini_dom_ui as mdom
    f = ttk.Frame(app.nb)
    top = tk.Frame(f, bg=BG)
    top.pack(fill="x", padx=6, pady=(6, 2))

    tk.Label(top, text="Пара:", bg=BG, fg=MUTED, font=FONT).pack(side="left", padx=(2, 4))
    app.chart_pair_var = tk.StringVar()
    app.chart_pair_cb = ttk.Combobox(top, textvariable=app.chart_pair_var, state="readonly", width=26, font=FONT)
    app.chart_pair_cb.pack(side="left", padx=(0, 6))
    app.chart_pair_cb.bind(chr(60) * 2 + "ComboboxSelected" + chr(62) * 2, lambda e: refresh_charts_tab(app))

    tk.Button(top, text="⇄ Ноги A/B", command=lambda: _swap_legs(app),
              bg=BG3, fg=FG, relief="flat", font=FONT, padx=6, pady=2).pack(side="left", padx=2)

    app.chart_bb_var = tk.BooleanVar(value=True)
    tk.Checkbutton(top, text="Боллинджер", variable=app.chart_bb_var,
                   command=lambda: refresh_charts_tab(app), bg=BG, fg=FG, selectcolor=BG3,
                   activebackground=BG, activeforeground=FG, font=FONT).pack(side="left", padx=4)

    app.chart_zoom_var = tk.BooleanVar(value=True)
    tk.Checkbutton(top, text="Автозум", variable=app.chart_zoom_var,
                   command=lambda: refresh_spread_chart(app), bg=BG, fg=ACCENT, selectcolor=BG3,
                   activebackground=BG, activeforeground=ACCENT, font=FONT).pack(side="left", padx=4)

    app.chart_dom_var = tk.BooleanVar(value=True)
    tk.Checkbutton(top, text="Привод", variable=app.chart_dom_var,
                   command=lambda: _toggle_dom(app), bg=BG, fg=FG, selectcolor=BG3,
                   activebackground=BG, activeforeground=FG, font=FONT).pack(side="left", padx=4)

    tk.Button(top, text="⚡ Пипсовщик пары", command=lambda: _create_pair_robot(app, flat_mode=True),
              bg="#2b4c65", fg="white", relief="flat", font=FONT, padx=8, pady=2).pack(side="right", padx=2)
    tk.Button(top, text="🤖 Создать парного робота", command=lambda: _create_pair_robot(app),
              bg="#1f4e78", fg="white", relief="flat", font=FONT, padx=8, pady=2).pack(side="right", padx=2)
    tk.Button(top, text="🗑 Пара", command=lambda: _delete_pair(app),
              bg="#5a2a2a", fg="white", relief="flat", font=FONT, padx=6, pady=2).pack(side="right", padx=2)
    tk.Button(top, text="➕ Пара", command=lambda: _add_pair(app),
              bg="#254e2b", fg="white", relief="flat", font=FONT, padx=8, pady=2).pack(side="right", padx=2)
    tk.Button(top, text="⚙ Пороги", command=lambda: _edit_pair(app),
              bg=BG3, fg=FG, relief="flat", font=FONT, padx=8, pady=2).pack(side="right", padx=2)

    app.chart_info_lbl = tk.Label(f, text="—", bg=BG, fg=ACCENT, font=FONT_MONO, anchor="w")
    app.chart_info_lbl.pack(fill="x", padx=6, pady=(2, 0))
    app.chart_legs_hint_lbl = tk.Label(f, text="—", bg=BG, fg=FG, font=FONT, anchor="w")
    app.chart_legs_hint_lbl.pack(fill="x", padx=6, pady=(0, 2))

    body = tk.Frame(f, bg=BG)
    body.pack(fill="both", expand=True, padx=6, pady=(2, 6))

    cv = tk.Canvas(body, bg=BG2, highlightthickness=0, height=340)
    cv.pack(side="left", fill="both", expand=True)
    cv.bind(chr(60) + "Configure" + chr(62), lambda e: refresh_charts_tab(app))
    cv.bind(chr(60) + "Motion" + chr(62), lambda e: _on_chart_hover(app, e))
    cv.bind(chr(60) + "ButtonPress-1" + chr(62), lambda e: _on_chart_press(app, e))
    cv.bind(chr(60) + "B1-Motion" + chr(62), lambda e: _on_chart_drag(app, e))
    cv.bind(chr(60) + "ButtonRelease-1" + chr(62), lambda e: _on_chart_release(app, e))
    cv.bind(chr(60) + "Double-1" + chr(62), lambda e: _on_chart_dblclick(app, e))
    app.chart_canvas = cv
    app._chart_drag_state = {"active": None, "y_min": -1.0, "y_max": 1.0, "top_m": 20, "bot_m": 300, "lines": {}}

    dom_box = mdom.build_mini_dom(app, body)
    dom_box.pack(side="right", fill="y", padx=(6, 0))

    refresh_charts_tab(app)
    _chart_loop(app)
    return f

def _toggle_dom(app):
    box = getattr(app, "dom_frame", None)
    if box is None:
        return
    if app.chart_dom_var.get():
        box.pack(side="right", fill="y", padx=(6, 0))
        refresh_charts_tab(app)
    else:
        box.pack_forget()

def _chart_loop(app):
    try:
        if hasattr(app, "tab_charts") and app.nb.index("current") == app.nb.index(app.tab_charts):
            if not (getattr(app, "_chart_drag_state", {}) or {}).get("active"):
                refresh_charts_tab(app)
    except Exception:
        pass
    app.root.after(2000, lambda: _chart_loop(app))
def _selected_pair(app):
    pairs = load_pairs()
    if not pairs:
        return None
    val = app.chart_pair_var.get() if hasattr(app, "chart_pair_var") else ""
    for p in pairs:
        if p.get("name") == val or p.get("id") == val:
            return p
    return pairs[0]

def _snap_val(val, mode):
    step = 0.01 if mode == "ratio_pct" else 0.05
    return round(round(val / step) * step, 4)

def _y_to_val(st, y):
    top_m, bot_m = st["top_m"], st["bot_m"]
    plot_h = max(bot_m - top_m, 20)
    ratio = (bot_m - y) / plot_h
    return st["y_min"] + ratio * (st["y_max"] - st["y_min"])

def _hit_line(st, y, tol=8):
    for kind, py in (st.get("lines") or {}).items():
        if abs(y - py) <= tol:
            return kind
    return None

def _apply_pair_levels(pair_id, new_th, new_ex):
    pairs = load_pairs()
    target_pair = None
    for p in pairs:
        if p.get("id") == pair_id:
            p["entry_th"] = float(new_th)
            p["exit_th"] = float(new_ex)
            target_pair = p
    save_pairs(pairs)
    if not target_pair:
        return
    from tools import paper_engine as pe
    la, lb = _resolve_legs(target_pair)
    s_cfg = pe.load_settings()
    changed = False
    for r in s_cfg.get("robots") or []:
        if r.get("strategy") == "pair_spread" and (r.get("ticker") or "").upper() == f"{la}/{lb}":
            rp = r.setdefault("params", {})
            lvs = sorted([abs(float(x)) for x in (rp.get("levels") or [new_th])])
            if len(lvs) >= 2 and lvs[-1] > 0:
                scale = new_th / lvs[-1]
                rp["levels"] = [round(x * scale, 4) for x in lvs[:-1]] + [new_th]
            else:
                rp["levels"] = [new_th]
            rp["exit_th"] = float(new_ex)
            changed = True
    if changed:
        pe.save_settings(s_cfg)

def _on_chart_hover(app, event):
    st = getattr(app, "_chart_drag_state", None)
    cv = getattr(app, "chart_canvas", None)
    if not st or not cv or st.get("active"):
        return
    cv.config(cursor="sb_v_double_arrow" if _hit_line(st, event.y) else "")

def _on_chart_press(app, event):
    st = getattr(app, "_chart_drag_state", None)
    if st:
        st["active"] = _hit_line(st, event.y)

def _on_chart_drag(app, event):
    st = getattr(app, "_chart_drag_state", None)
    if not st or not st.get("active"):
        return
    pair = _selected_pair(app)
    if not pair:
        return
    val = _snap_val(_y_to_val(st, event.y), pair.get("mode", "diff_rub"))
    if st["active"] in ("entry_pos", "entry_neg"):
        pair["entry_th"] = max(0.01, abs(val))
    elif st["active"] == "exit":
        pair["exit_th"] = val
    _draw_chart_only(app, pair)

def _on_chart_release(app, event):
    st = getattr(app, "_chart_drag_state", None)
    if not st or not st.get("active"):
        return
    kind = st["active"]
    st["active"] = None
    pair = _selected_pair(app)
    if not pair:
        return
    val = _snap_val(_y_to_val(st, event.y), pair.get("mode", "diff_rub"))
    new_th = max(0.01, abs(val)) if kind in ("entry_pos", "entry_neg") else float(pair.get("entry_th") or 0.4)
    new_ex = val if kind == "exit" else float(pair.get("exit_th") or 0.0)
    _apply_pair_levels(pair.get("id"), new_th, new_ex)
    refresh_charts_tab(app)

def _on_chart_dblclick(app, event):
    st = getattr(app, "_chart_drag_state", None)
    pair = _selected_pair(app)
    if not st or not pair:
        return
    kind = _hit_line(st, event.y, tol=12)
    if not kind:
        return
    unit = "%" if pair.get("mode") == "ratio_pct" else "₽"
    if kind in ("entry_pos", "entry_neg"):
        cur = abs(float(pair.get("entry_th") or 0.4))
        v = simpledialog.askfloat("Уровень входа", f"Точный порог входа ({unit}):", initialvalue=cur, minvalue=0.001, parent=app.root)
        if v is not None:
            _apply_pair_levels(pair.get("id"), round(abs(v), 4), float(pair.get("exit_th") or 0.0))
    elif kind == "exit":
        cur = float(pair.get("exit_th") or 0.0)
        v = simpledialog.askfloat("Уровень выхода", f"Точный уровень фиксации ({unit}):", initialvalue=cur, parent=app.root)
        if v is not None:
            _apply_pair_levels(pair.get("id"), float(pair.get("entry_th") or 0.4), round(v, 4))
    refresh_charts_tab(app)

def _swap_legs(app):
    cur = _selected_pair(app)
    if not cur:
        return
    la, lb = _resolve_legs(cur)
    unit = "%" if cur.get("mode") == "ratio_pct" else "₽"
    new_name = f"{lb} / {la} ({unit})" if cur.get("mode") == "ratio_pct" else f"{lb} - {la} ({unit})"
    pairs = load_pairs()
    for p in pairs:
        if p.get("id") == cur.get("id"):
            p["family"] = ""
            p["leg_a"], p["leg_b"] = lb, la
            p["name"] = new_name
    save_pairs(pairs)
    app.chart_pair_var.set(new_name)
    refresh_charts_tab(app)
def _create_pair_robot(app, flat_mode=False):
    from tools import paper_engine as pe
    pair = _selected_pair(app)
    if not pair:
        return
    la, lb = _resolve_legs(pair)
    unit = "%" if pair.get("mode") == "ratio_pct" else "₽"
    accs = [a["id"] for a in (pe.load_settings().get("accounts") or [])] or ["acc_main"]
    aid = simpledialog.askstring(
        "Парный робот",
        f"Счёт из {accs}:\nВыше +порог: ПРОДАЁМ {la} + ПОКУПАЕМ {lb}\nНиже -порог: ПОКУПАЕМ {la} + ПРОДАЁМ {lb}",
        initialvalue=accs[0], parent=app.root
    )
    if not aid:
        return
    spec_a, spec_b = mr.get_spec(la), mr.get_spec(lb)
    def_ma = max(1, int(spec_b.get("lot_size", 1) // max(1, spec_a.get("lot_size", 1))))
    ma = simpledialog.askinteger("Объём ноги A", f"Контрактов/лотов {la} (Нога A) на 1 ступень:", initialvalue=def_ma, minvalue=1, parent=app.root)
    mb = simpledialog.askinteger("Объём ноги B", f"Контрактов/лотов {lb} (Нога B) на 1 ступень:", initialvalue=1, minvalue=1, parent=app.root)
    if not ma or not mb:
        return

    from tools import pair_spread_runner as psr
    min_tp = psr.calc_min_profitable_tp(la, lb, pair.get("mode") or "diff_rub", ma, mb)
    min_step = round(min_tp * 1.3, 4 if pair.get("mode") == "ratio_pct" else 2)

    if flat_mode:
        f_step = simpledialog.askfloat("Шаг набора во флэте", f"Шаг от средней ({unit}, выгодный минимум {min_step}):", initialvalue=min_step, minvalue=min_step, parent=app.root)
        if f_step is None:
            return
        f_tp = simpledialog.askfloat("Тейк сброса во флэте", f"Тейк на откате ({unit}, выгодный минимум {min_tp}):", initialvalue=min_tp, minvalue=min_tp, parent=app.root)
        if f_tp is None:
            return
        f_max = simpledialog.askinteger("Макс. ступеней", "Максимум ступеней набора во флэте:", initialvalue=5, minvalue=1, parent=app.root)
        if not f_max:
            return
        levels = [round(f_step * 3, 4)]
        hold_opp = False
    else:
        th = abs(float(pair.get("entry_th") or 0.4))
        lv_default = f"{round(th * 0.75, 4)}, {th}"
        lv_str = simpledialog.askstring("Ступени входа и добора", f"Пороги ({unit}) через запятую:", initialvalue=lv_default, parent=app.root)
        if not lv_str:
            return
        levels = [float(x.strip().replace(",", ".")) for x in lv_str.split(",") if x.strip()]
        hold_opp = messagebox.askyesno("Режим выхода", "Тянуть позицию до противоположного края (-порог)?\n(Нет = закрывать в 0.00)", parent=app.root)
        f_step, f_tp, f_max = min_step, min_tp, 5
    params = {
        "family": pair.get("family") or "",
        "leg_a": la, "leg_b": lb,
        "mode": pair.get("mode") or "diff_rub",
        "levels": levels, "lot_per_level": 1,
        "mult_a": ma, "mult_b": mb,
        "exit_th": float(pair.get("exit_th") or 0.0),
        "hold_to_opposite": bool(hold_opp),
        "flat_scalp": bool(flat_mode),
        "scalp_step": float(f_step),
        "scalp_tp": float(f_tp),
        "scalp_max_units": int(f_max),
        "allow_reversal": True,
    }
    ok, res = pe.create_robot(f"Спред {la}/{lb}", "pair_spread", f"{la}/{lb}", account_id=aid.strip(), params=params, side="buy")
    if ok:
        messagebox.showinfo("Готово", f"Создан робот {res} ({la}/{lb}). Запусти его двойным кликом или ПКМ во вкладке «Роботы».")
    else:
        messagebox.showerror("Ошибка", str(res))

def _delete_pair(app):
    cur = _selected_pair(app)
    if not cur:
        return
    pairs = load_pairs()
    if len(pairs) <= 1:
        messagebox.showwarning("Удаление пары", "Нельзя удалить последнюю пару в списке.", parent=app.root)
        return
    if not messagebox.askyesno("Удаление пары", f"Удалить пару «{cur.get('name')}» из выпадающего списка?", parent=app.root):
        return
    pairs = [p for p in pairs if p.get("id") != cur.get("id")]
    save_pairs(pairs)
    app.chart_pair_var.set(pairs[0].get("name") or "")
    refresh_charts_tab(app)

def _add_pair(app):
    la = simpledialog.askstring("Новая пара", "Нога A (например, SBER или ED-6.27):", parent=app.root)
    if not la:
        return
    lb = simpledialog.askstring("Новая пара", "Нога B (например, SBERP или ED-3.27):", parent=app.root)
    if not lb:
        return
    mode_ans = simpledialog.askstring("Формула спреда", "Введите % (отношение A/B в %) или R (разница A - B в ₽):", initialvalue="R", parent=app.root)
    mode = "ratio_pct" if (mode_ans or "").strip() == "%" else "diff_rub"
    th = simpledialog.askfloat("Порог входа", "Порог алерта/входа (например 0.4 или 3.0):", initialvalue=1.0, minvalue=0.001, parent=app.root)
    if th is None:
        return
    pairs = load_pairs()
    la, lb = la.strip().upper(), lb.strip().upper()
    pid = f"{la}_{lb}".lower()
    new_name = f"{la} / {lb} (%)" if mode == "ratio_pct" else f"{la} - {lb} (₽)"
    pairs.append({
        "id": pid, "name": new_name, "family": "",
        "leg_a": la, "leg_b": lb, "mode": mode,
        "entry_th": float(th), "exit_th": 0.0, "alert": True,
    })
    save_pairs(pairs)
    app.chart_pair_var.set(new_name)
    refresh_charts_tab(app)

def _edit_pair(app):
    cur = _selected_pair(app)
    if not cur:
        return
    th = simpledialog.askfloat("Порог входа", f"Новый порог входа для {cur.get('name')}:", initialvalue=float(cur.get("entry_th") or 0.4), minvalue=0.001, parent=app.root)
    if th is None:
        return
    ex = simpledialog.askfloat("Уровень выхода", "Уровень фиксации (обычно 0.0):", initialvalue=float(cur.get("exit_th") or 0.0), parent=app.root)
    if ex is None:
        return
    al = messagebox.askyesno("Алерты", "Включить звуковой и визуальный алерт в инфополосу?", parent=app.root)
    pairs = load_pairs()
    for p in pairs:
        if p.get("id") == cur.get("id"):
            p["alert"] = bool(al)
    save_pairs(pairs)
    _apply_pair_levels(cur.get("id"), round(abs(th), 4), round(ex, 4))
    refresh_charts_tab(app)

def refresh_charts_tab(app):
    pairs = load_pairs()
    if hasattr(app, "chart_pair_cb"):
        names = [p.get("name") for p in pairs]
        app.chart_pair_cb["values"] = names
        if app.chart_pair_var.get() not in names and names:
            app.chart_pair_var.set(names[0])
    pair = _selected_pair(app)
    if pair:
        _draw_chart_only(app, pair)
    if hasattr(app, "chart_dom_var") and app.chart_dom_var.get():
        try:
            from tools import mini_dom_ui as mdom
            mdom.refresh_mini_dom(app)
        except Exception:
            pass

def _draw_chart_only(app, pair):
    cv = getattr(app, "chart_canvas", None)
    if cv is None or not pair:
        return
    cv.delete("all")
    w = max(cv.winfo_width(), 460)
    h = max(cv.winfo_height(), 280)

    la, lb, series = compute_pair_series(pair, max_points=180)
    mode = pair.get("mode", "diff_rub")
    unit = "%" if mode == "ratio_pct" else " ₽"
    th = abs(float(pair.get("entry_th") or 0))
    ex = float(pair.get("exit_th") or 0)
    src = mr.get_active_source()
    ftxt = _formula_text(la, lb, mode)

    if hasattr(app, "chart_legs_hint_lbl"):
        app.chart_legs_hint_lbl.config(
            text=f"Формула: {ftxt}   |   На +{th:.2f}{unit}: ПРОДАЁМ {la} + ПОКУПАЕМ {lb}   |   На -{th:.2f}{unit}: ПОКУПАЕМ {la} + ПРОДАЁМ {lb}   (2×клик по линии = точная цена)"
        )

    if not series:
        if hasattr(app, "chart_info_lbl"):
            app.chart_info_lbl.config(text=f"Источник: {src} | {la} / {lb} | Ожидание сделок в ленте")
        cv.create_text(w // 2, h // 2, text=f"Ожидание тиков по {la} и {lb} ({src})...", fill=MUTED, font=FONT)
        return

    vals = [x[1] for x in series]
    last_ts, last_v, last_pa, last_pb = series[-1]
    if hasattr(app, "chart_info_lbl"):
        app.chart_info_lbl.config(
            text=f"{src} | Нога A ({la})={last_pa}   Нога B ({lb})={last_pb}   |   Текущий спред: {last_v:+.4f}{unit}"
        )

    bb_up, bb_mid, bb_dn = [], [], []
    use_bb = bool(app.chart_bb_var.get()) if hasattr(app, "chart_bb_var") else True
    if use_bb and len(vals) >= 5:
        for i in range(len(vals)):
            win = vals[max(0, i - 19):i + 1]
            m = sum(win) / len(win)
            sd = math.sqrt(sum((x - m) ** 2 for x in win) / len(win))
            bb_mid.append(m)
            bb_up.append(m + 2.0 * sd)
            bb_dn.append(m - 2.0 * sd)

    auto_zoom = bool(app.chart_zoom_var.get()) if hasattr(app, "chart_zoom_var") else True
    all_y = list(vals) + (bb_up + bb_dn if auto_zoom else ([th, -th, ex] + bb_up + bb_dn))
    y_min, y_max = min(all_y), max(all_y)
    span = max(y_max - y_min, 0.002 if mode == "pct" else 0.01)
    y_min -= span * 0.16
    y_max += span * 0.16

    left, right, top_m, bot_m = 82, w - 74, 24, h - 24
    plot_w = max(right - left, 50)
    plot_h = max(bot_m - top_m, 50)

    def _to_y(v):
        return bot_m - (v - y_min) / (y_max - y_min) * plot_h

    def _to_x(idx):
        return (left + plot_w / 2) if len(vals) == 1 else (left + idx / (len(vals) - 1) * plot_w)

    # Лёгкая биржевая сетка (4 шага) и ценовая шкала справа
    cv.create_rectangle(left, top_m, right, bot_m, outline="#263042", width=1)
    for gi in range(5):
        gv = y_min + (y_max - y_min) * gi / 4.0
        gy = _to_y(gv)
        cv.create_line(left, gy, right, gy, fill="#1c2432", width=1)
        cv.create_text(right + 5, gy, text=f"{gv:+.4f}{unit}", fill=MUTED, anchor="w", font=("Consolas", 8))

    st = getattr(app, "_chart_drag_state", None)
    if st is not None:
        st["y_min"], st["y_max"], st["top_m"], st["bot_m"] = y_min, y_max, top_m, bot_m
        st["lines"] = {"entry_pos": _to_y(th), "entry_neg": _to_y(-th), "exit": _to_y(ex)}

    for lvl, col, dash, lbl in [
        (th, RED, (4, 4), f"+{th:.2f}{unit}"),
        (-th, GREEN, (4, 4), f"-{th:.2f}{unit}"),
        (ex, ACCENT, (2, 4), f"Выход {ex:.2f}{unit}"),
    ]:
        if y_min <= lvl <= y_max:
            yy = _to_y(lvl)
            cv.create_line(left, yy, right, yy, fill=col, dash=dash, width=2)
            cv.create_text(left - 6, yy, text=lbl, fill=col, anchor="e", font=("Consolas", 8, "bold"))

    # Если пороги за пределами автозума — компактные маячки сверху/снизу
    if auto_zoom:
        if th > y_max:
            cv.create_text(left + 6, top_m + 9, text=f"▲ Вход +{th:.2f}{unit}", fill=RED, anchor="w", font=("Consolas", 8, "bold"))
        if -th < y_min:
            cv.create_text(left + 6, bot_m - 9, text=f"▼ Вход -{th:.2f}{unit}", fill=GREEN, anchor="w", font=("Consolas", 8, "bold"))
        elif ex < y_min:
            cv.create_text(left + 6, bot_m - 9, text=f"▼ Выход {ex:.2f}{unit}", fill=ACCENT, anchor="w", font=("Consolas", 8, "bold"))

    if use_bb and len(bb_up) == len(vals) and len(vals) >= 2:
        pts_u, pts_m, pts_d = [], [], []
        for i in range(len(vals)):
            xx = _to_x(i)
            pts_u.extend([xx, _to_y(bb_up[i])])
            pts_m.extend([xx, _to_y(bb_mid[i])])
            pts_d.extend([xx, _to_y(bb_dn[i])])
        cv.create_line(*pts_u, fill="#38bdf8", width=1)
        cv.create_line(*pts_m, fill="#94a3b8", dash=(2, 2), width=1)
        cv.create_line(*pts_d, fill="#38bdf8", width=1)

    if len(vals) >= 2:
        pts = []
        for i, v in enumerate(vals):
            pts.extend([_to_x(i), _to_y(v)])
        cv.create_line(*pts, fill="#f8fafc", width=2)
        vmax, vmin = max(vals), min(vals)
        imax, imin = vals.index(vmax), vals.index(vmin)
        cv.create_text(_to_x(imax), max(top_m + 8, _to_y(vmax) - 9), text=f"Макс {vmax:+.4f}", fill=RED, font=("Consolas", 7, "bold"))
        cv.create_text(_to_x(imin), min(bot_m - 8, _to_y(vmin) + 9), text=f"Мин {vmin:+.4f}", fill=GREEN, font=("Consolas", 7, "bold"))
    else:
        cx, cy = _to_x(0), _to_y(vals[0])
        cv.create_oval(cx - 4, cy - 4, cx + 4, cy + 4, fill="#f8fafc", outline="")

    ly = _to_y(last_v)
    lx = _to_x(len(vals) - 1)
    lcol = RED if last_v >= th else (GREEN if last_v <= -th else YELLOW)
    cv.create_oval(lx - 3, ly - 3, lx + 3, ly + 3, fill=lcol, outline="")
    cv.create_rectangle(right + 2, ly - 8, w - 2, ly + 8, fill="#1e293b", outline=lcol)
    cv.create_text(right + 5, ly, text=f"{last_v:+.4f}", fill=lcol, anchor="w", font=("Consolas", 8, "bold"))
