# -*- coding: utf-8 -*-
# Онлайн-агрегатор сущностей v6: фильтры cv и int_s, reject в отдельный файл.
import json, os, time, statistics, sys

ROOT = r"C:\Users\Public\MI_CODES\Qwen_coder"
DATA = os.path.join(ROOT, "data")
MAX_GAP_S   = 180.0
PRICE_TOL   = 0.0005
TOL_GROW_MIN = 5.0
TOL_MAX_X   = 10.0
MIN_N       = 8
STARTUP_S   = 5.0
BLOCK_MULT  = 50.0
LOT_CAP     = 20000
REFRESH     = 1.0
MAX_ROWS    = 22
CV_MAX      = 0.45
INT_S_MIN   = 1.5

def now_ms(): return int(time.time() * 1000)
def today(): return time.strftime("%Y-%m-%d")

class Series:
    def __init__(self, cid, sym, side, ts, price, lot, tloc):
        self.cid = cid; self.sym = sym; self.side = side
        self.t0 = ts; self.tl = ts
        self.l0 = tloc; self.ll = tloc
        self.prices = [price]; self.lots = [lot]; self.ints = []

    def fits(self, ts, price, tloc):
        if not self.ints: return True
        if (tloc - self.ll) > MAX_GAP_S * 1000: return False
        pmin, pmax = min(self.prices), max(self.prices)
        base = max(pmax * PRICE_TOL, 1e-9)
        age_ms = tloc - self.l0
        tol = base * min(TOL_MAX_X, 1.0 + age_ms / (TOL_GROW_MIN * 60000.0))
        return (pmin - tol) <= price <= (pmax + tol)

    def add(self, ts, price, lot, tloc):
        self.ints.append(ts - self.tl)
        self.tl = ts; self.ll = tloc
        self.prices.append(price); self.lots.append(lot)

    def avg_lot(self):
        return sum(self.lots) / len(self.lots) if self.lots else 0.0

    def snapshot(self, now):
        n = len(self.lots)
        total = float(sum(self.lots))
        avg = total / n if n else 0.0
        lot_med = statistics.median(self.lots) if self.lots else 0.0
        lot_min = min(self.lots) if self.lots else 0
        lot_max = max(self.lots) if self.lots else 0
        int_ms = statistics.median(self.ints) if self.ints else 0.0
        j3 = self.ints[-3:]
        jms = sum(j3) / len(j3) if j3 else 0.0
        cv = None
        if len(self.ints) >= 4:
            m = statistics.mean(self.ints)
            if m > 0: cv = statistics.pstdev(self.ints) / m

        tags = []
        if n >= 8 and len(set(self.prices)) <= 2: tags.append("iceberg")
        if cv is not None and cv < 0.2 and n >= 5: tags.append("twap")
        if n >= 50 and total >= 1000: tags.append("big")

        next_ms = self.ll + int_ms
        span_min = max((self.tl - self.t0) / 60000.0, 1.0 / 60.0)
        return {
            "cluster_id": self.cid, "symbol": self.sym, "side": self.side,
            "n": n, "total_qty": round(total, 4), "avg_lot": round(avg, 4),
            "lot_med": round(lot_med, 2),
            "lot_min": lot_min, "lot_max": lot_max,
            "price_first": self.prices[0], "lpp": self.prices[-1],
            "t_first": self.t0, "t_last": self.tl,
            "int_s": round(int_ms / 1000.0, 2), "jms_ms": round(jms, 1),
            "cv": None if cv is None else round(cv, 3),
            "vpm": round(total / span_min, 1),
            "next_ms": next_ms,
            "cd_s": round(max(0.0, (next_ms - now) / 1000.0), 1),
            "age_s": round((now - self.ll) / 1000.0, 1),
            "active": True, "tags": tags,
        }

