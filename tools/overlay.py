# -*- coding: utf-8 -*-
import json, os, time, ctypes, argparse
from collections import defaultdict
import tkinter as tk

ROOT   = r"C:\Users\Public\MI_CODES\Qwen_coder"
DATA   = os.path.join(ROOT, "data")
LIVE   = os.path.join(DATA, "entities_live.json")
LIVE_INT = os.path.join(DATA, "entities_live_interval.json")
LAYOUT = os.path.join(DATA, "overlay_layout.json")

NSLOTS = 10
GREEN, RED         = "#3fb950", "#f85149"
GREEN_DIM, RED_DIM = "#1d4429", "#5a1d21"
YELLOW             = "#ffd166"
D_COLOR            = "#00d4ff"
CELL_BG  = "#10151c"
IDLE_BG  = "#0b0f14"
IDLE_FG  = "#3a4350"
SEL_BG   = "#2a3542"
TRANS    = "#010101"

FONT      = ("Consolas", 9, "bold")
FONT_ST   = ("Consolas", 9, "bold", "overstrike")
FONT_GUIDE = ("Consolas", 9, "bold")
FONT_D     = ("Consolas", 8, "bold")

def load_live(source="baseline"):
    files = []
    if source == "baseline":
        files = [LIVE]
    elif source == "challenger":
        files = [LIVE_INT]
    elif source == "both":
        files = [LIVE, LIVE_INT]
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

def parse_cell_text(raw):
    return [t.upper() for t in (raw or "").split() if t][:5]

def load_layout():
    try:
        with open(LAYOUT, "r", encoding="utf-8") as f: lay = json.load(f)
    except: lay = {}
    lay.setdefault("alpha", 0.85)
    lay.setdefault("guide", False)
    lay.setdefault("sel", 0)
    strips = lay.setdefault("strips", [])
    for s in strips:
        t = s.get("tickers")
        cells = []
        if isinstance(t, list):
            for item in t:
                if isinstance(item, list): cells.append([str(x).upper() for x in item if str(x).strip()])
                elif isinstance(item, str) and item.strip(): cells.append(parse_cell_text(item))
        s["tickers"] = (cells + [[] for _ in range(NSLOTS)])[:NSLOTS]
    while len(strips) < 2:
        strips.append({"visible": len(strips) == 0, "x": 80, "y": 100 + 60 * len(strips), "w": 1200, "h": 46, "tickers": [[] for _ in range(NSLOTS)]})
    return lay

def save_layout(lay):
    try:
        with open(LAYOUT, "w", encoding="utf-8") as f: json.dump(lay, f, ensure_ascii=False)
    except: pass

