# -*- coding: utf-8 -*-
"""
tools/robot_manage_ui.py — форма редактирования параметров робота, удаление и ПКМ-меню.
"""
import json
import tkinter as tk
from tkinter import messagebox, ttk

from tools import paper_engine as pe

BG, BG2, BG3 = "#14161a", "#1c1f26", "#262b35"
FG, MUTED, ACCENT = "#e6e8ec", "#8b92a0", "#4ea1ff"
GREEN, RED = "#3fb950", "#f85149"
FONT, FONT_B, FONT_MONO = ("Segoe UI", 9), ("Segoe UI", 9, "bold"), ("Consolas", 9)

def _refresh_all(app):
    try:
        from tools import paper_ui as pui
        pui.refresh_pult_robots(app)
        pui.refresh_trade_tab(app)
    except Exception:
        pass
    if hasattr(app, "_robots_refresh"):
        try:
            app._robots_refresh()
        except Exception:
            pass

def confirm_delete_robot(app, rid):
    r = pe.get_robot(rid)
    if not r:
        return
    if not messagebox.askyesno("Удаление робота", f"Удалить робота «{r.get('name')}» ({rid})?", parent=app.root):
        return
    ok, err = pe.delete_robot(rid, force=False)
    if not ok and err == "has_position":
        if messagebox.askyesno("Открытая позиция", "У робота есть открытая позиция. Закрыть её по рынку и удалить робота?", parent=app.root):
            ok, err = pe.delete_robot(rid, force=True)
        else:
            return
    if ok:
        _refresh_all(app)
    else:
        messagebox.showerror("Ошибка", str(err), parent=app.root)