class Aggregator:
    def __init__(self):
        self.active = {}
        self.seq = {}
        self.lot_hist = {}
        self.t_start = now_ms()
        self.out_path = os.path.join(DATA, f"entities_{today()}.jsonl")
        self.rej_path = os.path.join(DATA, f"entities_rejected_{today()}.jsonl")

    def next_cid(self, sym, side):
        k = (sym, side)
        self.seq[k] = self.seq.get(k, 0) + 1
        return f"{sym}-{('B' if side == 'buy' else 'S' if side == 'sell' else 'X')}-{today()}-{self.seq[k]:04d}"

    def observe(self, sym, lot):
        h = self.lot_hist.setdefault(sym, [])
        if len(h) < LOT_CAP: h.append(lot)

    def ticker_med(self, sym):
        h = self.lot_hist.get(sym)
        return statistics.median(h) if h else None

    def blocked(self, s):
        med = self.ticker_med(s.sym)
        if med is None: return False
        return s.avg_lot() > BLOCK_MULT * med

    def process(self, rec):
        if now_ms() - self.t_start < STARTUP_S * 1000: return
        sym = rec.get("symbol") or ""
        side = rec.get("side") or "?"
        price = float(rec.get("price") or 0)
        lot = float(rec.get("qty") or 0)
        ts = int(rec.get("timestamp") or now_ms())
        tloc = int(rec.get("_recv_ms") or now_ms())
        if not sym or price <= 0 or lot <= 0: return

        self.observe(sym, lot)
        k = (sym, side)
        cur = self.active.get(k)
        if cur is not None and cur.fits(ts, price, tloc):
            cur.add(ts, price, lot, tloc)
        else:
            if cur is not None:
                self.finalize(cur)
            self.active[k] = Series(self.next_cid(sym, side), sym, side, ts, price, lot, tloc)

    def finalize(self, s):
        snap = s.snapshot(now_ms())
        reason = None
        if len(s.lots) < MIN_N:
            reason = f"too_few_trades ({len(s.lots)} < {MIN_N})"
        elif self.blocked(s):
            reason = "blocked_by_volume (whale)"
        else:
            cv = None
            if len(s.ints) >= 4:
                m = statistics.mean(s.ints)
                if m > 0: cv = statistics.pstdev(s.ints) / m
            if cv is not None and cv > CV_MAX:
                reason = f"too_chaotic (cv {round(cv,3)} > {CV_MAX})"
            else:
                int_s = statistics.median(s.ints) / 1000.0 if s.ints else 0
                if int_s < INT_S_MIN:
                    reason = f"too_fast (int {round(int_s,1)}s < {INT_S_MIN}s)"

        if reason:
            snap["reject_reason"] = reason
            try:
                with open(self.rej_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(snap, ensure_ascii=False) + "\n")
            except OSError: pass
            print(f"[REJECT] {snap['symbol']} {snap['side']} n={snap['n']} -> {reason}", flush=True)
            return

        print(f"[OK] {snap['symbol']} {snap['side']} n={snap['n']} vpm={snap['vpm']} cv={snap['cv']}", flush=True)
        try:
            with open(self.out_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(snap, ensure_ascii=False) + "\n")
        except OSError: pass

    def stale_cleanup(self, now):
        for k in list(self.active.keys()):
            s = self.active[k]
            if now - s.ll > MAX_GAP_S * 1000:
                self.finalize(s)
                del self.active[k]

    def _live_rows(self, now):
        keep = []
        for s in self.active.values():
            if len(s.lots) < MIN_N or self.blocked(s):
                continue
            cv = None
            if len(s.ints) >= 4:
                m = statistics.mean(s.ints)
                if m > 0: cv = statistics.pstdev(s.ints) / m
            if cv is not None and cv > CV_MAX:
                continue
            int_s = statistics.median(s.ints) / 1000.0 if s.ints else 0
            if int_s < INT_S_MIN:
                continue
            keep.append(s.snapshot(now))

        keep.sort(key=lambda r: -r["t_last"])
        return keep[:MAX_ROWS]

    def live_snapshot(self, now):
        return {"updated_ms": now, "clusters": self._live_rows(now)}

def follow(agg):
    cur = None; off = 0; f = None
    while True:
        now = now_ms()
        fname = os.path.join(DATA, f"pbsdk_trades_{today()}.jsonl")
        if cur != fname:
            if f: f.close()
            f = None; cur = fname; off = 0
        if f is None:
            try: f = open(fname, "rb")
            except OSError: pass
        if f is not None:
            f.seek(off)
            chunk = f.read()
            off = f.tell()
            if chunk:
                recv_ms = now_ms()
                for raw in chunk.split(b"\n"):
                    line = raw.decode("utf-8", "replace").strip()
                    if not line: continue
                    try:
                        rec = json.loads(line)
                        rec["_recv_ms"] = recv_ms
                        agg.process(rec)
                    except Exception: pass
        agg.stale_cleanup(now)
        snap = agg.live_snapshot(now)
        try:
            tmp = os.path.join(DATA, "entities_live.tmp")
            with open(tmp, "w", encoding="utf-8") as g:
                json.dump(snap, g, ensure_ascii=False)
            os.replace(tmp, os.path.join(DATA, "entities_live.json"))
        except OSError: pass
        time.sleep(REFRESH / 2.0)

if __name__ == "__main__":
    print(f"Entities aggregator v6: MIN_N={MIN_N}, CV_MAX={CV_MAX}, INT_S_MIN={INT_S_MIN}s")
    print(f"Rejects -> {os.path.join(DATA, f'entities_rejected_{today()}.jsonl')}")
    agg = Aggregator()
    try:
        follow(agg)
    except KeyboardInterrupt:
        for s in list(agg.active.values()):
            agg.finalize(s)
        print("Stop. Active series finalized.")