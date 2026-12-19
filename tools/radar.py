# -*- coding: utf-8 -*-
import json, os, time
import tkinter as tk
from tkinter import ttk

ROOT = r"C:\Users\Public\MI_CODES\Qwen_coder"
LIVE = os.path.join(ROOT, "data", "entities_live.json")

BG_COLOR = "#10151c"
FG_COLOR = "#c9d1d9"
GREEN = "#3fb950"
RED = "#f85149"
YELLOW = "#ffd166"

def load_live():
    try:
        with open(LIVE, "r", encoding="utf-8") as f: return json.load(f)
    except: return {"updated_ms": 0, "clusters": []}

class RadarApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Pribluda Radar")
        self.root.geometry("800x500")
        self.root.configure(bg=BG_COLOR)
        self.root.attributes("-topmost", True)
        
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Treeview", background=BG_COLOR, foreground=FG_COLOR, fieldbackground=BG_COLOR, rowheight=20, borderwidth=0, font=("Consolas", 9))
        style.configure("Treeview.Heading", background="#1c2430", foreground="#8b949e", font=("Consolas", 9, "bold"))
        
        frame_buy = tk.Frame(self.root, bg=BG_COLOR)
        frame_buy.pack(side="left", fill="both", expand=True, padx=(5, 2), pady=5)
        tk.Label(frame_buy, text="▲ ПОКУПКИ (LONG)", bg="#1c2430", fg=GREEN, font=("Consolas", 10, "bold")).pack(fill="x")
        
        frame_sell = tk.Frame(self.root, bg=BG_COLOR)
        frame_sell.pack(side="right", fill="both", expand=True, padx=(2, 5), pady=5)
        tk.Label(frame_sell, text="▼ ПРОДАЖИ (SHORT)", bg="#1c2430", fg=RED, font=("Consolas", 10, "bold")).pack(fill="x")
        
        cols = ("next", "sym", "qty", "len", "ms", "vpm")
        
        self.tree_buy = ttk.Treeview(frame_buy, columns=cols, show="headings")
        self._setup_tree(self.tree_buy, GREEN)
        
        self.tree_sell = ttk.Treeview(frame_sell, columns=cols, show="headings")
        self._setup_tree(self.tree_sell, RED)
        
        self.cache_buy = {}
        self.cache_sell = {}
        
        self.update_data()

    def _setup_tree(self, tree, color):
        tree.heading("next", text="NEXT")
        tree.heading("sym", text="TICKER")
        tree.heading("qty", text="QTY")
        tree.heading("len", text="LEN")
        tree.heading("ms", text=".MS")
        tree.heading("vpm", text="VPM")
        
        tree.column("next", width=70, anchor="center")
        tree.column("sym", width=60, anchor="w")
        tree.column("qty", width=70, anchor="center")
        tree.column("len", width=40, anchor="center")
        tree.column("ms", width=80, anchor="center")
        tree.column("vpm", width=55, anchor="e")
        
        tree.tag_configure("base", foreground=color)
        tree.tag_configure("sleep", foreground=YELLOW)
        tree.pack(fill="both", expand=True)

    def get_ms_display(self, ms_str, is_wait):
        if is_wait: return "⏸"
        if ms_str == "—" or not ms_str: return "🟢 —"
            
        max_diff = 0
        is_skip = "skip" in ms_str
        
        for part in ms_str.split():
            if part == "skip": continue
            try:
                val = abs(int(float(part.replace("+", ""))))
                if val > max_diff: max_diff = val
            except: pass
            
        if is_skip or max_diff > 300: return f"🔴 {ms_str}"
        elif max_diff > 70: return f"🟡 {ms_str}"
        else: return f"🟢 {ms_str}"

    def update_data(self):
        data = load_live()
        clusters = data.get("clusters", [])
        now = time.time()
        
        active_buy = set()
        active_sell = set()
        
        for c in clusters:
            bot_id = c.get("bot_id", c.get("symbol") + c.get("side"))
            sym = c.get("symbol", "")
            side = c.get("side", "buy")
            
            if sym == "CNY000000TOD": sym = "TOD"
            elif sym == "CNYRUB_TOM": sym = "TOM"
            
            # ПРИНУДИТЕЛЬНОЕ ОКРУГЛЕНИЕ ЛОТОВ ДО ЦЕЛЫХ
            q_min = int(round(c.get("min_qty", 0)))
            q_max = int(round(c.get("max_qty", 0)))
            qty_disp = f"{q_min}" if q_min == q_max else f"{q_min}-{q_max}"
            
            is_wait = c.get("waiting_price", False)
            debt = int(round(c.get("debt_lots", 0)))
            ms_str = c.get("ms_str", "—")
            
            ms_disp = self.get_ms_display(ms_str, is_wait)
            
            if is_wait:
                next_disp = f"⏸ {debt}л"
                tag = "sleep"
            else:
                last_t = c.get("last_time", now)
                iv = c.get("interval", 1.0)
                rem = int(round(last_t + iv - now))
                if rem < 0: rem = 0
                next_disp = f"{rem}s"
                tag = "base"
            
            vpm = int(c.get("vpm", 0))
            n = c.get("count", 0)
            
            val = (next_disp, sym, qty_disp, n, ms_disp, vpm)
            
            if side == "buy":
                active_buy.add(bot_id)
                if bot_id in self.cache_buy:
                    self.tree_buy.item(self.cache_buy[bot_id], values=val, tags=(tag,))
                else:
                    self.cache_buy[bot_id] = self.tree_buy.insert("", "end", values=val, tags=(tag,))
            else:
                active_sell.add(bot_id)
                if bot_id in self.cache_sell:
                    self.tree_sell.item(self.cache_sell[bot_id], values=val, tags=(tag,))
                else:
                    self.cache_sell[bot_id] = self.tree_sell.insert("", "end", values=val, tags=(tag,))
        
        for bid in list(self.cache_buy.keys()):
            if bid not in active_buy:
                self.tree_buy.delete(self.cache_buy.pop(bid))
        for sid in list(self.cache_sell.keys()):
            if sid not in active_sell:
                self.tree_sell.delete(self.cache_sell.pop(sid))

        self.root.after(500, self.update_data)

if __name__ == "__main__":
    app = RadarApp()
    app.root.mainloop()