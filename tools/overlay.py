# -*- coding: utf-8 -*-
import json, os, time, ctypes
import tkinter as tk

ROOT   = r"C:\Users\Public\MI_CODES\Qwen_coder"
DATA   = os.path.join(ROOT, "data")
LIVE   = os.path.join(DATA, "entities_live.json")
LAYOUT = os.path.join(DATA, "overlay_layout.json")

NSLOTS = 10
GREEN, RED         = "#3fb950", "#f85149"
GREEN_DIM, RED_DIM = "#1d4429", "#5a1d21"
CELL_BG  = "#10151c"
IDLE_BG  = "#0b0f14"
IDLE_FG  = "#3a4350"
SEL_BG   = "#2a3542"
TRANS    = "#010101"

FONT      = ("Consolas", 9, "bold")
FONT_ST   = ("Consolas", 9, "bold", "overstrike")
FONT_GUIDE = ("Consolas", 9, "bold")

def load_live():
    try:
        with open(LIVE, "r", encoding="utf-8") as f: return json.load(f)
    except: return {"updated_ms": 0, "clusters": []}

def parse_cell_text(raw):
    return [t.upper() for t in (raw or "").split() if t][:5]

def load_layout():
    try:
        with open(LAYOUT, "r", encoding="utf-8") as f: lay = json.load(f)
    except: lay = {}
    lay.setdefault("alpha", 0.85); lay.setdefault("guide", False); lay.setdefault("sel", 0)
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
        self.cells = []; self.guides = []
        for i in range(NSLOTS):
            buy  = tk.Label(self, font=FONT, anchor="w", bg=CELL_BG, fg=GREEN, bd=0)
            sell = tk.Label(self, font=FONT, anchor="e", bg=CELL_BG, fg=RED, bd=0)
            for lab in (buy, sell):
                lab.bind("<ButtonPress-1>", self.press)
                lab.bind("<B1-Motion>", self.drag)
                lab.bind("<Double-Button-1>", lambda e, ci=i, si=idx: self.app.open_cell_editor(si, ci))
            self.cells.append([buy, sell])
            g = tk.Label(self, font=FONT_GUIDE, anchor="center", bg=IDLE_BG, fg=IDLE_FG, bd=0)
            g.bind("<Double-Button-1>", lambda e, ci=i, si=idx: self.app.open_cell_editor(si, ci))
            self.guides.append(g)
        self.bind("<Configure>", lambda e: self.place_cells())
        self.place_cells()
        if not cfg.get("visible", True): self.withdraw()

    def press(self, e):
        self._dx, self._dy = e.x, e.y

    def place_cells(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10: return
        cw = w / NSLOTS
        for i, (buy, sell) in enumerate(self.cells):
            buy.place(x=int(i*cw), y=0, width=int(cw/2), height=h)
            sell.place(x=int(i*cw+cw/2), y=0, width=int(cw/2), height=h)

    def drag(self, e):
        self.geometry("+%d+%d" % (self.winfo_x()+e.x-self._dx, self.winfo_y()+e.y-self._dy))
        self.app.schedule_save()

    def apply_alpha(self, a):
        try:
            self.attributes("-alpha", a)
        except tk.TclError:
            pass

    def cfg_state(self):
        return {"visible": bool(self.winfo_viewable()), "x": self.winfo_x(), "y": self.winfo_y(), "w": self.winfo_width(), "h": self.winfo_height(), "tickers": self.cells_grp}

class App:
    def __init__(self):
        self.root = tk.Tk(); self.root.title("Overlay"); self.root.geometry("760x560"); self.root.attributes("-topmost", True)
        self.lay = load_layout()
        self.strips = [Strip(self, i, self.lay["strips"][i]) for i in range(2)]
        self.alpha = float(self.lay.get("alpha", 0.85))
        for s in self.strips: s.apply_alpha(self.alpha)
        self.state = {}; self._save_job = None; self._hk = False; self._kprev = set(); self._editor = None
        self.build_panel(); self.refresh(); self.hotkey_loop(); self.key_loop()
        self.root.mainloop()

    def build_panel(self):
        pad = {"padx": 8, "pady": 4}
        for i, s in enumerate(self.strips):
            v = tk.BooleanVar(value=bool(self.lay["strips"][i].get("visible", True)))
            tk.Checkbutton(self.root, text="Strip %d" % (i+1), variable=v, command=lambda i=i, v=v: self.on_vis(i, v)).grid(row=i, column=0, sticky="w", **pad)
        self.sel_var = tk.IntVar(value=int(self.lay.get("sel", 0)))
        f = tk.Frame(self.root); f.grid(row=4, column=0, sticky="w", **pad)
        for txt, val in (("Strip 1", 0), ("Strip 2", 1), ("none", -1)):
            tk.Radiobutton(f, text=txt, variable=self.sel_var, value=val, command=self.on_sel).pack(side="left", padx=6)
        self.cell_boxes = []
        for i, s in enumerate(self.strips):
            row = tk.Frame(self.root); row.grid(row=6+i, column=0, sticky="w", **pad)
            boxes = []
            for j in range(NSLOTS):
                b = tk.Text(row, width=9, height=3, font=("Consolas", 10, "bold"))
                b.insert("1.0", "\n".join(s.cells_grp[j])); b.grid(row=0, column=j)
                b.bind("<FocusOut>", lambda ev, si=i: self.on_cells(si))
                boxes.append(b)
            self.cell_boxes.append(boxes)
        self.guide_var = tk.BooleanVar(value=bool(self.lay.get("guide", False)))
        tk.Checkbutton(self.root, text="Guide mode", variable=self.guide_var, command=self.on_guide).grid(row=8, column=0, sticky="w", **pad)
        tk.Label(self.root, text="Transparency:").grid(row=9, column=0, sticky="w", **pad)
        sc = tk.Scale(self.root, from_=0.2, to=1.0, resolution=0.05, orient="horizontal", length=300, command=self.on_alpha)
        sc.set(self.alpha)
        sc.grid(row=10, column=0, sticky="we", **pad)
        tk.Label(self.root,
                 text="F9 - show/hide pulpit.\n"
                      "Active strip moves with ARROWS (10 px),\n"
                      "Shift+arrows - 1 px,\n"
                      "Ctrl+left/right - width, Ctrl+up/down - height.\n"
                      "Edit tickers: boxes here OR double-click cell on strip.\n"
                      "Settings save automatically.") \
          .grid(row=11, column=0, sticky="w", **pad)
        self.root.protocol("WM_DELETE_WINDOW", self.quit_app)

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
            if self.root.state() in ("withdrawn", "iconic"): self.root.deiconify(); self.root.lift()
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
            focus = self.root.focus_get()
            if isinstance(focus, (tk.Entry, tk.Text)):
                new = set()
        if sel in (0,1) and new:
            s = self.strips[sel]; step = 1 if down(0x10) else 10
            w, h = s.winfo_width(), s.winfo_height()
            x, y = s.winfo_x(), s.winfo_y()
            if down(0x11):
                if 0x25 in new: s.geometry(f"{max(60, w-step)}x{h}+{x}+{y}")
                if 0x27 in new: s.geometry(f"{w+step}x{h}+{x}+{y}")
                if 0x26 in new: s.geometry(f"{w}x{max(20, h-step)}+{x}+{y}")
                if 0x28 in new: s.geometry(f"{w}x{h+step}+{x}+{y}")
            else:
                dx, dy = 0, 0
                if 0x25 in new: dx = -step
                if 0x27 in new: dx = step
                if 0x26 in new: dy = -step
                if 0x28 in new: dy = step
                s.geometry(f"+{x+dx}+{y+dy}")
            self.schedule_save()
        self.root.after(80, self.key_loop)

    def refresh(self):
        data = load_live()
        by = {(c["symbol"], c["side"]): c for c in data.get("clusters", [])}
        now_ms = time.time() * 1000
        guide = self.guide_var.get(); sel = self.sel_var.get()

        for si, strip in enumerate(self.strips):
            for i in range(NSLOTS):
                for side, cell in (("buy", strip.cells[i][0]), ("sell", strip.cells[i][1])):
                    grp = strip.cells_grp[i]
                    cands = [by[(s, side)] for s in grp if (s, side) in by]

                    if not cands:
                        if guide:
                            g = strip.guides[i]
                            g.config(fg=IDLE_FG, bg=SEL_BG if strip.idx==sel else IDLE_BG, text="\n".join(grp) if grp else str(i+1))
                            g.place(x=int(i*strip.winfo_width()/NSLOTS), y=0, width=int(strip.winfo_width()/NSLOTS), height=strip.winfo_height())
                        else:
                            strip.guides[i].place_forget()
                        if cell.winfo_ismapped(): cell.place_forget()
                        continue

                    best = sorted(cands, key=lambda c: c.get("vpm", 0), reverse=True)[0]

                    t_last = best.get("t_last", 0)
                    int_s = best.get("int_s", 0)
                    if int_s <= 0.5: int_s = 1.0
                    target_time = t_last + int_s * 1000
                    cd = int(round((target_time - now_ms) / 1000.0))
                    if cd < 0: cd = 0

                    is_striking = (now_ms - t_last) < 1500

                    qty = int(best.get("lot_med", 0))
                    sym = best.get("symbol", "")
                    if sym == "CNY000000TOD": sym = "TOD"
                    elif sym == "CNYRUB_TOM": sym = "TOM"

                    cell.config(text=f"{sym[:6]} {qty} {cd}", font=FONT_ST if is_striking else FONT)
                    if not cell.winfo_ismapped():
                        if side == "buy":
                            cell.place(x=int(i*strip.winfo_width()/NSLOTS), y=0, width=int(strip.winfo_width()/NSLOTS/2), height=strip.winfo_height())
                        else:
                            cell.place(x=int(i*strip.winfo_width()/NSLOTS + strip.winfo_width()/NSLOTS/2), y=0, width=int(strip.winfo_width()/NSLOTS/2), height=strip.winfo_height())
                    strip.guides[i].place_forget()
        self.root.after(250, self.refresh)

if __name__ == "__main__":
    App()