class Strip(tk.Toplevel):
    def __init__(self, app, idx, cfg):
        super().__init__(app.root)
        self.app = app; self.idx = idx
        self.cells_grp = (cfg.get("tickers") or [[] for _ in range(NSLOTS)])[:NSLOTS]
        self.overrideredirect(True); self.attributes("-topmost", True)
        self.configure(bg=TRANS); self.attributes("-transparentcolor", TRANS)
        self.geometry("%dx%d+%d+%d" % (cfg.get("w", 1200), cfg.get("h", 46), cfg.get("x", 80), cfg.get("y", 100)))
        self.cells = []; self.guides = []; self.d_labels = []
        for i in range(NSLOTS):
            buy  = tk.Label(self, font=FONT, anchor="center", justify="center", bg=CELL_BG, fg=GREEN, bd=0)
            sell = tk.Label(self, font=FONT, anchor="center", justify="center", bg=CELL_BG, fg=RED, bd=0)
            for lab in (buy, sell):
                lab.bind("<ButtonPress-1>", lambda e: setattr(self, "_dx", e.x))
                lab.bind("<B1-Motion>", lambda e: self.drag(e))
                lab.bind("<Double-Button-1>", lambda e, ci=i, si=idx: self.app.open_cell_editor(si, ci))
            self.cells.append([buy, sell])
            g = tk.Label(self, font=FONT_GUIDE, anchor="center", bg=IDLE_BG, fg=IDLE_FG, bd=0)
            g.bind("<Double-Button-1>", lambda e, ci=i, si=idx: self.app.open_cell_editor(si, ci))
            self.guides.append(g)
            d_buy = tk.Label(self, font=FONT_D, anchor="center", bg=CELL_BG, fg=D_COLOR, bd=0, text="")
            d_sell = tk.Label(self, font=FONT_D, anchor="center", bg=CELL_BG, fg=D_COLOR, bd=0, text="")
            self.d_labels.append([d_buy, d_sell])
        self.bind("<Configure>", lambda e: self.place_cells())
        self.place_cells()
        if not cfg.get("visible", True): self.withdraw()

    def place_cells(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10: return
        cw = w / NSLOTS
        for i, (buy, sell) in enumerate(self.cells):
            buy.place(x=int(i*cw), y=0, width=int(cw/2), height=h)
            sell.place(x=int(i*cw+cw/2), y=0, width=int(cw/2), height=h)
            # D labels initially hidden (will be placed in refresh)
            self.d_labels[i][0].place_forget()
            self.d_labels[i][1].place_forget()

    def drag(self, e):
        self.geometry("+%d+%d" % (self.winfo_x()+e.x-self._dx, self.winfo_y()+e.y-self._dx))
        self.app.schedule_save()

    def apply_alpha(self, a):
        try: self.attributes("-alpha", a)
        except tk.TclError: pass

    def cfg_state(self):
        return {"visible": bool(self.winfo_viewable()), "x": self.winfo_x(), "y": self.winfo_y(), "w": self.winfo_width(), "h": self.winfo_height(), "tickers": self.cells_grp}

class App:
    def __init__(self):
        parser = argparse.ArgumentParser()
        parser.add_argument("--source", choices=["baseline", "challenger", "both"], default="baseline")
        args, _ = parser.parse_known_args()
        self.source = args.source

        self.root = tk.Tk(); self.root.title("Overlay"); self.root.geometry("760x560"); self.root.attributes("-topmost", True)
        self.lay = load_layout()
        self.strips = [Strip(self, i, self.lay["strips"][i]) for i in range(2)]

        self.alpha = float(self.lay.get("alpha", 0.85))
        for s in self.strips: s.apply_alpha(self.alpha)

        self.state = {}; self._save_job = None; self._hk = False; self._kprev = set(); self._editor = None
        self.build_panel(); self.refresh(); self.hotkey_loop(); self.key_loop()
        self.root.protocol("WM_DELETE_WINDOW", self.quit_app)
        self.root.mainloop()

    def build_panel(self):
        pad = {"padx": 8, "pady": 4}
        self.vis = []
        for i, s in enumerate(self.strips):
            v = tk.BooleanVar(value=bool(self.lay["strips"][i].get("visible", True)))
            cb = tk.Checkbutton(self.root, text="Strip %d visible" % (i+1), variable=v, command=lambda i=i, v=v: self.on_vis(i, v))
            cb.grid(row=i, column=0, sticky="w", **pad)
            self.vis.append(v)

        tk.Label(self.root, text="Active strip (arrow control):").grid(row=4, column=0, sticky="w", **pad)
        self.sel_var = tk.IntVar(value=int(self.lay.get("sel", 0)))
        f = tk.Frame(self.root)
        f.grid(row=5, column=0, sticky="w", **pad)
        for txt, val in (("Strip 1", 0), ("Strip 2", 1), ("none", -1)):
            tk.Radiobutton(f, text=txt, variable=self.sel_var, value=val, command=self.on_sel).pack(side="left", padx=6)

        self.cell_boxes = []
        for i, s in enumerate(self.strips):
            tk.Label(self.root, text="Strip %d, cells 1-10 (tickers in columns):" % (i+1)).grid(row=6+i*2, column=0, sticky="w", **pad)
            row = tk.Frame(self.root)
            row.grid(row=7+i*2, column=0, sticky="w", **pad)
            boxes = []
            for j in range(NSLOTS):
                b = tk.Text(row, width=9, height=3, font=("Consolas", 10, "bold"), wrap="none")
                b.insert("1.0", "\n".join(s.cells_grp[j]))
                b.grid(row=0, column=j, padx=1)
                b.bind("<FocusOut>", lambda ev, si=i: self.on_cells(si))
                boxes.append(b)
            self.cell_boxes.append(boxes)

        self.guide_var = tk.BooleanVar(value=bool(self.lay.get("guide", False)))
        tk.Checkbutton(self.root, text="Layout mode (all cells visible for setup)", variable=self.guide_var, command=self.on_guide).grid(row=10, column=0, sticky="w", **pad)

        tk.Label(self.root, text="Strip transparency:").grid(row=11, column=0, sticky="w", **pad)
        sc = tk.Scale(self.root, from_=0.2, to=1.0, resolution=0.05, orient="horizontal", length=300, command=self.on_alpha)
        sc.set(self.alpha)
        sc.grid(row=12, column=0, sticky="we", **pad)

        tk.Label(self.root,
                 text="F9 - show/hide pulpit.\n"
                      "Active strip moves with ARROWS (10 px),\n"
                      "Shift+arrows - 1 px,\n"
                      "Ctrl+arrows - resize (left/right width, up/down height).\n"
                      "Edit tickers: boxes here OR double-click cell on strip.\n"
                      "Settings save automatically.\n"
                      "Source: %s" % self.source).grid(row=13, column=0, sticky="w", **pad)

        self.on_sel()

    def on_cells(self, si):
        grp = [parse_cell_text(b.get("1.0", "end")) for b in self.cell_boxes[si]]
        self.strips[si].cells_grp = grp; self.schedule_save()

    def open_cell_editor(self, si, ci):
        if self._editor and self._editor.winfo_exists(): self._editor.destroy()
        top = tk.Toplevel(self.root); self._editor = top; top.attributes("-topmost", True)
        e = tk.Entry(top, width=34, font=("Consolas", 11, "bold")); e.insert(0, " ".join(self.strips[si].cells_grp[ci])); e.pack(padx=10, pady=10)
        def apply(_=None):
            toks = parse_cell_text(e.get()); self.strips[si].cells_grp[ci] = toks
            b = self.cell_boxes[si][ci]; b.delete("1.0", "end"); b.insert("1.0", "\n".join(toks))
            self.schedule_save(); top.destroy()
        e.bind("<Return>", apply); e.bind("<FocusOut>", apply); e.focus_set()

    def on_sel(self): self.lay["sel"] = self.sel_var.get(); self.schedule_save()
    def on_guide(self): self.lay["guide"] = self.guide_var.get(); self.schedule_save()

    def on_vis(self, i, v):
        if v.get(): self.strips[i].deiconify(); self.strips[i].place_cells()
        else: self.strips[i].withdraw()
        self.schedule_save()

    def on_alpha(self, val):
        self.alpha = float(val)
        for s in self.strips: s.apply_alpha(self.alpha)
        self.schedule_save()

    def schedule_save(self):
        if self._save_job: return
        self._save_job = self.root.after(800, self.do_save)

    def do_save(self):
        self._save_job = None
        save_layout({"alpha": self.alpha, "guide": self.guide_var.get(), "sel": self.sel_var.get(), "strips": [s.cfg_state() for s in self.strips]})

    def quit_app(self): self.do_save(); self.root.destroy()

    def hotkey_loop(self):
        u = ctypes.windll.user32
        if (u.GetAsyncKeyState(0x78) & 0x8000) and not self._hk:
            self._hk = True
            if self.root.state() in ("withdrawn", "iconic"): self.root.deiconify()
            else: self.root.withdraw()
        elif not (u.GetAsyncKeyState(0x78) & 0x8000): self._hk = False
        self.root.after(150, self.hotkey_loop)

    def key_loop(self):
        u = ctypes.windll.user32
        def down(vk): return bool(u.GetAsyncKeyState(vk) & 0x8000)
        new = {vk for vk in (0x25, 0x26, 0x27, 0x28) if down(vk)} - self._kprev
        self._kprev = {vk for vk in (0x25, 0x26, 0x27, 0x28) if down(vk)}
        sel = self.sel_var.get()
        if sel in (0,1) and new:
            s = self.strips[sel]; step = 1 if down(0x10) else 10
            if down(0x11):
                if 0x25 in new: s.geometry(f"{max(60, s.winfo_width()-step)}x{s.winfo_height()}+{s.winfo_x()}+{s.winfo_y()}")
                if 0x27 in new: s.geometry(f"{s.winfo_width()+step}x{s.winfo_height()}+{s.winfo_x()}+{s.winfo_y()}")
            else:
                dx, dy = (0, 0)
                if 0x25 in new: dx = -step
                if 0x27 in new: dx = step
                if 0x26 in new: dy = -step
                if 0x28 in new: dy = step
                s.geometry(f"+{s.winfo_x()+dx}+{s.winfo_y()+dy}")
        self.root.after(80, self.key_loop)

    def refresh(self):
        data = load_live(self.source)
        by = defaultdict(list)
        for c in data.get("clusters", []):
            by[(c.get("symbol"), c.get("side"))].append(c)
        now = time.time()
        guide = self.guide_var.get(); sel = self.sel_var.get()

        for si, strip in enumerate(self.strips):
            w = strip.winfo_width(); h = strip.winfo_height()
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
                            g.config(fg=IDLE_FG, bg=SEL_BG if strip.idx==sel else IDLE_BG, text="\n".join(grp) if grp else str(i+1))
                            g.place(x=int(i*cw), y=0, width=int(cw), height=h)
                        else:
                            strip.guides[i].place_forget()
                        cell.config(text="", bg=TRANS)
                        continue

                    best = sorted(cands, key=lambda c: c.get("vpm", 0), reverse=True)[0]
                    is_wait = best.get("waiting_price", False)
                    sym = best.get("symbol", "")
                    if sym == "CNY000000TOD": sym = "TOD"
                    elif sym == "CNYRUB_TOM": sym = "TOM"
                    qty = int(best.get("qty", 0))
                    is_interval = (best.get("detector") == "interval")

                    if is_wait:
                        debt = best.get("debt_lots", 0)
                        cell.config(text=f"⏸{debt} {sym[:6]} {qty}", fg=YELLOW, font=FONT)
                    else:
                        last_t = best.get("last_time", now)
                        iv = best.get("interval", 1.0)
                        cd = int(round(last_t + iv - now))
                        if cd < 0: cd = 0
                        is_striking = (now - last_t) < 1.5
                        cell.config(text=f"{cd} {sym[:6]} {qty}", fg=(GREEN if side=="buy" else RED), font=FONT_ST if is_striking else FONT)

                    cell.config(bg=CELL_BG)
                    if side == "buy":
                        cell.place(x=int(i*cw), y=0, width=int(cw/2), height=h)
                        d_x = int(i*cw + cw/2 - 14)
                    else:
                        cell.place(x=int(i*cw+cw/2), y=0, width=int(cw/2), height=h)
                        d_x = int(i*cw + cw - 14)
                    if is_interval:
                        d_lbl.config(text="D")
                        d_lbl.place(x=d_x, y=0, width=14, height=14)
                    else:
                        d_lbl.place_forget()
                    strip.guides[i].place_forget()
        self.root.after(250, self.refresh)

if __name__ == "__main__":
    App()