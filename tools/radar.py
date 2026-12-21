# -*- coding: utf-8 -*-
import json, os, time, argparse
import tkinter as tk

ROOT = r"C:\Users\Public\MI_CODES\Qwen_coder"
DATA = os.path.join(ROOT, "data")
LIVE = os.path.join(DATA, "entities_live.json")
LIVE_INT = os.path.join(DATA, "entities_live_interval.json")

BG = "#10151c"
HDR_BG = "#1c2430"
FG = "#c9d1d9"
HDR_FG = "#8b949e"
GREEN = "#3fb950"
RED = "#f85149"
YELLOW = "#ffd166"
MUTED = "#5a6572"
FONT = ("Consolas", 9)
FONT_HDR = ("Consolas", 9, "bold")
FONT_SYM = ("Consolas", 9, "bold")

COLS = ("det", "next", "sym", "qty", "iv", "len", "ms", "vpm", "pr")
HEADERS = ("D", "NEXT", "TICKER", "QTY", "IV", "LEN", ".MS", "VPM", "PRICE (min–max)")
WIDTHS = (22, 56, 66, 56, 54, 34, 140, 52, 150)


def load_live(source="baseline"):
    if source == "baseline":
        files = [LIVE]
    elif source == "challenger":
        files = [LIVE_INT]
    elif source == "both":
        files = [LIVE, LIVE_INT]
    else:
        files = [LIVE]
    clusters = []
    for p in files:
        try:
            with open(p, "r", encoding="utf-8") as f:
                j = json.load(f)
            clusters.extend(j.get("clusters") or [])
        except (OSError, ValueError, TypeError):
            pass
    return clusters


