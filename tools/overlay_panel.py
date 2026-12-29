# -*- coding: utf-8 -*-
"""
tools/overlay_panel.py — встраиваемая панель Оверлей для shell.py.
Strip'ы — Toplevel окна поверх экрана. Управление — во вкладке shell.
"""
import json
import time
import tkinter as tk
from collections import defaultdict
from pathlib import Path

NSLOTS = 10
GREEN, RED = "#3fb950", "#f85149"
YELLOW = "#ffd166"
D_COLOR = "#00d4ff"
CELL_BG = "#10151c"
IDLE_BG = "#0b0f14"
IDLE_FG = "#3a4350"
SEL_BG = "#2a3542"
TRANS = "#010101"
BG = "#10151c"
BG3 = "#1c2430"
FG = "#c9d1d9"
MUTED = "#8b949e"
FONT = ("Consolas", 9, "bold")
FONT_ST = ("Consolas", 9, "bold", "overstrike")
FONT_GUIDE = ("Consolas", 9, "bold")
FONT_D = ("Consolas", 8, "bold")
FONT_UI = ("Segoe UI", 10)


def _parse_cell_text(raw):
    return [t.upper() for t in (raw or "").split() if t][:5]


class OverlayPanel:
    def __init__(self, parent_frame, root, data_dir):
        self.parent = parent_frame
        self.root = root
        self.data_dir = Path(data_dir)
        self.layout_path = self.data_dir / "overlay_layout.json"
        try:
            if self.layout_path.exists():
                _ld = json.loads(self.layout_path.read_text(encoding="utf-8"))
                for _st in _ld.get("strips") or []:
                    _st["visible"] = False
                self.layout_path.write_text(json.dumps(_ld, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        self.live_path = self.data_dir / "entities_live.json"
        self.live_int_path = self.data_dir / "entities_live_interval.json"

        self.source = "baseline"
        self.lay = self._load_layout()
        self.strips = []
        self.cell_boxes = []
        self.vis_vars = []
        self.sel_var = tk.IntVar(value=int(self.lay.get("sel", 0)))
        self.guide_var = tk.BooleanVar(value=bool(self.lay.get("guide", False)))
        self.alpha_var = tk.DoubleVar(value=float(self.lay.get("alpha", 0.85)))
        self._save_job = None
        self._running = False

        self._build_ui()
        self._create_strips()
        self.start()

    def _load_layout(self):
        try:
            with open(self.layout_path, "r", encoding="utf-8") as f:
                lay = json.load(f)
        except Exception:
            lay = {}
        lay.setdefault("alpha", 0.85)
        lay.setdefault("guide", False)
        lay.setdefault("sel", 0)
        strips = lay.setdefault("strips", [])
        for s in strips:
            t = s.get("tickers")
            cells = []
            if isinstance(t, list):
                for item in t:
                    if isinstance(item, list):
                        cells.append([str(x).upper() for x in item if str(x).strip()])
                    elif isinstance(item, str) and item.strip():
                        cells.append(_parse_cell_text(item))
            s["tickers"] = (cells + [[] for _ in range(NSLOTS)])[:NSLOTS]
        while len(strips) < 2:
            strips.append({
                "visible": len(strips) == 0,
                "x": 80, "y": 100 + 60 * len(strips),
                "w": 1200, "h": 46,
                "tickers": [[] for _ in range(NSLOTS)]
            })
        return lay

    def _save_layout(self):
        try:
            data = {
                "alpha": self.alpha_var.get(),
                "guide": self.guide_var.get(),
                "sel": self.sel_var.get(),
                "strips": [s.cfg_state() for s in self.strips]
            }
            tmp = str(self.layout_path) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, self.layout_path)
        except Exception:
            pass

    def _schedule_save(self):
        if self._save_job:
            return
        self._save_job = self.root.after(800, self._do_save)

    def _do_save(self):
        self._save_job = None
        self._save_layout()

    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}

        # Source selector
        src_frame = tk.Frame(self.parent, bg=BG)
        src_frame.pack(fill="x", padx=6, pady=(6, 2))
        tk.Label(src_frame, text="Источник:", bg=BG, fg=MUTED, font=FONT_UI).pack(side="left")
        self.source_var = tk.StringVar(value="baseline")
        for val, txt in [("baseline", "Эталон"), ("challenger", "Кандидат"), ("both", "Оба")]:
            tk.Radiobutton(src_frame, text=txt, variable=self.source_var, value=val,
                          bg=BG, fg=FG, selectcolor=BG3, font=FONT_UI,
                          command=self._on_source_change).pack(side="left", padx=4)

        # Strip visibility
        vis_frame = tk.Frame(self.parent, bg=BG)
        vis_frame.pack(fill="x", padx=6, pady=2)
        self.vis_vars = []
        for i in range(2):
            v = tk.BooleanVar(value=bool(self.lay["strips"][i].get("visible", i == 0)))
            cb = tk.Checkbutton(vis_frame, text=f"Полоса {i+1} видна", variable=v,
                               bg=BG, fg=FG, selectcolor=BG3, font=FONT_UI,
                               command=lambda i=i, v=v: self._on_vis(i, v))
            cb.pack(side="left", padx=8)
            self.vis_vars.append(v)

        # Active strip
        sel_frame = tk.Frame(self.parent, bg=BG)
        sel_frame.pack(fill="x", padx=6, pady=2)
        tk.Label(sel_frame, text="Активная полоса (стрелки двигают):", bg=BG, fg=MUTED, font=FONT_UI).pack(side="left")
        for txt, val in [("Полоса 1", 0), ("Полоса 2", 1), ("нет", -1)]:
            tk.Radiobutton(sel_frame, text=txt, variable=self.sel_var, value=val,
                          bg=BG, fg=FG, selectcolor=BG3, font=FONT_UI,
                          command=self._on_sel).pack(side="left", padx=6)

        # Cell editors
        for i in range(2):
            tk.Label(self.parent, text=f"Ячейки полосы {i+1} (тикеры через пробел):",
                    bg=BG, fg=MUTED, font=FONT_UI).pack(fill="x", padx=6, pady=(4, 0))
            row = tk.Frame(self.parent, bg=BG)
            row.pack(fill="x", padx=6, pady=2)
            boxes = []
            for j in range(NSLOTS):
                b = tk.Text(row, width=9, height=3, font=("Consolas", 9, "bold"),
                           wrap="none", bg=BG3, fg=FG, insertbackground=FG, relief="flat")
                b.insert("1.0", "\n".join(self.lay["strips"][i]["tickers"][j]))
                b.pack(side="left", padx=1)
                b.bind("<FocusOut>", lambda ev, si=i: self._on_cells(si))
                boxes.append(b)
            self.cell_boxes.append(boxes)

        # Guide mode
        tk.Checkbutton(self.parent, text="Режим разметки (все ячейки видны для настройки)",
                      variable=self.guide_var, bg=BG, fg=FG, selectcolor=BG3, font=FONT_UI,
                      command=self._on_guide).pack(fill="x", padx=6, pady=2)

        # Alpha
        alpha_frame = tk.Frame(self.parent, bg=BG)
        alpha_frame.pack(fill="x", padx=6, pady=2)
        tk.Label(alpha_frame, text="Прозрачность:", bg=BG, fg=MUTED, font=FONT_UI).pack(side="left")
        sc = tk.Scale(alpha_frame, from_=0.2, to=1.0, resolution=0.05, orient="horizontal",
                     length=300, variable=self.alpha_var, command=self._on_alpha)
        sc.pack(side="left", padx=8)

        # Info
        self.info_lbl = tk.Label(self.parent, text="—", bg=BG, fg=MUTED, font=FONT_UI, anchor="w")
        self.info_lbl.pack(fill="x", padx=6, pady=4)

    def _create_strips(self):
        for i in range(2):
            strip = _Strip(self, i, self.lay["strips"][i])
            self.strips.append(strip)

    def _on_source_change(self):
        self.source = self.source_var.get()

    def _on_vis(self, i, v):
        if v.get():
            self.strips[i].deiconify()
        else:
            self.strips[i].withdraw()
        self._schedule_save()

    def _on_sel(self):
        self.lay["sel"] = self.sel_var.get()
        self._schedule_save()

    def _on_cells(self, si):
        grp = [_parse_cell_text(b.get("1.0", "end")) for b in self.cell_boxes[si]]
        self.strips[si].cells_grp = grp
        self._schedule_save()

    def _on_guide(self):
        self.lay["guide"] = self.guide_var.get()
        self._schedule_save()

    def _on_alpha(self, val):
        for s in self.strips:
            s.apply_alpha(float(val))
        self._schedule_save()

    def start(self):
        if not self._running:
            self._running = True
            self._refresh()

    def stop(self):
        self._running = False

    def _load_live(self):
        files = []
        if self.source == "baseline":
            files = [self.live_path]
        elif self.source == "challenger":
            files = [self.live_int_path]
        elif self.source == "both":
            files = [self.live_path, self.live_int_path]
        clusters = []
        updated_ms = 0
        for path in files:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    j = json.load(f)
                clusters.extend(j.get("clusters", []))
                updated_ms = max(updated_ms, j.get("updated_ms", 0))
            except Exception:
                pass
        return {"updated_ms": updated_ms, "clusters": clusters}

    def _refresh(self):
        if not self._running:
            return
        data = self._load_live()
        by = defaultdict(list)
        for c in data.get("clusters", []):
            by[(c.get("symbol"), c.get("side"))].append(c)
        now = time.time()
        guide = self.guide_var.get()
        sel = self.sel_var.get()

        for si, strip in enumerate(self.strips):
            w = strip.winfo_width()
            h = strip.winfo_height()
            if w < 10:
                continue
            cw = w / NSLOTS
            for i in range(NSLOTS):
                grp = strip.cells_grp[i]
                for side, cell, d_lbl in (("buy", strip.cells[i][0], strip.d_labels[i][0]),
                                          ("sell", strip.cells[i][1], strip.d_labels[i][1])):
                    cands = []
                    for s in grp:
                        cands.extend(by.get((s, side), []))
                    if not cands:
                        d_lbl.place_forget()
                        if guide:
                            g = strip.guides[i]
                            g.config(fg=IDLE_FG, bg=SEL_BG if strip.idx == sel else IDLE_BG,
                                    text="\n".join(grp) if grp else str(i + 1))
                            g.place(x=int(i * cw), y=0, width=int(cw), height=h)
                        else:
                            strip.guides[i].place_forget()
                        cell.config(text="", bg=TRANS)
                        continue

                    best = sorted(cands, key=lambda c: c.get("vpm", 0), reverse=True)[0]
                    is_wait = best.get("waiting_price", False)
                    sym = best.get("symbol", "")
                    if sym == "CNY000000TOD":
                        sym = "TOD"
                    elif sym == "CNYRUB_TOM":
                        sym = "TOM"
                    qty = int(best.get("qty", 0))
                    is_interval = (best.get("detector") == "interval")

                    if is_wait:
                        debt = best.get("debt_lots", 0)
                        cell.config(text=f"⏸{debt} {sym[:6]} {qty}", fg=YELLOW, font=FONT)
                    else:
                        last_t = best.get("last_time", now)
                        iv = best.get("interval", 1.0)
                        cd = int(round(last_t + iv - now))
                        if cd < 0:
                            cd = 0
                        is_striking = (now - last_t) < 1.5
                        cell.config(text=f"{cd} {sym[:6]} {qty}",
                                   fg=(GREEN if side == "buy" else RED),
                                   font=FONT_ST if is_striking else FONT)

                    cell.config(bg=CELL_BG)
                    if side == "buy":
                        cell.place(x=int(i * cw), y=0, width=int(cw / 2), height=h)
                        d_x = int(i * cw + cw / 2 - 14)
                    else:
                        cell.place(x=int(i * cw + cw / 2), y=0, width=int(cw / 2), height=h)
                        d_x = int(i * cw + cw - 14)
                    if is_interval:
                        d_lbl.config(text="D")
                        d_lbl.place(x=d_x, y=0, width=14, height=14)
                    else:
                        d_lbl.place_forget()
                    strip.guides[i].place_forget()

        n_clusters = len(data.get("clusters", []))
        upd = data.get("updated_ms", 0)
        age = int((time.time() * 1000 - upd) / 1000) if upd else -1
        self.info_lbl.config(text=f"кластеров: {n_clusters} | обновлено: {age}с | источник: {self.source}")
        self.root.after(250, self._refresh)


