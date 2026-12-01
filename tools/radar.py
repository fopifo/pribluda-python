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

def load_live():
    try:
        with open(LIVE, "r", encoding="utf-8") as f: return json.load(f)
    except: return {"updated_ms": 0, "clusters": []}

class RadarApp:
    def __init__(self):
        self.root = tk.Tk(); self.root.title("Pribluda Radar")
        self.root.geometry("700x450"); self.root.configure(bg=BG_COLOR); self.root.attributes("-topmost", True)
        
        style = ttk.Style(self.root); style.theme_use("clam")
        style.configure("Treeview", background=BG_COLOR, foreground=FG_COLOR, fieldbackground=BG_COLOR, rowheight=18, borderwidth=0, font=("Consolas", 9))
        style.configure("Treeview.Heading", background="#1c2430", foreground="#8b949e", font=("Consolas", 9, "bold"))
        
        frame_buy = tk.Frame(self.root, bg=BG_COLOR); frame_buy.pack(side="left", fill="both", expand=True, padx=(5, 2), pady=5)
        frame_sell = tk.Frame(self.root, bg=BG_COLOR); frame_sell.pack(side="right", fill="both", expand=True, padx=(2, 5), pady=5)
        
        cols = ("sym", "qty", "len", "next", "vpm")
        
        self.tree_buy = ttk.Treeview(frame_buy, columns=cols, show="headings")
        self._setup_tree(self.tree_buy, cols, GREEN)
        
        self.tree_sell = ttk.Treeview(frame_sell, columns=cols, show="headings")
        self._setup_tree(self.tree_sell, cols, RED)
        
        self.cache_buy = {}
        self.cache_sell = {}
        self.last_seen = {}
        
        self.update_data()

    def _setup_tree(self, tree, cols, color):
        tree.heading("sym", text="TICKER"); tree.heading("qty", text="LOT")
        tree.heading("len", text="LEN"); tree.heading("next", text="NEXT"); tree.heading("vpm", text="VPM")
        tree.column("sym", width=60, anchor="w"); tree.column("qty", width=50, anchor="center")
        tree.column("len", width=45, anchor="center"); tree.column("next", width=50, anchor="center"); tree.column("vpm", width=60, anchor="e")
        tree.tag_configure("colored", foreground=color)
        tree.pack(fill="both", expand=True)

    def update_data(self):
        data = load_live()
        clusters = data.get("clusters", [])
        now_ms = time.time() * 1000
        
        active_ids = set()
        
        for c in clusters:
            cid = c["cluster_id"]
            active_ids.add(cid)
            self.last_seen[cid] = now_ms
            
            sym = c.get("symbol", "")
            if sym == "CNY000000TOD": sym = "TOD"
            elif sym == "CNYRUB_TOM": sym = "TOM"
            
            qty = int(c.get("lot_med", 0))
            
            # ПЛАВНЫЙ ТАЙМЕР
            t_last = c.get("t_last", 0)
            int_s = c.get("int_s", 0)
            if int_s <= 0.5: int_s = 1.0
            target_time = t_last + int_s * 1000
            cd = int(round((target_time - now_ms) / 1000.0))
            if cd < 0: cd = 0
            
            val = (sym, qty, c.get("n", 0), f"{cd}s", int(c.get("vpm", 0)))
            side = c.get("side", "buy")
            tree = self.tree_buy if side == "buy" else self.tree_sell
            cache = self.cache_buy if side == "buy" else self.cache_sell
            
            if cid in cache:
                tree.item(cache[cid], values=val) # Обновляем ТОЛЬКО текст, без удаления
            else:
                item_id = tree.insert("", "end", values=val, tags=("colored",))
                cache[cid] = item_id
        
        # Удаляем тех, кого нет в файле > 3 секунд
        for cid in list(self.cache_buy.keys()):
            if cid not in active_ids and now_ms - self.last_seen.get(cid, 0) > 3000:
                self.tree_buy.delete(self.cache_buy.pop(cid))
        for cid in list(self.cache_sell.keys()):
            if cid not in active_ids and now_ms - self.last_seen.get(cid, 0) > 3000:
                self.tree_sell.delete(self.cache_sell.pop(cid))

        self.root.after(250, self.update_data) # Обновляем 4 раза в секунду для плавности

if __name__ == "__main__":
    app = RadarApp(); app.root.mainloop()