def open_robot_editor(app, rid):
    r = pe.get_robot(rid)
    if not r:
        return
    p = dict(r.get("params") or {})
    is_pair = (r.get("strategy") == "pair_spread")
    is_grid = (r.get("strategy") == "funding_grid")

    win = tk.Toplevel(app.root)
    win.title(f"Параметры робота: {r.get('name')} ({rid})")
    win.configure(bg=BG)
    win.geometry("450x540")
    win.transient(app.root)
    win.grab_set()

    frm = tk.Frame(win, bg=BG)
    frm.pack(fill="both", expand=True, padx=12, pady=10)

    def _row(lbl_txt, default_val):
        row = tk.Frame(frm, bg=BG)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=lbl_txt, bg=BG, fg=FG, font=FONT, width=26, anchor="w").pack(side="left")
        ent = tk.Entry(row, bg=BG2, fg=FG, insertbackground=FG, relief="flat", font=FONT_MONO)
        ent.insert(0, str(default_val))
        ent.pack(side="right", fill="x", expand=True)
        return ent

    e_name = _row("Название робота:", r.get("name") or "")
    v_rev = tk.BooleanVar(value=bool(p.get("allow_reversal", True)))
    tk.Checkbutton(frm, text="Разрешить переворот (BUY ⇄ SELL)", variable=v_rev,
                   bg=BG, fg=FG, selectcolor=BG3, activebackground=BG, activeforeground=FG, font=FONT).pack(anchor="w", pady=2)

    if is_pair:
        lv_txt = ", ".join(str(x) for x in (p.get("levels") or [0.3, 0.4]))
        e_levels = _row("Ступени входа/добора:", lv_txt)
        e_ma = _row("Объём ноги A (контр./лот):", p.get("mult_a", 1))
        e_mb = _row("Объём ноги B (контр./лот):", p.get("mult_b", 1))
        e_exit = _row("Уровень выхода (обычно 0.0):", p.get("exit_th", 0.0))
        v_opp = tk.BooleanVar(value=bool(p.get("hold_to_opposite", False)))
        tk.Checkbutton(frm, text="Тянуть позицию до противоположного края", variable=v_opp,
                       bg=BG, fg=FG, selectcolor=BG3, activebackground=BG, activeforeground=FG, font=FONT).pack(anchor="w", pady=2)
        v_flat = tk.BooleanVar(value=bool(p.get("flat_scalp", False)))
        tk.Checkbutton(frm, text="Режим пипсовки во флэте (набирать и скидывать от средней)", variable=v_flat,
                       bg=BG, fg=ACCENT, selectcolor=BG3, activebackground=BG, activeforeground=FG, font=FONT).pack(anchor="w", pady=2)
        e_fstep = _row("Шаг набора во флэте (₽/%):", p.get("scalp_step", 0.40))
        e_ftp = _row("Тейк сброса во флэте (₽/%):", p.get("scalp_tp", 0.30))
        e_fmax = _row("Макс. ступеней во флэте:", p.get("scalp_max_units", 5))
    elif is_grid:
        e_gstep = _row("Шаг продажи вверх (пунктов):", p.get("step_pts", 10))
        e_gtp = _row("Тейк откупа вниз (пунктов):", p.get("tp_pts", 10))
        e_gmax = _row("Макс. лотов в сетке:", p.get("max_lots", 10))
        e_gcore = _row("Стартовое ядро на фандинг:", p.get("base_core_lots", 1))
        e_gcoremax = _row("Макс. ядро на фандинг:", p.get("max_core_lots", 5))
        e_gprof = _row("Прибыль ₽ для +1 к ядру:", p.get("profit_per_core_rub", 150.0))
    else:
        e_mult = _row("Множитель лота:", p.get("lot_multiplier", 1.0))

    tk.Label(frm, text="Доп. параметры (JSON):", bg=BG, fg=MUTED, font=FONT).pack(anchor="w", pady=(8, 2))
    txt_json = tk.Text(frm, height=6, bg=BG2, fg=FG, insertbackground=FG, relief="flat", font=FONT_MONO)
    txt_json.insert("1.0", json.dumps(p, ensure_ascii=False, indent=2))
    txt_json.pack(fill="both", expand=True, pady=(0, 8))

    def _save():
        try:
            extra = json.loads(txt_json.get("1.0", "end").strip() or "{}")
            extra["allow_reversal"] = bool(v_rev.get())
            if is_pair:
                lvs = [float(x.strip().replace(",", ".")) for x in e_levels.get().split(",") if x.strip()]
                if not lvs:
                    raise ValueError("Укажи хотя бы один порог входа")
                extra["levels"] = lvs
                extra["mult_a"] = max(1, int(e_ma.get().strip()))
                extra["mult_b"] = max(1, int(e_mb.get().strip()))
                extra["exit_th"] = float(e_exit.get().strip().replace(",", "."))
                extra["hold_to_opposite"] = bool(v_opp.get())
                extra["flat_scalp"] = bool(v_flat.get())
                extra["scalp_step"] = float(e_fstep.get().strip().replace(",", "."))
                from tools import pair_spread_runner as psr
                la_r, lb_r, _ = psr._resolve_pair_legs(r)
                min_tp = psr.calc_min_profitable_tp(la_r, lb_r, extra.get("mode", "diff_rub"), extra["mult_a"], extra["mult_b"])
                raw_tp = float(e_ftp.get().strip().replace(",", "."))
                if raw_tp < min_tp:
                    messagebox.showwarning("Минимальный тейк", f"Тейк {raw_tp} не покроет комиссию и спред стакана.\nУстановлен минимально-выгодный порог: {min_tp}.", parent=win)
                    raw_tp = min_tp
                extra["scalp_tp"] = raw_tp
                extra["scalp_max_units"] = max(1, int(e_fmax.get().strip()))
            elif is_grid:
                extra["step_pts"] = max(1, int(e_gstep.get().strip()))
                extra["tp_pts"] = max(1, int(e_gtp.get().strip()))
                extra["max_lots"] = max(1, int(e_gmax.get().strip()))
                extra["base_core_lots"] = max(0, int(e_gcore.get().strip()))
                extra["max_core_lots"] = max(1, int(e_gcoremax.get().strip()))
                extra["profit_per_core_rub"] = float(e_gprof.get().strip().replace(",", "."))
            else:
                extra["lot_multiplier"] = float(e_mult.get().strip().replace(",", "."))
            pe.update_robot_params(rid, extra, new_name=e_name.get())
            _refresh_all(app)
            win.destroy()
        except Exception as ex:
            messagebox.showerror("Ошибка ввода", str(ex), parent=win)

    bbar = tk.Frame(frm, bg=BG)
    bbar.pack(fill="x")
    tk.Button(bbar, text="Сохранить", command=_save, bg="#254e2b", fg="white", relief="flat", font=FONT_B, padx=12, pady=4).pack(side="right", padx=2)
    tk.Button(bbar, text="Отмена", command=win.destroy, bg=BG3, fg=FG, relief="flat", font=FONT, padx=10, pady=4).pack(side="right", padx=2)