class _Strip(tk.Toplevel):
    def __init__(self, panel, idx, cfg):
        super().__init__(panel.root)
        self.panel = panel
        self.idx = idx
        self.cells_grp = (cfg.get("tickers") or [[] for _ in range(NSLOTS)])[:NSLOTS]
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=TRANS)
        self.attributes("-transparentcolor", TRANS)
        self.geometry("%dx%d+%d+%d" % (
            cfg.get("w", 1200), cfg.get("h", 46),
            cfg.get("x", 80), cfg.get("y", 100)
        ))
        self.cells = []
        self.guides = []
        self.d_labels = []
        for i in range(NSLOTS):
            buy = tk.Label(self, font=FONT, anchor="center", justify="center",
                          bg=CELL_BG, fg=GREEN, bd=0)
            sell = tk.Label(self, font=FONT, anchor="center", justify="center",
                           bg=CELL_BG, fg=RED, bd=0)
            for lab in (buy, sell):
                lab.bind("<ButtonPress-1>", lambda e: setattr(self, "_dx", e.x))
                lab.bind("<B1-Motion>", lambda e: self._drag(e))
            self.cells.append([buy, sell])
            g = tk.Label(self, font=FONT_GUIDE, anchor="center",
                        bg=IDLE_BG, fg=IDLE_FG, bd=0)
            self.guides.append(g)
            d_buy = tk.Label(self, font=FONT_D, anchor="center",
                            bg=CELL_BG, fg=D_COLOR, bd=0, text="")
            d_sell = tk.Label(self, font=FONT_D, anchor="center",
                             bg=CELL_BG, fg=D_COLOR, bd=0, text="")
            self.d_labels.append([d_buy, d_sell])
        self.bind("<Configure>", lambda e: self._place_cells())
        self._place_cells()
        if not cfg.get("visible", True):
            self.withdraw()

    def _place_cells(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10:
            return
        cw = w / NSLOTS
        for i, (buy, sell) in enumerate(self.cells):
            buy.place(x=int(i * cw), y=0, width=int(cw / 2), height=h)
            sell.place(x=int(i * cw + cw / 2), y=0, width=int(cw / 2), height=h)
            self.d_labels[i][0].place_forget()
            self.d_labels[i][1].place_forget()

    def _drag(self, e):
        self.geometry("+%d+%d" % (
            self.winfo_x() + e.x - self._dx,
            self.winfo_y() + e.y - self._dx
        ))
        self.panel._schedule_save()

    def apply_alpha(self, a):
        try:
            self.attributes("-alpha", a)
        except tk.TclError:
            pass

    def cfg_state(self):
        return {
            "visible": bool(self.winfo_viewable()),
            "x": self.winfo_x(),
            "y": self.winfo_y(),
            "w": self.winfo_width(),
            "h": self.winfo_height(),
            "tickers": self.cells_grp
        }
