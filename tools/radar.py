# -*- coding: utf-8 -*-
import json, os, time, argparse
import tkinter as tk
from tkinter import ttk

ROOT = r"C:\Users\Public\MI_CODES\Qwen_coder"
DATA = os.path.join(ROOT, "data")
LIVE = os.path.join(DATA, "entities_live.json")
LIVE_INT = os.path.join(DATA, "entities_live_interval.json")

BG_COLOR = "#10151c"
FG_COLOR = "#c9d1d9"
GREEN = "#3fb950"
RED = "#f85149"
YELLOW = "#ffd166"
MUTED = "#5a6572"


def load_live(source="baseline"):
    files = []
    if source == "baseline":
        files = [LIVE]
    elif source == "challenger":
        files = [LIVE_INT]
    elif source == "both":
        files = [LIVE, LIVE_INT]
    clusters = []
    for p in files:
        try:
            with open(p, "r", encoding="utf-8") as f:
                j = json.load(f)
            clusters.extend(j.get("clusters", []))
        except Exception:
            pass
    return {"clusters": clusters}


def _fmt_price(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    if v <= 0:
        return "—"
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return s if s else "0"


def _parse_ms_seconds(ms_str):
    """entities_aggregator пишет ms_str в секундах ('+0.12 -0.05 skip').
    Возвращает [(ms_int|None, is_skip)] или None, если данных нет."""
    if not ms_str:
        return None
    s = ms_str.strip()
    if s in ("", "—", "-"):
        return None
    out = []
    for part in s.split():
        if part == "skip":
            out.append((None, True))
            continue
        try:
            v = float(part.replace("+", ""))
        except ValueError:
            continue
        out.append((int(round(v * 1000.0)), False))
    return out or None


def fmt_ms(ms_str, is_wait):
    if is_wait:
        return "⏸"
    parsed = _parse_ms_seconds(ms_str)
    if parsed is None:
        return "—"
    has_skip = any(sk for _, sk in parsed)
    vals = [v for v, sk in parsed if not sk and v is not None]
    max_diff = max((abs(v) for v in vals), default=0)
    parts = []
    for v, sk in parsed:
        if sk:
            parts.append("skip")
        elif v is None:
            continue
        else:
            parts.append(f"{v:+d}" if v != 0 else "0")
    label = " ".join(parts) if parts else "—"
    if has_skip or max_diff > 300:
        return "🔴 " + label
    if max_diff > 70:
        return "🟡 " + label
    return "🟢 " + label


class RadarApp:
    def __init__(self, source="baseline"):
        self.source = source
        self.root = tk.Tk()
        self.root.title("Pribluda Radar — %s" % source)
        self.root.geometry("1180x600")
        self.root.configure(bg=BG_COLOR)
        self.root.attributes("-topmost", True)

        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Treeview",
                        background=BG_COLOR, foreground=FG_COLOR,
                        fieldbackground=BG_COLOR, rowheight=20,
                        borderwidth=0, font=("Consolas", 9))
        style.configure("Treeview.Heading",
                        background="#1c2430", foreground="#8b949e",
                        font=("Consolas", 9, "bold"))

        frame_buy = tk.Frame(self.root, bg=BG_COLOR)
        frame_buy.pack(side="left", fill="both", expand=True, padx=(5, 2), pady=5)
        tk.Label(frame_buy, text="▲ ПОКУПКИ (LONG)",
                 bg="#1c2430", fg=GREEN, font=("Consolas", 10, "bold")).pack(fill="x")

        frame_sell = tk.Frame(self.root, bg=BG_COLOR)
        frame_sell.pack(side="right", fill="both", expand=True, padx=(2, 5), pady=5)
        tk.Label(frame_sell, text="▼ ПРОДАЖИ (SHORT)",
                 bg="#1c2430", fg=RED, font=("Consolas", 10, "bold")).pack(fill="x")

        cols = ("det", "next", "sym", "qty", "iv", "len", "ms", "vpm", "pr")
        self.tree_buy = ttk.Treeview(frame_buy, columns=cols, show="headings")
        self._setup_tree(self.tree_buy, GREEN)
        self.tree_sell = ttk.Treeview(frame_sell, columns=cols, show="headings")
        self._setup_tree(self.tree_sell, RED)

        self.detail_lbl = tk.Label(self.root, text="—", bg=BG_COLOR, fg=MUTED,
                                   font=("Consolas", 9), anchor="w", justify="left")
        self.detail_lbl.pack(side="bottom", fill="x", padx=6, pady=(0, 4))
        self.tree_buy.bind("<<TreeviewSelect>>", self._on_select)
        self.tree_sell.bind("<<TreeviewSelect>>", self._on_select)

        self.cache_buy = {}
        self.cache_sell = {}
        self.by_id = {}

        self.update_data()

    def _setup_tree(self, tree, color):
        tree.heading("det", text="D")
        tree.heading("next", text="NEXT")
        tree.heading("sym", text="TICKER")
        tree.heading("qty", text="QTY")
        tree.heading("iv", text="IV")
        tree.heading("len", text="LEN")
        tree.heading("ms", text=".MS")
        tree.heading("vpm", text="VPM")
        tree.heading("pr", text="PRICE (min–max)")

        tree.column("det", width=22, anchor="center")
        tree.column("next", width=64, anchor="center")
        tree.column("sym", width=66, anchor="w")
        tree.column("qty", width=66, anchor="center")
        tree.column("iv", width=56, anchor="center")
        tree.column("len", width=36, anchor="center")
        tree.column("ms", width=130, anchor="center")
        tree.column("vpm", width=48, anchor="e")
        tree.column("pr", width=160, anchor="center")

        tree.tag_configure("base", foreground=color)
        tree.tag_configure("sleep", foreground=YELLOW)
        tree.pack(fill="both", expand=True)

    def _on_select(self, event):
        sel = event.widget.selection()
        if not sel:
            self.detail_lbl.config(text="—")
            return
        c = self.by_id.get(sel[0])
        if not c:
            self.detail_lbl.config(text="—")
            return
        sym = c.get("symbol", "")
        side = c.get("side", "?")
        qmin = int(round(c.get("min_qty", 0)))
        qmax = int(round(c.get("max_qty", 0)))
        qty = f"{qmin}" if qmin == qmax else f"{qmin}-{qmax}"
        det = c.get("detector") or "aggregator"
        iv = float(c.get("interval", 0) or 0)
        pr = self._price_str(c)
        txt = (
            f"{sym} {side.upper()} | qty={qty} | iv={iv:.2f}s | count={c.get('count', 0)} | "
            f"price={pr} | wait={bool(c.get('waiting_price', False))} "
            f"debt={int(round(c.get('debt_lots', 0)))} | ms={c.get('ms_str', '—')!r} | det={det}"
        )
        self.detail_lbl.config(text=txt)

    def _price_str(self, c):
        last_p = _fmt_price(c.get("last_price"))
        min_p = _fmt_price(c.get("min_price"))
        max_p = _fmt_price(c.get("max_price"))
        if min_p != "—" and max_p != "—" and min_p != max_p:
            return f"{last_p} ({min_p}–{max_p})"
        return last_p

    def update_data(self):
        data = load_live(self.source)
        clusters = data.get("clusters", [])
        now = time.time()

        def _vpm(c):
            try:
                q = float(c.get("qty", 0) or 0)
                iv = float(c.get("interval", 0) or 0)
                return (q * 60.0 / iv) if iv > 0 else 0.0
            except (TypeError, ValueError):
                return 0.0

        clusters = sorted(clusters, key=_vpm, reverse=True)
        active_buy, active_sell = set(), set()
        new_by_id = {}

        for idx, c in enumerate(clusters):
            bot_id = c.get("bot_id") or f"{c.get('symbol','')}_{c.get('side','')}_{idx}"
            det = c.get("detector") or "agg"
            cache_key = (det, bot_id)

            sym = c.get("symbol", "")
            side = c.get("side", "buy")
            if sym == "CNY000000TOD": sym = "TOD"
            elif sym == "CNYRUB_TOM": sym = "TOM"

            q_min = int(round(c.get("min_qty", 0)))
            q_max = int(round(c.get("max_qty", 0)))
            qty_disp = f"{q_min}" if q_min == q_max else f"{q_min}-{q_max}"

            is_wait = bool(c.get("waiting_price", False))
            debt = int(round(c.get("debt_lots", 0)))
            ms_disp = fmt_ms(c.get("ms_str", "—"), is_wait)

            iv = float(c.get("interval", 0) or 0)
            if is_wait:
                next_disp = f"⏸ {debt}л"
                tag = "sleep"
            else:
                last_t = c.get("last_time", now)
                rem = int(round(last_t + iv - now))
                if rem < 0:
                    rem = 0
                next_disp = f"{rem}s"
                tag = "base"

            is_int = (c.get("detector") == "interval")
            det_disp = "D" if is_int else ""

            vpm_val = round(float(c.get("qty", 0)) * 60.0 / iv) if iv > 0 else 0
            n = c.get("count", 0)
            pr = self._price_str(c)
            iv_disp = f"{iv:.1f}s" if iv > 0 else "—"

            val = (det_disp, next_disp, sym, qty_disp, iv_disp, n, ms_disp, vpm_val, pr)

            if side == "buy":
                active_buy.add(cache_key)
                if cache_key in self.cache_buy:
                    iid_tree = self.cache_buy[cache_key]
                    self.tree_buy.item(iid_tree, values=val, tags=(tag,))
                else:
                    iid_tree = f"{cache_key[0]}:{cache_key[1]}#b{idx}"
                    self.tree_buy.insert("", "end", iid=iid_tree, values=val, tags=(tag,))
                    self.cache_buy[cache_key] = iid_tree
                new_by_id[iid_tree] = c
            else:
                active_sell.add(cache_key)
                if cache_key in self.cache_sell:
                    iid_tree = self.cache_sell[cache_key]
                    self.tree_sell.item(iid_tree, values=val, tags=(tag,))
                else:
                    iid_tree = f"{cache_key[0]}:{cache_key[1]}#s{idx}"
                    self.tree_sell.insert("", "end", iid=iid_tree, values=val, tags=(tag,))
                    self.cache_sell[cache_key] = iid_tree
                new_by_id[iid_tree] = c

        for key in list(self.cache_buy.keys()):
            if key not in active_buy:
                self.tree_buy.delete(self.cache_buy.pop(key))
        for key in list(self.cache_sell.keys()):
            if key not in active_sell:
                self.tree_sell.delete(self.cache_sell.pop(key))

        self.by_id = new_by_id
        self.root.after(500, self.update_data)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["baseline", "challenger", "both"], default="baseline")
    args = ap.parse_args()
    app = RadarApp(source=args.source)
    app.root.mainloop()