def _fmt_price(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    if v <= 0:
        return "—"
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return s if s else "0"


def _parse_ms(ms_str):
    if not ms_str:
        return None
    s = str(ms_str).strip()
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
        out.append((int(round(v)), False))
    return out or None


def ms_display(ms_str, is_wait):
    if is_wait:
        return "⏸", YELLOW
    parsed = _parse_ms(ms_str)
    if parsed is None:
        return "—", MUTED
    has_skip = any(sk for _, sk in parsed)
    vals = [v for v, sk in parsed if not sk and v is not None]
    max_diff = max((abs(v) for v in vals), default=0)
    parts = []
    for v, sk in parsed:
        if sk:
            parts.append("skip")
        elif v is not None:
            parts.append(f"{v:+d}" if v != 0 else "0")
    label = " ".join(parts) if parts else "—"
    if has_skip or max_diff > 300:
        color = RED
    elif max_diff > 70:
        color = YELLOW
    else:
        color = GREEN
    return label, color


def _vpm(c):
    try:
        q = float(c.get("qty") or 0)
        iv = float(c.get("interval") or 0)
        return (q * 60.0 / iv) if iv > 0 else 0.0
    except (TypeError, ValueError):
        return 0.0


def _price_str(c):
    last_p = _fmt_price(c.get("last_price"))
    min_p = _fmt_price(c.get("min_price"))
    max_p = _fmt_price(c.get("max_price"))
    if min_p != "—" and max_p != "—" and min_p != max_p:
        return f"{last_p} ({min_p}–{max_p})"
    return last_p


class SideTable:
    def __init__(self, parent, on_select):
        self.on_select = on_select
        self.wrap = tk.Frame(parent, bg=BG)
        self.wrap.pack(fill="both", expand=True)
        self.grid = tk.Frame(self.wrap, bg=BG)
        self.grid.pack(fill="both", expand=True)

        for i, (h, w) in enumerate(zip(HEADERS, WIDTHS)):
            lbl = tk.Label(self.grid, text=h, bg=HDR_BG, fg=HDR_FG, font=FONT_HDR,
                           anchor="center", padx=2, pady=2)
            lbl.grid(row=0, column=i, sticky="nsew")
            self.grid.grid_columnconfigure(i, minsize=w)
        self.grid.grid_rowconfigure(0, weight=0)

        self.rows = {}     # row_id -> [labels]
        self.by_id = {}    # row_id -> cluster
        self.selected = None

    def _make_row(self, row_idx, row_id):
        labels = []
        for i in range(len(COLS)):
            lbl = tk.Label(self.grid, bg=BG, fg=FG, font=FONT,
                           anchor="center", padx=2, pady=0)
            lbl.grid(row=row_idx, column=i, sticky="nsew")
            lbl.bind("<Button-1>", lambda e, rid=row_id: self._click(rid))
            labels.append(lbl)
        self.rows[row_id] = labels
        return labels

    def _click(self, row_id):
        self.selected = row_id
        self.on_select(self.by_id.get(row_id))

    def update(self, clusters, now, side):
        # row_id: detector|bot_id|idx
        new_by_id = {}
        ordered = []
        for idx, c in enumerate(clusters):
            det = c.get("detector") or "agg"
            bot_id = c.get("bot_id") or f"{c.get('symbol','')}_{c.get('side','')}_{idx}"
            rid = f"{det}:{bot_id}#{idx}"
            new_by_id[rid] = c
            ordered.append(rid)

        # remove old
        for rid in list(self.rows.keys()):
            if rid not in new_by_id:
                for lbl in self.rows[rid]:
                    lbl.destroy()
                self.rows.pop(rid, None)

        # add/update
        for pos, rid in enumerate(ordered, start=1):
            c = new_by_id[rid]
            labels = self.rows.get(rid)
            if labels is None:
                labels = self._make_row(pos, rid)

            # values
            is_wait = bool(c.get("waiting_price", False))
            debt = int(round(c.get("debt_lots", 0) or 0))
            sym = c.get("symbol", "")
            if sym == "CNY000000TOD": sym = "TOD"
            elif sym == "CNYRUB_TOM": sym = "TOM"

            qmin = int(round(c.get("min_qty", 0) or 0))
            qmax = int(round(c.get("max_qty", 0) or 0))
            qty_disp = f"{qmin}" if qmin == qmax else f"{qmin}-{qmax}"

            iv = float(c.get("interval", 0) or 0)
            if is_wait:
                next_disp = f"⏸ {debt}л"
            else:
                last_t = float(c.get("last_time", now) or now)
                rem = int(round(last_t + iv - now))
                if rem < 0: rem = 0
                next_disp = f"{rem}s"

            ms_disp, ms_color = ms_display(c.get("ms_str", ""), is_wait)
            vpm_val = round(_vpm(c))
            n = c.get("count", 0)
            iv_disp = f"{iv:.1f}s" if iv > 0 else "—"
            pr = _price_str(c)

            is_int = (c.get("detector") == "interval")
            det_disp = "D" if is_int else ""

            vals = (det_disp, next_disp, sym, qty_disp, iv_disp, str(n), ms_disp, str(vpm_val), pr)
            colors = (MUTED if not det_disp else "#00d4ff", FG, GREEN if side == "buy" else RED,
                      FG, FG, FG, ms_color, FG, FG)

            for i, (lbl, val, col) in enumerate(zip(labels, vals, colors)):
                if lbl.cget("text") != val:
                    lbl.config(text=val)
                if lbl.cget("fg") != col:
                    lbl.config(fg=col)
                # позиция в гриде — если порядок изменился
                if int(lbl.grid_info().get("row", 0)) != pos:
                    lbl.grid_configure(row=pos)
                lbl.configure(bg=BG)

            # выделение выбранной строки
            if self.selected == rid:
                for lbl in labels:
                    lbl.configure(bg="#253041")
            else:
                for lbl in labels:
                    lbl.configure(bg=BG)

        self.by_id = new_by_id


class RadarApp:
    def __init__(self, source="baseline"):
        self.source = source
        self.root = tk.Tk()
        self.root.title("Pribluda Radar — %s" % source)
        self.root.geometry("1180x600")
        self.root.configure(bg=BG)
        self.root.attributes("-topmost", True)

        frame_buy = tk.Frame(self.root, bg=BG)
        frame_buy.pack(side="left", fill="both", expand=True, padx=(5, 2), pady=5)
        tk.Label(frame_buy, text="▲ ПОКУПКИ (LONG)",
                 bg=HDR_BG, fg=GREEN, font=("Consolas", 10, "bold")).pack(fill="x")
        self.tbl_buy = SideTable(frame_buy, self._on_select)

        frame_sell = tk.Frame(self.root, bg=BG)
        frame_sell.pack(side="right", fill="both", expand=True, padx=(2, 5), pady=5)
        tk.Label(frame_sell, text="▼ ПРОДАЖИ (SHORT)",
                 bg=HDR_BG, fg=RED, font=("Consolas", 10, "bold")).pack(fill="x")
        self.tbl_sell = SideTable(frame_sell, self._on_select)

        self.detail_lbl = tk.Label(self.root, text="—", bg=BG, fg=MUTED,
                                   font=("Consolas", 9), anchor="w", justify="left")
        self.detail_lbl.pack(side="bottom", fill="x", padx=6, pady=(0, 4))

        self.update_data()

    def _on_select(self, c):
        if not c:
            self.detail_lbl.config(text="—")
            return
        sym = c.get("symbol", "")
        side = c.get("side", "?")
        qmin = int(round(c.get("min_qty", 0) or 0))
        qmax = int(round(c.get("max_qty", 0) or 0))
        qty = f"{qmin}" if qmin == qmax else f"{qmin}-{qmax}"
        det = c.get("detector") or "aggregator"
        iv = float(c.get("interval", 0) or 0)
        txt = (
            f"{sym} {side.upper()} | qty={qty} | iv={iv:.2f}s | count={c.get('count', 0)} | "
            f"price={_price_str(c)} | wait={bool(c.get('waiting_price', False))} "
            f"debt={int(round(c.get('debt_lots', 0) or 0))} | ms={c.get('ms_str', '—')!r} | det={det}"
        )
        self.detail_lbl.config(text=txt)

    def update_data(self):
        clusters = load_live(self.source)
        now = time.time()
        clusters = sorted(clusters, key=_vpm, reverse=True)
        buy = [c for c in clusters if (c.get("side") or "buy") == "buy"]
        sell = [c for c in clusters if (c.get("side") or "buy") != "buy"]
        self.tbl_buy.update(buy, now, "buy")
        self.tbl_sell.update(sell, now, "sell")
        self.root.after(500, self.update_data)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["baseline", "challenger", "both"], default="baseline")
    args = ap.parse_args()
    app = RadarApp(source=args.source)
    app.root.mainloop()