def _bind_row_menu(tv, build_fn):
    def _on_rclick(event):
        iid = tv.identify_row(event.y)
        if not iid:
            return
        tv.selection_set(iid)
        menu = tk.Menu(tv, tearoff=0, bg=BG2, fg=FG, activebackground=ACCENT, activeforeground="white", font=FONT)
        build_fn(menu, iid)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
    tv.bind(chr(60) + "Button-3" + chr(62), _on_rclick)

def _robot_menu_items(app, menu, rid):
    r = pe.get_robot(rid)
    if not r:
        return
    st = r.get("status", "stopped")
    if st == "running":
        menu.add_command(label="⏹ Остановить", command=lambda: (pe.stop_robot(rid), _refresh_all(app)))
    else:
        menu.add_command(label="▶ Запустить", command=lambda: (pe.start_robot(rid), _refresh_all(app)))
    menu.add_command(label="⇄ Перевернуть (BUY/SELL)", command=lambda: (pe.toggle_robot_side(rid), _refresh_all(app)))
    menu.add_command(label="⚙ Параметры...", command=lambda: open_robot_editor(app, rid))
    menu.add_separator()
    if r.get("strategy") != "pair_spread":
        menu.add_command(label="🟢 Тест вход (1)", command=lambda: (pe.open_position(rid, 1, reason="ctx_menu"), _refresh_all(app)))
        menu.add_command(label="🔴 Закрыть позу", command=lambda: (pe.close_position(rid, reason="ctx_menu"), _refresh_all(app)))
    else:
        menu.add_command(label="🔴 Закрыть обе ноги", command=lambda: (_close_pair_now(app, rid)))
    menu.add_separator()
    menu.add_command(label="🗑 Удалить робота...", command=lambda: confirm_delete_robot(app, rid))

def _close_pair_now(app, rid):
    from tools import pair_spread_runner as psr
    s = pe.load_settings()
    r = next((x for x in s.get("robots") or [] if x.get("id") == rid), None)
    if r:
        psr._close_both_legs(s, r, "ctx_menu")
        _refresh_all(app)

def bind_all_context_menus(app):
    # 1. Таблица роботов на вкладке "Роботы"
    if hasattr(app, "robots_tv"):
        _bind_row_menu(app.robots_tv, lambda m, iid: _robot_menu_items(app, m, iid))

    # 2. Таблица роботов на "Пульте"
    if hasattr(app, "pult_robots_tv"):
        _bind_row_menu(app.pult_robots_tv, lambda m, iid: _robot_menu_items(app, m, iid))

    # 3. Таблица счетов на вкладке "Торговля -> Счета"
    if hasattr(app, "trade_acc_tv"):
        def _acc_menu(menu, iid):
            from tools import paper_ui as pui
            app.trade_acc_var.set(iid)
            menu.add_command(label="💰 Депозит / Сброс...", command=lambda: pui._edit_deposit(app))
            menu.add_command(label="📊 Зафиксировать сессию (итог)", command=lambda: pui._finalize(app))
            menu.add_command(label="➕ Новый счёт...", command=lambda: pui._new_account(app))
        _bind_row_menu(app.trade_acc_tv, _acc_menu)

    # 4. Таблица позиций на вкладке "Торговля -> Позиции"
    if hasattr(app, "trade_pos_tv"):
        def _pos_menu(menu, iid):
            vals = app.trade_pos_tv.item(iid, "values") or []
            txt = vals[0] if vals else ""
            if "(" in txt and txt.endswith(")"):
                rid = txt.split("(")[-1][:-1]
                menu.add_command(label="🔴 Закрыть позицию по рынку", command=lambda: (pe.close_position(rid, reason="pos_menu"), _refresh_all(app)))
        _bind_row_menu(app.trade_pos_tv, _pos_menu)
