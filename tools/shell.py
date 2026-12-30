# -*- coding: utf-8 -*-
"""
tools/shell.py — оболочка «Приблуда — панель управления».
Оптимизировано: один psutil-скан за тик, SSL без проверки для ISS, Мечел раз в 30с.
"""
import json
import os
import sys
import ssl
import time
import threading
import ctypes
import subprocess
import socket
import urllib.request
import tkinter as tk
from tkinter import ttk, scrolledtext
from pathlib import Path
from datetime import datetime

try:
    import psutil
except ImportError:
    psutil = None

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))
from tools.overlay_panel import OverlayPanel
DATA = BASE / "data"
OUTPUT = BASE / "output"

def _downloads_dir():
    """Папка «Загрузки» пользователя (winreg → fallback ~\\Downloads)."""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders")
        val, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
        winreg.CloseKey(key)
        return Path(os.path.expandvars(val))
    except Exception:
        return Path.home() / "Downloads"
INSTRUCTION = BASE / "ИНСТРУКЦИЯ.md"

if sys.stdout is None or sys.stderr is None:
    try:
        OUTPUT.mkdir(exist_ok=True)
        _f = open(OUTPUT / "shell.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = _f
        if sys.stderr is None:
            sys.stderr = _f
    except Exception:
        pass

BG = "#10151c"
BG2 = "#161b22"
BG3 = "#1c2430"
FG = "#c9d1d9"
MUTED = "#8b949e"
ACCENT = "#58a6ff"
GREEN = "#3fb950"
RED = "#f85149"
YELLOW = "#ffd166"

WARN_BG = "#3a2e10"
CRIT_BG = "#4a1a1a"

FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")
FONT_MONO = ("Consolas", 10)

PYTHONW = Path(sys.executable).with_name("pythonw.exe")
if not PYTHONW.exists():
    PYTHONW = Path(sys.executable)

SPREAD_THRESHOLD = 3.0
MECHEL_POLL_SEC = 30

# Radar constants
RADAR_LIVE = DATA / "entities_live.json"
RADAR_LIVE_INT = DATA / "entities_live_interval.json"
RADAR_FONT_HDR = ("Consolas", 9, "bold")
RADAR_COLS = ("det", "next", "sym", "qty", "iv", "len", "ms", "vpm", "pr")
RADAR_HEADERS = ("D", "NEXT", "TICKER", "QTY", "IV", "LEN", ".MS", "VPM", "PRICE (min-max)")
RADAR_WIDTHS = (22, 56, 66, 56, 54, 34, 140, 52, 150)



def load_env():
    p = BASE / ".env"
    if not p.exists():
        return
    raw = None
    for enc in ("utf-8-sig", "cp1251"):
        try:
            raw = p.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    if raw is None:
        return
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        os.environ[k.strip()] = v.strip().strip('"').strip("'")


def _make_icon_image():
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (64, 64), BG)
    d = ImageDraw.Draw(img)
    d.ellipse((6, 6, 58, 58), fill=BG3, outline=ACCENT, width=3)
    d.text((22, 20), "П", fill=GREEN)
    return img


def _today():
    return datetime.now().strftime("%Y-%m-%d")


def _get_challenger_enabled():
    p = BASE / "detector_settings.json"
    if not p.exists():
        return False
    try:
        return bool(json.loads(p.read_text(encoding="utf-8")).get("challenger_enabled", False))
    except Exception:
        return False


def _set_challenger_enabled(val):
    p = BASE / "detector_settings.json"
    try:
        j = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        j["challenger_enabled"] = bool(val)
        p.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print("detector_settings write error:", e)


_SSL_CTX = ssl._create_unverified_context()


def _fetch_moex_last(ticker):
    url = ("https://iss.moex.com/iss/engines/stock/markets/shares/boards/TQBR/"
           f"securities/{ticker}.json?iss.only=marketdata")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5, context=_SSL_CTX) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        md = (data or {}).get("marketdata") or {}
        cols = md.get("columns") or []
        rows = md.get("data") or []
        idx = {c: i for i, c in enumerate(cols)}
        for col in ("LAST", "PREVPRICE"):
            if col in idx:
                for r in rows:
                    v = r[idx[col]]
                    if v is not None:
                        try:
                            fv = float(v)
                            if fv > 0:
                                return fv
                        except (TypeError, ValueError):
                            continue
    except Exception as e:
        print(f"MOEX ISS {ticker}: {e}")
    return None


def _info_bridge():
    tr = DATA / f"pbsdk_trades_{_today()}.jsonl"
    ob = DATA / f"orderbook_{_today()}.jsonl"
    def _kb(p):
        try:
            return round(p.stat().st_size / 1024, 1)
        except OSError:
            return 0
    return f"Trades: {_kb(tr)} KB | Book: {_kb(ob)} KB"


def _info_stream():
    tr = DATA / f"tbank_trades_{_today()}.jsonl"
    try:
        size_kb = round(tr.stat().st_size / 1024, 1)
        age_s = int(time.time() - tr.stat().st_mtime)
        if age_s < 60:
            age_str = f"{age_s}с"
        elif age_s < 3600:
            age_str = f"{age_s // 60}м"
        else:
            age_str = f"{age_s // 3600}ч"
        return f"Trades: {size_kb} KB | обновлено: {age_str}"
    except OSError:
        return "нет данных за сегодня"


def _info_snapshot():
    n = len(list(DATA.glob(f"positions_{_today()}_*.json")))
    return f"снимков сегодня: {n}"


def _info_aggregator():
    try:
        pth = DATA / "entities_live.json"
        j = json.loads(pth.read_text(encoding="utf-8"))
        c = len(j.get("clusters") or [])
        upd = j.get("updated_ms") or 0
        age = int((time.time() * 1000 - upd) / 1000) if upd else -1
        sz = round(pth.stat().st_size / 1024, 1)
        return f"кластеров: {c} | {sz} KB | обновлено: {age}с"
    except Exception:
        return "нет данных (файл битый/отсутствует)"


def _info_overlay():
    return "полоски поверх графика"


def _info_maxbot():
    p = DATA / f"funding_{_today()}.json"
    if p.exists():
        return f"фандинг: есть ({p.stat().st_size} Б)"
    return "фандинг: нет файла"


def _info_challenger():
    en = _get_challenger_enabled()
    try:
        j = json.loads((DATA / "entities_live_interval.json").read_text(encoding="utf-8"))
        c = len(j.get("clusters") or [])
        upd = j.get("updated_ms") or 0
        age = int((time.time() * 1000 - upd) / 1000) if upd else -1
        return f"{'вкл' if en else 'выкл'} | кластеров: {c} | обновлено: {age}с"
    except Exception:
        return f"{'вкл' if en else 'выкл'} | нет данных"



def _radar_fmt_price(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    if v <= 0:
        return "—"
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return s if s else "0"

def _radar_parse_ms(ms_str):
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

def _radar_ms_display(ms_str, is_wait):
    if is_wait:
        return "⏸", YELLOW
    parsed = _radar_parse_ms(ms_str)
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

def _radar_vpm(c):
    try:
        q = float(c.get("qty") or 0)
        iv = float(c.get("interval") or 0)
        return (q * 60.0 / iv) if iv > 0 else 0.0
    except (TypeError, ValueError):
        return 0.0

def _radar_price_str(c):
    last_p = _radar_fmt_price(c.get("last_price"))
    min_p = _radar_fmt_price(c.get("min_price"))
    max_p = _radar_fmt_price(c.get("max_price"))
    if min_p != "—" and max_p != "—" and min_p != max_p:
        return f"{last_p} ({min_p}–{max_p})"
    return last_p

def _radar_load_live(source="baseline"):
    if source == "baseline":
        files = [RADAR_LIVE]
    elif source == "challenger":
        files = [RADAR_LIVE_INT]
    elif source == "both":
        files = [RADAR_LIVE, RADAR_LIVE_INT]
    else:
        files = [RADAR_LIVE]
    clusters = []
    for p in files:
        try:
            with open(p, "r", encoding="utf-8") as f:
                j = json.load(f)
            clusters.extend(j.get("clusters") or [])
        except (OSError, ValueError, TypeError):
            pass
    return clusters

def _info_web():
    try:
        import socket as _sock
    except Exception:
        return "socket недоступен"
    ip = "127.0.0.1"
    try:
        _s = _sock.socket(_sock.AF_INET, _sock.SOCK_DGRAM)
        try:
            _s.connect(("8.8.8.8", 80)); ip = _s.getsockname()[0]
        finally:
            _s.close()
    except Exception:
        pass
    ok = False
    try:
        _s = _sock.socket(); _s.settimeout(0.3)
        try:
            _s.connect(("127.0.0.1", 8788)); ok = True
        finally:
            _s.close()
    except Exception:
        ok = False
    if ok:
        return "http://127.0.0.1:8788 | LAN: http://%s:8788" % ip
    return "порт 8788 не слушает"


class Service:
    def __init__(self, name, kind, rel_path, args=None, info_fn=None, no_autostart=False):
        self.name = name
        self.kind = kind
        self.path = (BASE / rel_path) if not Path(rel_path).is_absolute() else Path(rel_path)
        self.args = args or []
        self.info_fn = info_fn or (lambda: "")
        self.no_autostart = no_autostart

    def pid_in(self, exes, py):
        key = self.path.name.lower()
        if self.name == "Overlay":
            # Overlay встроен в shell — возвращаем PID shell'а
            shell_name = Path(__file__).resolve().name.lower()
            return py.get(shell_name)
        return exes.get(key) if self.kind == 'exe' else py.get(key)

    def start(self):
        try:
            if self.kind == 'exe':
                cmd = [str(self.path)]
            else:
                cmd = [str(PYTHONW), str(self.path)] + list(self.args)
            p = subprocess.Popen(cmd, cwd=str(BASE), env=os.environ.copy(),
                                 creationflags=0x00000008)
            return p.pid
        except Exception as e:
            print(f"[services] start {self.name} error: {e}")
            return None

    def stop(self, exes, py):
        pid = self.pid_in(exes, py)
        if not pid:
            return False
        try:
            if pid in (os.getpid(), os.getppid()):
                print(f"[services] skip stop {self.name}: pid {pid} is shell")
                return False
        except Exception:
            pass
        try:
            psutil.Process(pid).terminate()
            return True
        except Exception as e:
            print(f"[services] stop {self.name} error: {e}")
            return False


class _RadarCanvasTable:
    ROW_H = 18
    HDR_H = 20

    def __init__(self, parent, on_select):
        self.on_select = on_select
        self.wrap = tk.Frame(parent, bg=BG)
        self.wrap.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(self.wrap, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._on_click)
        self.selected = None
        self.by_id = {}
        self.hits = []
        self._clusters = []
        self._side = "buy"
        self._cd_items = []
        self.col_x = [0]
        for w in RADAR_WIDTHS:
            self.col_x.append(self.col_x[-1] + w)
        self.total_w = self.col_x[-1]
        self._draw_header()

    def _draw_header(self):
        c = self.canvas
        c.delete("hdr")
        c.create_rectangle(0, 0, self.total_w, self.HDR_H, fill=BG3, outline="", tags="hdr")
        for i, h in enumerate(RADAR_HEADERS):
            x = (self.col_x[i] + self.col_x[i+1]) // 2
            c.create_text(x, self.HDR_H // 2, text=h, fill=MUTED,
                          font=RADAR_FONT_HDR, tags="hdr")

    def _on_click(self, e):
        for x0, y0, x1, y1, rid in self.hits:
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                self.selected = rid
                self._redraw(time.time())
                self.on_select(self.by_id.get(rid))
                return

    def update(self, clusters, now, side):
        self._clusters = clusters
        self._side = side
        self._redraw(now)

    def _redraw(self, now):
        c = self.canvas
        c.delete("row")
        self.hits = []
        self.by_id = {}
        self._cd_items = []
        y = self.HDR_H
        for idx, cl in enumerate(self._clusters):
            det = cl.get("detector") or "agg"
            bot_id = cl.get("bot_id") or "%s_%s_%d" % (cl.get("symbol", ""), cl.get("side", ""), idx)
            rid = "%s:%s#%d" % (det, bot_id, idx)
            self.by_id[rid] = cl
            is_wait = bool(cl.get("waiting_price", False))
            debt = int(round(cl.get("debt_lots", 0) or 0))
            sym = cl.get("symbol", "")
            if sym == "CNY000000TOD": sym = "TOD"
            elif sym == "CNYRUB_TOM": sym = "TOM"
            qmin = int(round(cl.get("min_qty", 0) or 0))
            qmax = int(round(cl.get("max_qty", 0) or 0))
            qty_disp = "%d" % qmin if qmin == qmax else "%d-%d" % (qmin, qmax)
            iv = float(cl.get("interval", 0) or 0)
            next_ts = None
            if is_wait:
                next_disp = "⏸ %dл" % debt
            else:
                last_t = float(cl.get("last_time", now) or now)
                next_ts = last_t + iv
                rem = int(round(next_ts - now))
                if rem < 0: rem = 0
                next_disp = "%ds" % rem
            ms_disp, ms_color = _radar_ms_display(cl.get("ms_str", ""), is_wait)
            vpm_val = round(_radar_vpm(cl))
            n = cl.get("count", 0)
            iv_disp = "%.1fs" % iv if iv > 0 else "—"
            pr = _radar_price_str(cl)
            is_int = (cl.get("detector") == "interval")
            det_disp = "D" if is_int else ""
            vals = (det_disp, next_disp, sym, qty_disp, iv_disp, str(n), ms_disp, str(vpm_val), pr)
            colors = (MUTED if not det_disp else "#00d4ff", FG,
                      GREEN if self._side == "buy" else RED,
                      FG, FG, FG, ms_color, FG, FG)
            bg = "#253041" if self.selected == rid else BG
            c.create_rectangle(0, y, self.total_w, y + self.ROW_H, fill=bg, outline="", tags=("row", rid))
            for i, (val, col) in enumerate(zip(vals, colors)):
                x = (self.col_x[i] + self.col_x[i+1]) // 2
                item = c.create_text(x, y + self.ROW_H // 2, text=val, fill=col,
                                     font=FONT, tags=("row", rid))
                if i == 1 and next_ts is not None:
                    self._cd_items.append((item, next_ts))
            self.hits.append((0, y, self.total_w, y + self.ROW_H, rid))
            y += self.ROW_H

    def update_countdowns(self, now):
        for item_id, next_ts in self._cd_items:
            rem = int(round(next_ts - now))
            if rem < 0: rem = 0
            self.canvas.itemconfigure(item_id, text="%ds" % rem)


class App:
    def __init__(self):

        lock_path = DATA / "shell.lock"
        if lock_path.exists():
            try:
                pid = int(lock_path.read_text().strip())
                os.kill(pid, 0)
                print("[shell] уже запущено (PID " + str(pid) + "), выход")
                import sys; sys.exit(0)
            except Exception:
                pass
        lock_path.write_text(str(os.getpid()))
        import atexit
        atexit.register(lambda p=lock_path: p.unlink(missing_ok=True))
        load_env()
        self.root = tk.Tk()
        self.root.title("Приблуда — панель управления")
        self.root.geometry("1180x660")
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._f9_prev = False
        self._tray = None
        self._mechel_last = None

        self.services = [
            Service("PbSdk Bridge", "exe",
                    "bridge_src/bin/Release/net7.0-windows/win-x64/PbSdkConsole.exe",
                    info_fn=_info_bridge),
            Service("T-Bank Stream", "py", "connectors/tbank/stream_client.py",
                    info_fn=_info_stream),
            Service("Snapshot Positions", "py", "tools/snapshot_positions.py",
                    args=["--loop"], info_fn=_info_snapshot),
            Service("Entities Aggregator", "py", "tools/entities_aggregator.py",
                    info_fn=_info_aggregator),
            Service("Overlay", "py", "tools/overlay.py",
                    info_fn=lambda: "встроен в вкладку Оверлей", no_autostart=True),
            Service("MAX Bot", "py", "bot.py",
                    info_fn=_info_maxbot),
            Service("Challenger", "py", "tools/detector_interval.py",
                    info_fn=_info_challenger),
            Service("Web Server", "py", "tools/web_panel.py",
                    info_fn=_info_web),
        ]

        self._style()
        self._build()
        try:
            self.root.update_idletasks()
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            w = min(1240, max(980, sw - 40))
            h = min(700, max(580, sh - 85))
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h - 40) // 2)
            self.root.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            pass

        self._start_tray()
        threading.Thread(target=self._mechel_loop, daemon=True).start()
        self.root.after(80, self._hotkey_tick)
        self.root.after(1500, self._radar_countdown_tick)
        self.root.after(2000, self._tick_status)
        self.root.after(3000, self._tick_services)
        self.root.after(5000, self._tick_infobar)

    # ---------- один скан процессов ----------
    def _scan_processes(self):
        exes, py = {}, {}
        if psutil is None:
            return exes, py
        py_pids = []
        for p in psutil.process_iter(['name']):
            try:
                name = (p.info.get('name') or '').lower()
                if not name:
                    continue
                if name in ('python.exe', 'pythonw.exe'):
                    py_pids.append(p.pid)
                else:
                    exes.setdefault(name, p.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        for pid in py_pids:
            try:
                cmd = psutil.Process(pid).cmdline()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            for arg in cmd:
                al = arg.replace("\\", "/").lower()
                if al.endswith('.py'):
                    py[Path(al).name] = pid
                    break
        return exes, py

    # ---------- фоновый Мечел ----------
    def _mechel_loop(self):
        while True:
            try:
                p1 = _fetch_moex_last("MTLR")
                p2 = _fetch_moex_last("MTLRP")
                if p1 and p2:
                    self._mechel_last = (p1, p2, time.time())
            except Exception as e:
                print("mechel loop error:", e)
            time.sleep(MECHEL_POLL_SEC)

    # ---------- инфополоса ----------
    def _tick_infobar(self):
        try:
            events = []
            # Активный источник
            try:
                import sys as _sys
                _base = Path(__file__).resolve().parent.parent
                if str(_base) not in _sys.path:
                    _sys.path.insert(0, str(_base))
                from connectors.tbank.bridge_controller import get_active_source
                src_val = get_active_source()
            except Exception:
                src_val = "bridge"

            # мост проверяем только если он активен
            if src_val != "tbank":
                st_path = DATA / "bridge_state.json"
                if not st_path.exists():
                    events.append((1, "мост: нет bridge_state.json", YELLOW))
                else:
                    try:
                        j = json.loads(st_path.read_text(encoding="utf-8"))
                        upd = j.get("updated_ms") or 0
                        age = int((time.time() * 1000 - upd) / 1000)
                        if age > 300:
                            events.append((3, f"мост: не отвечает {age}с", RED))
                        elif age > 60:
                            events.append((2, f"мост: не отвечает {age}с", YELLOW))
                        else:
                            events.append((0, f"мост: ок ({age}с)", FG))
                    except Exception:
                        events.append((1, "мост: bridge_state.json битый", YELLOW))

            if src_val == "tbank":
                events.append((0, "источник: Т-Банк", GREEN))
                # проверка свежести ленты источника
                try:
                    now_ts = time.time()
                    c_ts, c_open, c_ok = getattr(self, "_moex_live_cache", (0, True, True))
                    if now_ts - c_ts > 60:
                        import urllib.request, json as _j
                        h = "iss." + "moex.com"
                        urls = [
                            f"https://{h}/iss/engines/stock/markets/shares/boards/tqbr/securities/sber.json?iss.meta=off&iss.only=marketdata&marketdata.columns=tradingstatus",
                            f"https://{h}/iss/engines/futures/markets/forts/boards/rfud/securities/cnyrubf.json?iss.meta=off&iss.only=marketdata&marketdata.columns=tradingstatus",
                        ]
                        st = []
                        for u in urls:
                            try:
                                with urllib.request.urlopen(u, timeout=3) as r:
                                    d = _j.loads(r.read().decode("utf-8", "ignore"))
                                    rows = d.get("marketdata", {}).get("data") or []
                                    if rows and rows[0]:
                                        st.append(str(rows[0][0]).upper())
                            except Exception:
                                pass
                        if st:
                            c_open, c_ok = ("N" in st), True
                        else:
                            c_ok = False
                        self._moex_live_cache = (now_ts, c_open, c_ok)
                    if c_ok and not c_open:
                        events.append((0, "торги закрыты (Мосбиржа)", MUTED))
                    else:
                        tf = DATA / ("tbank_trades_%s.jsonl" % datetime.now().strftime("%Y-%m-%d"))
                        if not tf.exists():
                            events.append((2, "источник: нет данных за сегодня (стрим молчит?)", YELLOW))
                        else:
                            age = int(time.time() - tf.stat().st_mtime)
                            if age > 300:
                                events.append((3, f"источник: нет данных {age}с (проверь сеть/VPN)", RED))
                            elif age > 60:
                                events.append((2, f"источник: нет данных {age}с (проверь сеть/VPN)", YELLOW))
                except Exception:
                    pass
            else:
                events.append((0, "источник: Мост", FG))

            # агрегатор — виден в инфобаре
            try:
                _al = DATA / "entities_live.json"
                if _al.exists():
                    _age = int(time.time() - _al.stat().st_mtime)
                    if _age > 600:
                        events.append((2, f"агрегатор: не обновляется {_age//60}м (остановлен?)", YELLOW))
                    elif _age > 120:
                        events.append((2, f"агрегатор: {_age}с", YELLOW))
                    else:
                        events.append((0, f"агрегатор: {_age}с", FG))
                else:
                    events.append((2, "агрегатор: нет файла", YELLOW))
            except Exception:
                pass

            # веб-сервер (порт 8788)
            try:
                _s = socket.socket(); _s.settimeout(0.3)
                try:
                    _s.connect(("127.0.0.1", 8788)); _web_ok = True
                finally:
                    _s.close()
            except Exception:
                _web_ok = False
            if not _web_ok:
                events.append((1, "веб-сервер: не запущен", YELLOW))

            # Мечел теперь в spread_chart_ui.py

            try:
                from tools import paper_ui as _pui
                _pui.infobar_dd_events(events)
            except Exception:
                pass

            if not events:
                self.infobar_lbl.config(text="—", fg=MUTED, bg=BG2)
                self.infobar.config(bg=BG2)
            else:
                events.sort(key=lambda x: -x[0])
                top_prio = events[0][0]
                text = "  |  ".join(e[1] for e in events)
                if top_prio >= 3:
                    self.infobar_lbl.config(text=text, fg=RED, bg=CRIT_BG)
                    self.infobar.config(bg=CRIT_BG)
                elif top_prio >= 1:
                    self.infobar_lbl.config(text=text, fg=YELLOW, bg=WARN_BG)
                    self.infobar.config(bg=WARN_BG)
                else:
                    self.infobar_lbl.config(text=text, fg=FG, bg=BG2)
                    self.infobar.config(bg=BG2)
        except Exception as e:
            print("[shell] infobar error:", e)
        self.root.after(5000, self._tick_infobar)

    def _style(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", background=BG3, foreground=MUTED,
                     padding=(10, 5), font=FONT_B)
        st.map("TNotebook.Tab", background=[("selected", BG2)],
               foreground=[("selected", ACCENT)])
        st.configure("TFrame", background=BG)
        st.configure("TLabel", background=BG, foreground=FG, font=FONT)
        st.configure("TButton", background=BG3, foreground=FG, font=FONT,
                     borderwidth=0, padding=5)
        st.configure("Treeview", background=BG2, foreground=FG,
                     fieldbackground=BG2, borderwidth=0, font=FONT_MONO)
        st.configure("Treeview.Heading", background=BG3, foreground=MUTED,
                     font=FONT_B)
        st.map("Treeview", background=[("selected", "#253041")])

    def _build(self):
        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

        self.infobar = tk.Frame(self.root, bg=BG2, height=30)
        self.infobar.grid(row=0, column=0, sticky="ew", padx=6, pady=(6, 0))
        self.infobar.pack_propagate(False)
        self.infobar_lbl = tk.Label(self.infobar, text="—", bg=BG2, fg=FG,
                                    font=FONT_MONO, anchor="w")
        self.infobar_lbl.pack(fill="x", padx=8, pady=4)

        self.nb = ttk.Notebook(self.root)
        self.nb.grid(row=1, column=0, sticky="nsew", padx=6, pady=(4, 4))

        self.tab_pult = self._tab_pult()
        self.tab_funding = self._tab_funding()
        self.tab_cleanup = self._tab_cleanup()
        self.tab_stats = self._tab_stats()
        self.tab_arbitrage = self._tab_arbitrage()
        self.tab_radar = self._tab_radar()
        self.tab_overlay = self._tab_overlay()
        self.tab_web = self._tab_web()
        self.tab_instr = self._tab_instruction()

        self.tab_robots = self._tab_robots()
        self.nb.add(self.tab_pult, text="Пульт")
        self.nb.add(self.tab_robots, text="Роботы")
        from tools import paper_ui as _pui
        self.tab_trade = _pui.build_trade_tab(self)
        self.nb.add(self.tab_trade, text="Торговля")
        self.nb.add(self.tab_funding, text="Фандинг")
        self.nb.add(self.tab_cleanup, text="Очистка")
        self.nb.add(self.tab_stats, text="Статистика")
        self.nb.add(self.tab_arbitrage, text="Арбитраж")
        self.nb.add(self.tab_radar, text="Радар")
        self.nb.add(self.tab_overlay, text="Оверлей")
        self.nb.add(self.tab_web, text="Веб")
        self.nb.add(self.tab_instr, text="Инструкция")
        self.nb.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        self.status = tk.Label(self.root, text="Готово", bg=BG2, fg=MUTED,
                               font=("Consolas", 9), anchor="w", padx=6)
        self.status.grid(row=2, column=0, sticky="ew")

    def _tab_pult(self):
        f = ttk.Frame(self.nb)
        bar = tk.Frame(f, bg=BG)
        bar.pack(fill="x", padx=6, pady=(6, 2))
        tk.Button(bar, text="▶ Запустить всё", command=self._btn_start_all,
                  bg="#254e2b", fg="white", relief="flat", font=FONT_B,
                  padx=10, pady=5).pack(side="left", padx=2)
        tk.Button(bar, text="⏹ Остановить скрипты", command=self._btn_stop_scripts,
                  bg="#5a2a2a", fg="white", relief="flat", font=FONT_B,
                  padx=10, pady=5).pack(side="left", padx=2)
        self.btn_source = tk.Button(bar, text="Источник: Мост",
                  command=self._btn_source_toggle,
                  bg="#2b4a2d", fg="white", relief="flat", font=FONT,
                  padx=8, pady=5)
        self.btn_source.pack(side="left", padx=2)
        tk.Button(bar, text="QR", command=self._show_qr,
                  bg=BG3, fg=FG, relief="flat", font=FONT,
                  padx=8, pady=5).pack(side="left", padx=2)
        self.btn_active = tk.Button(bar, text="Старт/Стоп активного",
                  command=self._btn_active_toggle,
                  bg="#2b4a2d", fg="white", relief="flat", font=FONT,
                  padx=8, pady=5)
        self.btn_active.pack(side="left", padx=2)
        tk.Button(bar, text="▶ Выбранный", command=self._btn_start_selected,
                  bg="#254e2b", fg="white", relief="flat", font=FONT,
                  padx=8, pady=5).pack(side="left", padx=2)
        tk.Button(bar, text="⏹ Выбранный", command=self._btn_stop_selected,
                  bg="#5a2a2a", fg="white", relief="flat", font=FONT,
                  padx=8, pady=5).pack(side="left", padx=2)

        self.svc_tv = ttk.Treeview(f, columns=("name", "status", "pid", "info"),
                                   show="headings", height=8)
        self.svc_tv.heading("name", text="Служба")
        self.svc_tv.heading("status", text="Статус")
        self.svc_tv.heading("pid", text="PID")
        self.svc_tv.heading("info", text="Информация")
        self.svc_tv.column("name", width=200, anchor="w")
        self.svc_tv.column("status", width=90, anchor="center")
        self.svc_tv.column("pid", width=70, anchor="center")
        self.svc_tv.column("info", width=700, anchor="w")
        self.svc_tv.pack(fill="both", expand=True, padx=6, pady=4)
        self.svc_tv.bind("<Button-3>", self._svc_menu)
        self.svc_tv.bind("<Double-1>", self._svc_dblclick)
        from tools import paper_ui as _pui
        _pui.build_pult_robots(self, f)

        self.pult_msg = tk.Label(f, text="", bg=BG, fg=MUTED,
                                 font=("Consolas", 9), anchor="w")
        self.pult_msg.pack(fill="x", padx=6, pady=(0, 4))
        if psutil is None:
            self.pult_msg.config(text="⚠ psutil не установлен — список процессов недоступен.")
        return f

    def _pult_log(self, msg):
        try:
            self.pult_msg.config(text=f"{datetime.now().strftime('%H:%M:%S')} {msg}")
        except Exception:
            pass

    def _refresh_svc_table(self, exes, py):
        try:
            items = list(self.svc_tv.get_children())
            if len(items) != len(self.services):
                for iid in items:
                    self.svc_tv.delete(iid)
                for svc in self.services:
                    self.svc_tv.insert("", "end", iid=svc.name,
                                       values=(svc.name, "--", "", ""))
            for svc in self.services:
                pid = svc.pid_in(exes, py)
                running = pid is not None
                status = "работает" if running else "остановлен"
                if svc.name == "Challenger" and not _get_challenger_enabled() and not running:
                    status = "выключен"
                try:
                    info = svc.info_fn()
                except Exception as e:
                    info = f"ошибка: {e}"
                self.svc_tv.item(svc.name,
                                 values=(svc.name, status, str(pid or ""), info))
            from tools import paper_ui as _pui
            _pui.refresh_pult_robots(self)
        except Exception as e:
            print("[shell] refresh_svc_table error:", e)

    def _tick_services(self):
        threading.Thread(target=self._scan_worker, daemon=True).start()
        self.root.after(3000, self._tick_services)

    def _scan_worker(self):
        exes, py = self._scan_processes()
        self.root.after(0, lambda e=exes, p=py: self._refresh_svc_table(e, p))
        self.root.after(0, self._update_source_btn)


    def _update_source_btn(self):
        try:
            from connectors.tbank.bridge_controller import get_active_source
            src_val = get_active_source()
            if src_val == "tbank":
                self.btn_source.config(text="Источник: T-Банк", bg="#1f4e78")
            else:
                self.btn_source.config(text="Источник: Мост", bg="#2b4a2d")
        except Exception:
            pass

    def _btn_start_all(self):
        self._pult_log("запускаю все службы...")
        threading.Thread(target=self._do_start_all, daemon=True).start()

    def _do_start_all(self):
        exes, py = self._scan_processes()
        try:
            from connectors.tbank.bridge_controller import get_active_source
            active = get_active_source()
        except Exception:
            active = "bridge"
        for svc in self.services:
            if svc.no_autostart:
                continue
            if svc.name == "Challenger" and not _get_challenger_enabled():
                continue
            if svc.name == "PbSdk Bridge" and active == "tbank":
                continue
            if svc.name == "T-Bank Stream" and active == "bridge":
                continue
            if svc.pid_in(exes, py) is None:
                pid = svc.start()
                if pid:
                    self.root.after(0, lambda s=svc.name, p=pid:
                                    self._pult_log("запущено: " + s + " (pid " + str(p) + ")"))
                time.sleep(0.35)
        self.root.after(3000, self._tick_services)
    def _btn_stop_scripts(self):
        self._pult_log("останавливаю скрипты (мост и встроенный оверлей не трогаю)...")
        exes, py = self._scan_processes()
        for svc in self.services:
            if svc.name in ("PbSdk Bridge", "Overlay"):
                continue
            if svc.pid_in(exes, py) is not None:
                svc.stop(exes, py)
        self.root.after(1000, self._tick_services)



    def _btn_source_toggle(self):
        try:
            import sys as _sys
            from pathlib import Path as _Path
            _base = _Path(__file__).resolve().parent.parent
            if str(_base) not in _sys.path:
                _sys.path.insert(0, str(_base))
            from connectors.tbank.bridge_controller import get_active_source, set_active_source, start_tbank, stop_tbank
            current = get_active_source()
            new_source = "tbank" if current == "bridge" else "bridge"
            # остановить старый
            if current == "tbank":
                stop_tbank()
                self._pult_log("T-Bank Stream: остановлен")
            else:
                exes, py = self._scan_processes()
                bridge = self.services[0]
                bridge.stop(exes, py)
                self._pult_log("Мост: остановлен")
            # переключить
            set_active_source(new_source)
            self._pult_log(f"Источник: {current} -> {new_source}")
            # запустить новый
            if new_source == "tbank":
                start_tbank()
                self._pult_log("T-Bank Stream: запущен")
            else:
                exes, py = self._scan_processes()
                bridge = self.services[0]
                if bridge.pid_in(exes, py) is None:
                    bridge.start()
                self._pult_log("Мост: запущен")
        except Exception as e:
            self._pult_log(f"Ошибка переключения: {e}")
        self.root.after(500, self._tick_services)

    def _tab_funding(self):
        f = ttk.Frame(self.nb)
        top = tk.Frame(f, bg=BG)
        top.pack(fill="x", padx=6, pady=(6, 2))
        self.fund_info = tk.Label(top, text="—", bg=BG, fg=MUTED, font=FONT, anchor="w")
        self.fund_info.pack(side="left", fill="x", expand=True)
        tk.Button(top, text="⟳ Обновить", command=self._btn_funding_update,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="right")

        tk.Label(f, text="МОИ ПОЗИЦИИ (раздельно РЕАЛ и БУМАГА)", bg=BG, fg=YELLOW, font=FONT_B, anchor="w").pack(fill="x", padx=6, pady=(4, 0))
        pos_cols = ("src", "sym", "pos", "lot", "settled", "fpc", "total")
        self.fund_pos_tv = ttk.Treeview(f, columns=pos_cols, show="headings", height=5)
        self.fund_pos_tv.tag_configure("real", foreground="#4ade80")
        self.fund_pos_tv.tag_configure("paper", foreground="#38bdf8")
        for c, t, w in [("src", "Контур", 150), ("sym", "Тикер", 85), ("pos", "Позиция", 75), ("lot", "Лот", 55),
                        ("settled", "Ставка ₽/ед", 95), ("fpc", "За контракт ₽", 105),
                        ("total", "Итого ₽", 105)]:
            self.fund_pos_tv.heading(c, text=t)
            self.fund_pos_tv.column(c, width=w, anchor="center")
        self.fund_pos_tv.pack(fill="x", padx=6, pady=(0, 4))
        self.fund_pos_tv.bind("<<TreeviewSelect>>", lambda e: self._on_fund_select(self.fund_pos_tv, 1))

        tk.Label(f, text="ВСЕ ФАНДИНГИ (вечные фьючерсы)", bg=BG, fg=ACCENT, font=FONT_B, anchor="w").pack(fill="x", padx=6, pady=(4, 0))
        sr = tk.Frame(f, bg=BG); sr.pack(fill="x", padx=6, pady=(2, 2))
        tk.Label(sr, text="Фильтр по тикеру:", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        self.fund_filter = tk.Entry(sr, width=15, bg=BG3, fg=FG, insertbackground=FG, relief="flat")
        self.fund_filter.pack(side="left", padx=(4, 0))
        self.fund_filter.bind("<KeyRelease>", lambda e: self._fill_funding_all())

        all_cols = ("sym", "lot", "s_indic", "settled", "fpc")
        self.fund_all_tv = ttk.Treeview(f, columns=all_cols, show="headings")
        for c, t, w in [("sym", "Тикер", 80), ("lot", "Лот", 60), ("s_indic", "Индикатив", 110),
                        ("settled", "Итог за клиринг ₽", 140), ("fpc", "За контракт ₽", 130)]:
            self.fund_all_tv.heading(c, text=t)
            self.fund_all_tv.column(c, width=w, anchor="center")
        hframe = tk.Frame(f, bg=BG)
        hframe.pack(side="bottom", fill="x", padx=6, pady=(4, 4))
        hh = tk.Frame(hframe, bg=BG); hh.pack(fill="x")
        self.fund_hist_lbl = tk.Label(hh, text="ФАНДИНГ ПО ДНЯМ (+ / \u2212) — нажмите тикер в таблице для просмотра истории", bg=BG, fg=ACCENT, font=FONT_B, anchor="w")
        self.fund_hist_lbl.pack(side="left")
        tk.Button(hh, text="Сброс выбора", command=self._reset_fund_sel, bg=BG3, fg=FG, relief="flat", font=("Consolas", 8)).pack(side="right")
        self.fund_cv = tk.Canvas(hframe, width=600, height=130, bg=BG2, highlightthickness=0)
        self.fund_cv.pack(fill="x", pady=(2, 0))
        self.fund_all_tv.pack(fill="both", expand=True, padx=6, pady=(0, 4))
        self.fund_all_tv.bind("<<TreeviewSelect>>", lambda e: self._on_fund_select(self.fund_all_tv, 0))
        self._fund_sel_sym = None

        self._fund_funding = {}
        self._fund_mypos = {}
        self._fund_last_date = datetime.now().strftime("%Y-%m-%d")
        self._reload_funding()
        return f

    def _find_funding_file(self):
        p = DATA / f"funding_{datetime.now().strftime('%Y-%m-%d')}.json"
        if p.exists():
            return p
        cands = sorted(DATA.glob("funding_*.json"), key=lambda x: x.name)
        return cands[-1] if cands else None

    def _reload_funding(self):
        try:
            p = self._find_funding_file()
            if p is None:
                self.fund_info.config(text="нет файла funding_*.json — нажми ⟳ Обновить")
                self.fund_pos_tv.delete(*self.fund_pos_tv.get_children())
                self.fund_all_tv.delete(*self.fund_all_tv.get_children())
                self._fund_funding = {}; self._fund_mypos = {}
                try:
                    self._fund_draw_hist()
                except Exception:
                    pass
                return
            j = json.loads(p.read_text(encoding="utf-8"))
            self._fund_funding = j.get("funding") or {}
            rows_pos = []
            st = DATA / "bridge_state.json"
            if st.exists():
                try:
                    bj = json.loads(st.read_text(encoding="utf-8"))
                    for s, info in (bj.get("symbols") or {}).items():
                        p_val = info.get("position") or 0
                        if p_val and s in self._fund_funding:
                            rows_pos.append(("real", "[РЕАЛ]", s, float(p_val)))
                except Exception:
                    pass
            ts_file = DATA / "trading_settings.json"
            if ts_file.exists():
                try:
                    tj = json.loads(ts_file.read_text(encoding="utf-8"))
                    for r in (tj.get("robots") or []):
                        rp = r.get("position")
                        cfg = r.get("config") or r.get("params") or {}
                        sym = (r.get("symbol") or cfg.get("symbol") or "").strip().upper()
                        if not sym:
                            for w in str(r.get("name", "")).upper().split():
                                if w in self._fund_funding or (w.endswith("F") and len(w) >= 5):
                                    sym = w; break
                        if isinstance(rp, dict) and rp.get("qty") and (sym in self._fund_funding or (sym.endswith("F") and len(sym) >= 5)):
                            q = float(rp["qty"]) * (-1 if str(rp.get("side", "")).lower() == "sell" else 1)
                            rows_pos.append(("paper", f"[БУМАГА] {r.get('name', 'Робот')}", sym, q))
                    for a in (tj.get("accounts") or []):
                        for sym, info in (a.get("positions") or {}).items():
                            s_up = sym.strip().upper()
                            q = float(info.get("qty", 0)) if isinstance(info, dict) else float(info or 0)
                            if q and (s_up in self._fund_funding or (s_up.endswith("F") and len(s_up) >= 5)):
                                rows_pos.append(("paper", f"[БУМАГА] {a.get('name', 'Счёт')}", s_up, q))
                except Exception:
                    pass
            self._fund_mypos = {s: q for _, _, s, q in rows_pos}
            self.fund_pos_tv.delete(*self.fund_pos_tv.get_children())
            real_sum = 0.0; paper_sum = 0.0
            for tag, label, t, pos in rows_pos:
                v = self._fund_funding.get(t) or {}
                lot = v.get("lot") or 0
                s = v.get("settled_rub") if v.get("settled_rub") is not None else v.get("funding_per_unit")
                fpc = v.get("funding_per_contract") if v.get("funding_per_contract") is not None else (s * lot if (s is not None and lot) else None)
                money = (-pos * fpc) if fpc is not None else None
                if money is not None:
                    if tag == "real": real_sum += money
                    else: paper_sum += money
                self.fund_pos_tv.insert("", "end", tags=(tag,), values=(
                    label, t, f"{pos:+g}", f"{lot:g}" if lot else "—",
                    f"{s:+.4f}" if s is not None else "—",
                    f"{fpc:+.2f}" if fpc is not None else "—",
                    f"{money:+.2f}" if money is not None else "—",
                ))
            date_str = p.stem.replace("funding_", "")
            self.fund_info.config(text=f"Дата: {date_str} | Позиций: {len(rows_pos)} | Реал: {real_sum:+.2f} ₽ | Бумага: {paper_sum:+.2f} ₽")
            self._fill_funding_all()
            current_day = datetime.now().strftime("%Y-%m-%d")
            if current_day != self._fund_last_date:
                self._flush_funding_daily()
                self._fund_last_date = current_day
            self._fund_draw_hist()
        except Exception as e:
            self.fund_info.config(text=f"ошибка: {e}")

    def _on_fund_select(self, tv, sym_idx):
        sel = tv.selection()
        if not sel: return
        vals = tv.item(sel[0], "values")
        if vals and len(vals) > sym_idx:
            self._fund_sel_sym = str(vals[sym_idx])
            self._fund_draw_hist()

    def _reset_fund_sel(self):
        self._fund_sel_sym = None
        self._fund_draw_hist()

    def _fill_funding_all(self):
        tv = self.fund_all_tv
        tv.delete(*tv.get_children())
        flt = (self.fund_filter.get() or "").strip().upper()
        hot = {"CNYRUBF", "USDRUBF", "EURRUBF", "IMOEXF", "GLDRUBF", "SBERF", "GAZPF"}
        rows = []
        for t, v in (self._fund_funding or {}).items():
            if flt and flt not in t.upper(): continue
            lot = v.get("lot") or 0
            s = v.get("settled_rub") if v.get("settled_rub") is not None else v.get("funding_per_unit")
            indic = v.get("settled")
            fpc = v.get("funding_per_contract") if v.get("funding_per_contract") is not None else (s * lot if (s is not None and lot) else None)
            has_val = bool((fpc and abs(float(fpc)) > 0) or (s and abs(float(s)) > 0))
            rows.append((0 if has_val else (1 if t in hot else 2), -(abs(float(fpc or 0))), t, lot, indic, s, fpc))
        rows.sort()
        for _, _, t, lot, indic, s, fpc in rows:
            tv.insert("", "end", values=(
                t, f"{lot:g}" if lot else "—", f"{indic}" if indic is not None else "—",
                f"{s:+.4f}" if s is not None else "—", f"{fpc:+.2f}" if fpc is not None else "—",
            ))

    def _fund_draw_hist(self):
        cv = getattr(self, "fund_cv", None)
        if cv is None: return
        cv.delete("all")
        sel = getattr(self, "_fund_sel_sym", None) or ("CNYRUBF" if "CNYRUBF" in self._fund_mypos else None)
        if getattr(self, "fund_hist_lbl", None):
            title = f"ФАНДИНГ ПО ДНЯМ: {sel} (₽ за 1 контракт, + / −)" if sel else "ФАНДИНГ ПО ДНЯМ: ВСЕ ИНСТРУМЕНТЫ (+ / −)"
            self.fund_hist_lbl.config(text=title)
        days = []
        for fp in sorted(DATA.glob("funding_*.json"))[-14:]:
            try:
                d = fp.stem.replace("funding_", "")
                fnd = json.loads(fp.read_text(encoding="utf-8")).get("funding") or {}
                pos = 0.0; neg = 0.0
                for t, v in fnd.items():
                    if sel and t != sel: continue
                    val = v.get("funding_per_contract")
                    if val is None and v.get("settled_rub") is not None:
                        val = float(v["settled_rub"]) * float(v.get("lot") or 1)
                    if val is None: continue
                    val = float(val)
                    if val > 0: pos += val
                    elif val < 0: neg += val
                days.append((d, pos, neg))
            except Exception:
                continue
        if not days:
            cv.create_text(20, 60, text="нет данных по фандингу", fill=MUTED, font=("Consolas", 9), anchor="w")
            return
        cw = max(560, cv.winfo_width() or 640)
        x0, y0, w, h = 75, 22, cw - 95, 76
        mid = y0 + h // 2
        mx = max([abs(x[1]) for x in days] + [abs(x[2]) for x in days] + [0.1])
        cv.create_line(x0, mid, x0 + w, mid, fill="#64748b", width=1)
        cv.create_text(x0 - 6, mid, text="0.00", anchor="e", fill=MUTED, font=("Consolas", 8))
        cv.create_text(x0 - 6, y0, text=f"+{mx:.2f} ₽", anchor="e", fill=GREEN, font=("Consolas", 7))
        cv.create_text(x0 - 6, y0 + h, text=f"-{mx:.2f} ₽", anchor="e", fill=RED, font=("Consolas", 7))
        bw = max(18, min(68, w / max(1, len(days)) - 8))
        for i, (d, pos, neg) in enumerate(days):
            cx = x0 + i * (bw + 8) + bw // 2
            if pos > 0:
                bh = max(3, int((h // 2 - 4) * pos / mx))
                cv.create_rectangle(cx - bw // 2, mid - bh, cx + bw // 2, mid, fill=GREEN, outline="")
            if neg < 0:
                bh = max(3, int((h // 2 - 4) * abs(neg) / mx))
                cv.create_rectangle(cx - bw // 2, mid, cx + bw // 2, mid + bh, fill=RED, outline="")
            cv.create_text(cx, mid + h // 2 + 12, text=d[5:], fill=MUTED, font=("Consolas", 8))
            net = pos + neg
            if abs(net) > 0:
                cv.create_text(cx, (mid - h // 2 - 9) if net > 0 else (mid + h // 2 + 23), text=f"{net:+.2f}", fill=GREEN if net > 0 else RED, font=("Consolas", 7))


    def _flush_funding_daily(self):
        if not self._fund_funding: return
        try:
            ts = datetime.now().astimezone().isoformat(timespec="seconds")
            with open(DATA / "funding_history.jsonl", "a", encoding="utf-8") as fh:
                for sym in self._fund_funding:
                    v = self._fund_funding.get(sym) or {}
                    lot = v.get("lot") or 0
                    s = v.get("settled_rub")
                    if s is None: s = v.get("funding_per_unit")
                    fpc = v.get("funding_per_contract")
                    if fpc is None and s is not None and lot: fpc = s * lot
                    pos = self._fund_mypos.get(sym, 0)
                    total = (-pos * lot * s) if (s is not None and lot and pos) else None
                    rec = {
                        "timestamp": ts,
                        "period": "day",
                        "symbol": sym,
                        "settled": s,
                        "fpc": fpc,
                        "position": pos,
                        "total": total
                    }
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception as e:
            print(f"[funding_history] error: {e}")

    def _btn_funding_update(self):
        self.fund_info.config(text="Запускаю funding_scraper.py ...")
        threading.Thread(target=self._run_funding_scraper, daemon=True).start()

    def _run_funding_scraper(self):
        try:
            script = BASE / "tools" / "funding_scraper.py"
            p = subprocess.run([sys.executable, str(script)], cwd=str(BASE),
                               env=os.environ.copy(), capture_output=True, text=True,
                               timeout=600, creationflags=0x08000000)
            ok = (p.returncode == 0)
            tail = (p.stderr or "").strip()[-200:] if not ok else ""
            msg = "Готово. Обновил." if ok else f"Ошибка: {tail}"
        except Exception as e:
            msg = f"Ошибка запуска: {e}"
        self.root.after(0, lambda m=msg: self.fund_info.config(text=m))
        self.root.after(0, self._reload_funding)

    def _tab_arbitrage(self):
        f = ttk.Frame(self.nb)
        top = tk.Frame(f, bg=BG)
        top.pack(fill="x", padx=6, pady=(6, 2))
        self.arb_info = tk.Label(top, text="\u2014", bg=BG, fg=MUTED, font=FONT, anchor="w")
        self.arb_info.pack(side="left", fill="x", expand=True)
        tk.Button(top, text="💾 Скачать", command=self._arb_download_csv,
                  bg="#254e2b", fg="white", relief="flat", font=FONT).pack(side="right", padx=4)
        tk.Button(top, text="⟳ Обновить", command=self._btn_arb_update,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="right")
        self._auto_arb = tk.BooleanVar(value=False)
        tk.Checkbutton(top, text="\u0410\u0432\u0442\u043e 5\u0441", variable=self._auto_arb, bg=BG, fg=FG,
                       selectcolor=BG3, font=FONT, command=self._arb_auto_tick).pack(side="right", padx=6)

        cols = ("pair", "a", "b", "pa", "pb", "spread", "ema", "dev", "sig", "max_sp", "min_sp", "exits", "last_exit")
        self.arb_tv = ttk.Treeview(f, columns=cols, show="headings")
        self.arb_tv.tag_configure("sig", background=CRIT_BG, foreground=RED)
        for c, t, w in [("pair","Связка",120),("a","Нога A",70),
                        ("b","Нога B",70),("pa","Цена A",90),
                        ("pb","Цена B",90),("spread","Спред",120),
                        ("ema","Средняя",100),("dev","Откл.",100),("sig","Сигнал",90),
                        ("max_sp","Макс.спред",100),("min_sp","Мин.спред",100),
                        ("exits","Выходов",70),("last_exit","Посл.выход",90)]:
            self.arb_tv.heading(c, text=t)
            self.arb_tv.column(c, width=w, anchor="center")
        self.arb_tv.pack(fill="both", expand=True, padx=6, pady=(4, 6))

        self._arb_pairs = {}
        self._arb_trackers = {}
        self._arb_daily_stats = {}
        self._arb_last_date = datetime.now().strftime("%Y-%m-%d")
        self._arb_5min_stats = {}
        self._arb_last_5min = datetime.now().strftime("%Y-%m-%d_%H_%M")
        self._load_arb_pairs()
        self._refresh_arb_table()
        return f

    def _load_arb_pairs(self):
        try:
            self._arb_pairs = json.loads((BASE / "arb_pairs.json").read_text(encoding="utf-8"))
        except Exception as e:
            self._arb_pairs = {}
            self.arb_info.config(text=f"\u043d\u0435\u0442 arb_pairs.json: {e}")

    def _arb_last_price(self, symbol):
        boards = [("stock","shares","TQBR"),("stock","shares","TQOD"),("stock","shares","TQNL"),
                  ("futures","forts","RFUD"),("currency","forex","CETS")]
        for engine, market, board in boards:
            url = ("https://iss.moex.com/iss/engines/" + engine + "/markets/" + market +
                   "/boards/" + board + "/securities/" + symbol + ".json?iss.only=marketdata")
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=6, context=_SSL_CTX) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                md = (data or {}).get("marketdata") or {}
                cols = md.get("columns") or []
                rows = md.get("data") or []
                idx = {c: i for i, c in enumerate(cols)}
                for col in ("LAST", "PREVPRICE"):
                    if col in idx:
                        for r in rows:
                            v = r[idx[col]]
                            if v is not None:
                                try:
                                    fv = float(v)
                                    if fv > 0:
                                        return fv
                                except (TypeError, ValueError):
                                    continue
            except Exception:
                continue
        return None

    def _refresh_arb_table(self):
        try:
            from modules.arbitrage.live_spread import PairTracker
        except Exception:
            try:
                import sys as _s
                if str(BASE) not in _s.path:
                    _s.path.insert(0, str(BASE))
                from modules.arbitrage.live_spread import PairTracker
            except Exception as e:
                self.arb_info.config(text=f"\u043d\u0435\u0442 \u043c\u043e\u0434\u0443\u043b\u044f live_spread: {e}")
                return
        self.arb_tv.delete(*self.arb_tv.get_children())
        if not self._arb_pairs:
            self.arb_info.config(text="\u043d\u0435\u0442 \u043f\u0430\u0440 \u0432 arb_pairs.json")
            return
        now = time.time()
        now_dt = datetime.now()
        current_5min = now_dt.strftime("%Y-%m-%d_%H_") + f"{(now_dt.minute // 5) * 5:02d}"
        if current_5min != self._arb_last_5min:
            self._flush_arb_5min()
            self._arb_5min_stats = {}
            self._arb_last_5min = current_5min
        n_sig = 0
        for name, cfg in self._arb_pairs.items():
            sa = cfg.get("symbol_a"); sb = cfg.get("symbol_b")
            mode = cfg.get("mode", "absolute_rub")
            thr = float(cfg.get("threshold", 0) or 0)
            hl = float(cfg.get("half_life_sec", 600) or 600)
            pa = self._arb_last_price(sa) if sa else None
            pb = self._arb_last_price(sb) if sb else None
            if pa is None or pb is None:
                self.arb_tv.insert("", "end", values=(name, sa or "-", sb or "-",
                    f"{pa:.4f}" if pa else "\u2014", f"{pb:.4f}" if pb else "\u2014",
                    "\u2014", "\u2014", "\u2014", "\u043d\u0435\u0442 \u0434\u0430\u043d\u043d\u044b\u0445"))
                continue
            if mode == "ratio_pct":
                spread = (pa / pb - 1.0) * 100.0 if pb else None
                unit = "%"
            else:
                spread = pa - pb
                unit = "\u20bd"
            if spread is None:
                continue
            tr = self._arb_trackers.get(name)
            if tr is None:
                tr = PairTracker(half_life_sec=hl)
                self._arb_trackers[name] = tr
            tr.update(spread, now)
            dev = tr.deviation()
            
            # Daily stats reset
            today = datetime.now().strftime("%Y-%m-%d")
            if today != self._arb_last_date:
                self._arb_daily_stats = {}
                self._arb_last_date = today
            
            stats = self._arb_daily_stats.setdefault(name, {
                "max_spread": -float("inf"), "min_spread": float("inf"),
                "exits": 0, "last_exit_time": "—"
            })
            if spread is not None:
                stats["max_spread"] = max(stats["max_spread"], spread)
                stats["min_spread"] = min(stats["min_spread"], spread)
                stats["last_spread"] = spread
                stats["last_unit"] = unit
                hs = self._arb_5min_stats.setdefault(name, {
                    "min": float("inf"), "max": -float("inf"),
                    "sum": 0.0, "count": 0, "signals": 0, "unit": unit
                })
                hs["min"] = min(hs["min"], spread)
                hs["max"] = max(hs["max"], spread)
                hs["sum"] += spread
                hs["count"] += 1
            
            sig = ""
            tags = ()
            if thr and dev is not None and abs(dev) >= thr:
                sig = "▲ СИГНАЛ" if dev > 0 else "▼ СИГНАЛ"
                tags = ("sig",)
                n_sig += 1
                stats["exits"] += 1
                stats["last_exit_time"] = datetime.now().strftime("%H:%M:%S")
                if name in self._arb_5min_stats:
                    self._arb_5min_stats[name]["signals"] += 1
            
            max_sp_str = f"{stats['max_spread']:+.4f}{unit}" if stats["max_spread"] != -float("inf") else "—"
            min_sp_str = f"{stats['min_spread']:+.4f}{unit}" if stats["min_spread"] != float("inf") else "—"
            exits_str = str(stats["exits"])
            last_exit_str = stats["last_exit_time"]
            self.arb_tv.insert("", "end", tags=tags, values=(
                name, sa, sb,
                f"{pa:.4f}", f"{pb:.4f}",
                f"{spread:+.4f}{unit}",
                f"{tr.ema:.4f}{unit}" if tr.ema is not None else "—",
                f"{dev:+.4f}{unit}" if dev is not None else "—",
                sig, max_sp_str, min_sp_str, exits_str, last_exit_str
            ))
        self.arb_info.config(text=f"\u043f\u0430\u0440: {len(self._arb_pairs)} | \u0441\u0438\u0433\u043d\u0430\u043b\u043e\u0432: {n_sig} | {datetime.now().strftime('%H:%M:%S')}")


    def _flush_arb_5min(self):
        if not self._arb_5min_stats: return
        try:
            ts = datetime.now().astimezone().isoformat(timespec="seconds")
            with open(DATA / "arb_history.jsonl", "a", encoding="utf-8") as fh:
                for name, hs in self._arb_hourly_stats.items():
                    rec = {
                        "timestamp": ts,
                        "period": "5min",
                        "pair": name,
                        "min_spread": hs["min"] if hs["min"] != float("inf") else None,
                        "max_spread": hs["max"] if hs["max"] != -float("inf") else None,
                        "avg_spread": hs["sum"] / hs["count"] if hs["count"] else None,
                        "signals": hs["signals"],
                        "unit": hs.get("unit", "rub")
                    }
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception as e:
            print(f"[arb_history] error: {e}")

    def _btn_arb_update(self):
        self.arb_info.config(text="\u0437\u0430\u043f\u0440\u043e\u0441 ISS...")
        threading.Thread(target=self._refresh_arb_table, daemon=True).start()

    def _arb_auto_tick(self):
        if self._auto_arb.get():
            threading.Thread(target=self._refresh_arb_table, daemon=True).start()
            self.root.after(5000, self._arb_auto_tick)


    def _arb_download_csv(self):
        import csv
        if not self._arb_pairs:
            self.arb_info.config(text="нет пар для сохранения"); return
        name = "stats_arb_%s.csv" % datetime.now().strftime("%Y-%m-%d_%H%M")
        out = _downloads_dir() / name
        try:
            with open(out, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(["pair", "symbol_a", "symbol_b", "mode", "threshold", 
                            "price_a", "price_b", "spread", "ema", "dev", 
                            "max_spread_today", "min_spread_today", "exits_today", "last_exit_time", "signal"])
                for name, cfg in self._arb_pairs.items():
                    stats = self._arb_daily_stats.get(name, {})
                    tr = self._arb_trackers.get(name)
                    ema = f"{tr.ema:.4f}" if tr and tr.ema is not None else ""
                    dev = f"{tr.deviation():.4f}" if tr and tr.deviation() is not None else ""
                    thr = float(cfg.get("threshold", 0) or 0)
                    is_sig = "▲ СИГНАЛ" if stats.get('exits', 0) > 0 and tr and tr.deviation() is not None and abs(tr.deviation()) >= thr else ""
                    w.writerow([
                        name, cfg.get("symbol_a", ""), cfg.get("symbol_b", ""),
                        cfg.get("mode", ""), thr,
                        "", "", "", ema, dev,
                        f"{stats.get('max_spread', ''):.4f}" if isinstance(stats.get('max_spread'), (int, float)) and stats.get('max_spread') != -float("inf") else "",
                        f"{stats.get('min_spread', ''):.4f}" if isinstance(stats.get('min_spread'), (int, float)) and stats.get('min_spread') != float("inf") else "",
                        stats.get('exits', 0), stats.get('last_exit_time', '—'), is_sig
                    ])
            self.arb_info.config(text=f"сохранено: {name}")
        except Exception as e:
            self.arb_info.config(text=f"ошибка сохранения: {e}")

    def _on_tab_changed(self, ev=None):
        try:
            if hasattr(self, "tab_radar") and self.nb.index("current") == self.nb.index(self.tab_radar):
                self._radar_refresh()
        except Exception:
            pass
        try:
            sel = self.nb.select()
            if sel == str(self.tab_funding):
                self._reload_funding()
            elif sel == str(self.tab_arbitrage):
                self._btn_arb_update()
            elif sel == str(self.tab_radar):
                self._radar_refresh()
            elif sel == str(self.tab_overlay):
                if hasattr(self, 'overlay_panel'):
                    self.overlay_panel.start()
        except Exception:
            pass

    def _tab_radar(self):
        f = ttk.Frame(self.nb)
        
        # Source selector — сверху, как в Вебе
        self.radar_source = tk.StringVar(value="baseline")
        src_frame = tk.Frame(f, bg=BG)
        src_frame.pack(fill="x", padx=6, pady=(6, 2))
        tk.Label(src_frame, text="Источник:", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        for val, txt in [("baseline", "Эталон"), ("challenger", "Кандидат"), ("both", "Оба")]:
            tk.Radiobutton(src_frame, text=txt, variable=self.radar_source, value=val,
                          bg=BG, fg=FG, selectcolor=BG3, font=FONT,
                          command=self._radar_refresh).pack(side="left", padx=4)
        # справа в той же строке — кнопки браузеров
        tk.Button(src_frame, text="Яндекс", command=lambda: self._radar_open_browser("yandex"),
                  bg=BG3, fg=FG, relief="flat", font=FONT, padx=8, pady=3).pack(side="right", padx=2)
        tk.Button(src_frame, text="Edge", command=lambda: self._radar_open_browser("edge"),
                  bg=BG3, fg=FG, relief="flat", font=FONT, padx=8, pady=3).pack(side="right", padx=2)
        tk.Button(src_frame, text="Chrome", command=lambda: self._radar_open_browser("chrome"),
                  bg=BG3, fg=FG, relief="flat", font=FONT, padx=8, pady=3).pack(side="right", padx=2)
        self.radar_browser_lbl = tk.Label(src_frame, text="Веб-радар:", bg=BG, fg=MUTED, font=FONT)
        self.radar_browser_lbl.pack(side="right", padx=6)
        
        frame_buy = tk.Frame(f, bg=BG)
        frame_buy.pack(side="left", fill="both", expand=True, padx=(5, 2), pady=5)
        tk.Label(frame_buy, text="▲ ПОКУПКИ", bg=BG, fg=MUTED,
                 font=("Consolas", 9), anchor="w", justify="left").pack(fill="x")
        self.radar_tbl_buy = _RadarCanvasTable(frame_buy, self._radar_on_select)
        self.radar_detail_buy = tk.Label(frame_buy, text="—", bg=BG, fg=MUTED,
                                         font=FONT, anchor="w", justify="left")
        self.radar_detail_buy.pack(side="bottom", fill="x", padx=6, pady=(0, 4))

        frame_sell = tk.Frame(f, bg=BG)
        frame_sell.pack(side="right", fill="both", expand=True, padx=(2, 5), pady=5)
        tk.Label(frame_sell, text="▼ ПРОДАЖИ", bg=BG, fg=MUTED,
                 font=("Consolas", 9), anchor="w", justify="left").pack(fill="x")
        self.radar_tbl_sell = _RadarCanvasTable(frame_sell, self._radar_on_select)
        self.radar_detail_sell = tk.Label(frame_sell, text="—", bg=BG, fg=MUTED,
                                          font=FONT, anchor="w", justify="left")
        self.radar_detail_sell.pack(side="bottom", fill="x", padx=6, pady=(0, 4))
        
        return f

    def _radar_on_select(self, c):
        if not c:
            return
        sym = c.get("symbol", "")
        side = c.get("side", "?")
        qmin = int(round(c.get("min_qty", 0) or 0))
        qmax = int(round(c.get("max_qty", 0) or 0))
        qty = f"{qmin}" if qmin == qmax else f"{qmin}-{qmax}"
        det = c.get("detector") or "aggregator"
        iv = float(c.get("interval", 0) or 0)
        side_ru = "ПОКУПКА" if side == "buy" else ("ПРОДАЖА" if side == "sell" else side.upper())
        wait_ru = "да" if c.get("waiting_price") else "нет"
        txt = (
            f"{sym} {side_ru} | лот={qty} | инт={iv:.2f}с | ударов={c.get('count', 0)} | "
            f"цена={_radar_price_str(c)} | ожид={wait_ru} | "
            f"долг={int(round(c.get('debt_lots', 0) or 0))} | мс={c.get('ms_str', '—')} | алг={det}"
        )
        if side == "buy":
            self.radar_detail_buy.config(text=txt)
        else:
            self.radar_detail_sell.config(text=txt)

    def _radar_countdown_tick(self):
        try:
            if self.nb.index("current") == self.nb.index(self.tab_radar):
                now = time.time()
                self.radar_tbl_buy.update_countdowns(now)
                self.radar_tbl_sell.update_countdowns(now)
        except Exception:
            pass
        self.root.after(500, self._radar_countdown_tick)

    def _radar_refresh(self):
        # Обновлять только если вкладка Радар активна
        try:
            if self.nb.index("current") != self.nb.index(self.tab_radar):
                self.root.after(5000, self._radar_refresh)
                return
        except:
            pass
        clusters = _radar_load_live(self.radar_source.get())
        now = time.time()
        # Свежесть — по updated_ms файла, а не по last_time кластера (у медленных роботов
        # last_time законно бывает давно). Если файл свежий — показываем всё, что в нём есть.
        FILE_STALE_SEC = 120
        updated_ms = 0
        try:
            for key in ("updated_ms",):
                pass
            j = None
            src = self.radar_source.get()
            paths = {"baseline": [DATA / "entities_live.json"],
                     "challenger": [DATA / "entities_live_interval.json"],
                     "both": [DATA / "entities_live.json", DATA / "entities_live_interval.json"]}.get(src, [])
            for fp in paths:
                try:
                    d = json.loads(fp.read_text(encoding="utf-8"))
                    updated_ms = max(updated_ms, int(d.get("updated_ms") or 0))
                except Exception:
                    pass
        except Exception:
            pass
        age_sec = int((time.time() * 1000 - updated_ms) / 1000) if updated_ms else 999999
        file_stale = age_sec > FILE_STALE_SEC
        if file_stale:
            clusters = []
        clusters = sorted(clusters, key=_radar_vpm, reverse=True)
        buy = [c for c in clusters if (c.get("side") or "buy") == "buy"]
        sell = [c for c in clusters if (c.get("side") or "buy") != "buy"]
        self.radar_tbl_buy.update(buy, now, "buy")
        self.radar_tbl_sell.update(sell, now, "sell")
        msg = ""
        if file_stale:
            if updated_ms:
                msg = f"данные устарели на {age_sec // 60} мин (файл обновлялся {datetime.fromtimestamp(updated_ms / 1000).strftime('%d.%m %H:%M')})"
            else:
                msg = "данных нет (файл отсутствует или не читается)"
        try:
            self.radar_stale_lbl.config(text=msg)
        except Exception:
            pass
        self.root.after(5000, self._radar_refresh)

    def _radar_open_browser(self, kind):
        url = "http://127.0.0.1:8788"
        # проверить, отвечает ли веб-сервер
        try:
            import urllib.request
            urllib.request.urlopen(url + "/api/live", timeout=2)
        except Exception:
            try:
                self.radar_browser_lbl.config(text="веб-сервер не запущен — запускаю...")
            except Exception:
                pass
            try:
                _pyw = Path(sys.executable).with_name("pythonw.exe")
                if not _pyw.exists():
                    _pyw = Path(sys.executable)
                wp = str(BASE / "tools" / "web_panel.py")
                src = self.radar_source.get() if hasattr(self, "radar_source") else "both"
                subprocess.Popen([str(_pyw), wp, "--source", src], cwd=str(BASE), env=os.environ.copy())
                time.sleep(1.5)
                import urllib.request as _ur
                _ur.urlopen(url + "/api/live", timeout=2)
            except Exception as e:
                try:
                    self.radar_browser_lbl.config(text=f"веб-сервер не запускается: {e}")
                except Exception:
                    pass
                return
        exe = None
        if kind == "chrome":
            for pth in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"):
                if Path(pth).exists():
                    exe = pth; break
        elif kind == "edge":
            for pth in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
                if Path(pth).exists():
                    exe = pth; break
        elif kind == "yandex":
            _cands = [
                r"C:\Program Files\Yandex\YandexBrowser\Application\browser.exe",
                r"C:\Program Files (x86)\Yandex\YandexBrowser\Application\browser.exe",
            ]
            _lad = os.environ.get("LOCALAPPDATA", "")
            if _lad:
                _cands.append(str(Path(_lad) / "Yandex" / "YandexBrowser" / "Application" / "browser.exe"))
            for pth in _cands:
                if Path(pth).exists():
                    exe = pth; break
        if exe:
            try:
                subprocess.Popen([exe, url])
                try:
                    self.radar_browser_lbl.config(text=f"открыто в {kind}")
                except Exception:
                    pass
            except Exception as e:
                try:
                    self.radar_browser_lbl.config(text=f"ошибка: {e}")
                except Exception:
                    pass
        else:
            try:
                self.radar_browser_lbl.config(text=f"{kind} не найден")
            except Exception:
                pass

    def _tab_overlay(self):
        f = ttk.Frame(self.nb)
        self.overlay_panel = OverlayPanel(f, self.root, str(DATA))
        return f

    def _tab_web(self):
        f = ttk.Frame(self.nb)
        
        # Status
        status_frame = tk.Frame(f, bg=BG)
        status_frame.pack(fill="x", padx=6, pady=(6, 2))
        self.web_status_lbl = tk.Label(status_frame, text="Веб-сервер: остановлен", 
                                       bg=BG, fg=MUTED, font=FONT, anchor="w")
        self.web_status_lbl.pack(side="left", fill="x", expand=True)
        
        # Source selector
        self.web_source_var = tk.StringVar(value="baseline")
        src_frame = tk.Frame(f, bg=BG)
        src_frame.pack(fill="x", padx=6, pady=2)
        tk.Label(src_frame, text="Источник:", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        for val, txt in [("baseline", "Эталон"), ("challenger", "Кандидат"), ("both", "Оба")]:
            tk.Radiobutton(src_frame, text=txt, variable=self.web_source_var, value=val,
                          bg=BG, fg=FG, selectcolor=BG3, font=FONT,
                          command=self._on_web_source_change).pack(side="left", padx=4)
        
        # Controls
        ctrl_frame = tk.Frame(f, bg=BG)
        ctrl_frame.pack(fill="x", padx=6, pady=4)
        self.web_start_btn = tk.Button(ctrl_frame, text="▶ Запустить", 
                                       command=self._btn_web_start,
                                       bg="#254e2b", fg="white", relief="flat", font=FONT)
        self.web_start_btn.pack(side="left", padx=2)
        self.web_stop_btn = tk.Button(ctrl_frame, text="⏹ Остановить", 
                                      command=self._btn_web_stop,
                                      bg="#5a2a2a", fg="white", relief="flat", font=FONT,
                                      state="disabled")
        self.web_stop_btn.pack(side="left", padx=2)
        
        # URL display
        url_frame = tk.Frame(f, bg=BG)
        url_frame.pack(fill="x", padx=6, pady=2)
        tk.Label(url_frame, text="Локальный:", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        self.web_local_url = tk.Label(url_frame, text="http://127.0.0.1:8788", 
                                      bg=BG, fg=ACCENT, font=FONT_MONO)
        self.web_local_url.pack(side="left", padx=4)
        tk.Button(url_frame, text="Открыть", command=lambda: self._open_url("http://127.0.0.1:8788"),
                 bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left", padx=2)
        
        # Browser buttons
        browsers_frame = tk.Frame(f, bg=BG)
        browsers_frame.pack(fill="x", padx=6, pady=2)
        tk.Label(browsers_frame, text="Браузеры:", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        tk.Button(browsers_frame, text="Chrome", command=lambda: self._open_in_browser("chrome", "http://127.0.0.1:8788"),
                 bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left", padx=2)
        tk.Button(browsers_frame, text="Яндекс", command=lambda: self._open_in_browser("yandex", "http://127.0.0.1:8788"),
                 bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left", padx=2)
        tk.Button(browsers_frame, text="Edge", command=lambda: self._open_in_browser("edge", "http://127.0.0.1:8788"),
                 bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left", padx=2)
        
        lan_frame = tk.Frame(f, bg=BG)
        lan_frame.pack(fill="x", padx=6, pady=2)
        tk.Label(lan_frame, text="По сети (телефон):", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        self.web_lan_url = tk.Label(lan_frame, text="—", bg=BG, fg=ACCENT, font=FONT_MONO)
        self.web_lan_url.pack(side="left", padx=4)
        tk.Button(lan_frame, text="Открыть", command=self._open_lan_url,
                 bg=BG3, fg=FG, relief="flat", font=FONT, state="disabled").pack(side="left", padx=2)
        self.web_lan_open_btn = lan_frame.winfo_children()[-1]
        
        # Info
        self.web_info_lbl = tk.Label(f, text="Порт: 8788 | Автообновление: 1с", 
                                     bg=BG, fg=MUTED, font=FONT, anchor="w")
        self.web_info_lbl.pack(fill="x", padx=6, pady=4)
        
        self.web_process = None
        self.web_lan_ip = None
        return f

    def _on_web_source_change(self):
        if self.web_process:
            self._btn_web_stop()
            self.root.after(500, self._btn_web_start)

    def _btn_web_start(self):
        if self.web_process:
            return
        self.web_status_lbl.config(text="Запуск веб-сервера...", fg=YELLOW)
        threading.Thread(target=self._start_web_server, daemon=True).start()

    def _start_web_server(self):
        try:
            source = self.web_source_var.get()
            cmd = [str(PYTHONW), "tools/web_panel.py", "--source", source]
            self.web_process = subprocess.Popen(
                cmd, cwd=str(BASE), env=os.environ.copy(),
                creationflags=0x00000008
            )
            self.root.after(0, self._on_web_started)
        except Exception as e:
            self.root.after(0, lambda: self.web_status_lbl.config(text=f"Ошибка: {e}", fg=RED))

    def _on_web_started(self):
        self.web_start_btn.config(state="disabled")
        self.web_stop_btn.config(state="normal")
        self.web_status_lbl.config(text=f"Веб-сервер: запущен (PID {self.web_process.pid})", fg=GREEN)
        self._update_lan_url()

    def _btn_web_stop(self):
        if not self.web_process:
            return
        try:
            self.web_process.terminate()
            self.web_process = None
        except Exception:
            pass
        self.web_start_btn.config(state="normal")
        self.web_stop_btn.config(state="disabled")
        self.web_status_lbl.config(text="Веб-сервер: остановлен", fg=MUTED)
        self.web_lan_url.config(text="—")
        self.web_lan_open_btn.config(state="disabled")

    def _update_lan_url(self):
        try:
            import socket
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            self.web_lan_ip = ip
            self.web_lan_url.config(text=f"http://{ip}:8788")
            self.web_lan_open_btn.config(state="normal")
        except Exception:
            pass

    def _open_in_browser(self, browser, url):
        import webbrowser
        browsers = {
            "chrome": ["C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
                       "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe"],
            "yandex": ["C:\\Program Files\\Yandex\\YandexBrowser\\Application\\browser.exe",
                       "C:\\Program Files (x86)\\Yandex\\YandexBrowser\\Application\\browser.exe"],
            "edge": ["C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
                     "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe"],
        }
        cands = list(browsers.get(browser, []))
        _lad = os.environ.get("LOCALAPPDATA", "")
        if browser == "yandex" and _lad:
            cands.append(str(Path(_lad) / "Yandex" / "YandexBrowser" / "Application" / "browser.exe"))
        path = ""
        for c in cands:
            if Path(c).exists():
                path = c; break
        try:
            if path:
                webbrowser.get(f'"{path}" %s').open(url)
            else:
                webbrowser.open(url)
        except Exception:
            webbrowser.open(url)

    def _open_url(self, url):
        import webbrowser
        webbrowser.open(url)

    def _open_lan_url(self):
        if self.web_lan_ip:
            self._open_url(f"http://{self.web_lan_ip}:8788")


    def _monitor_refresh(self):
        self.mon_tv.delete(*self.mon_tv.get_children())
        files = [
            ("История детекторов", "data/robots_history.jsonl"),
            ("История детекторов", "data/challenger_history.jsonl"),
            ("История детекторов", "data/challenger_matches.jsonl"),
            ("Арбитраж/фандинг", "data/arb_history.jsonl"),
            ("Арбитраж/фандинг", "data/funding_history.jsonl"),
            ("Арбитраж/фандинг", "data/arb_pairs.json"),
            ("Арбитраж/фандинг", "data/entities_live_interval.json"),
            ("Состояние", "data/bridge_state.json"),
            ("Логи", "output/shell.log"),
            ("Логи", "output/aggregator.log"),
        ]
        total_size = 0
        max_file = ("", 0)
        rows = []
        for group, rel_path in files:
            p = BASE / rel_path
            if not p.exists():
                continue
            try:
                sz = p.stat().st_size
                total_size += sz
                if sz > max_file[1]:
                    max_file = (rel_path, sz)
                lines = sum(1 for _ in open(p, encoding="utf-8", errors="ignore"))
                modified = datetime.fromtimestamp(p.stat().st_mtime).strftime("%d.%m %H:%M")
                rows.append((group, rel_path, sz, lines, modified))
            except Exception:
                pass
        rows.sort(key=lambda x: x[2], reverse=True)
        for group, name, sz, lines, modified in rows:
            sz_mb = sz / 1024 / 1024
            if sz_mb < 1:
                tag = "green"
                sz_str = f"{sz / 1024:.1f} КБ"
            elif sz_mb < 10:
                tag = "yellow"
                sz_str = f"{sz_mb:.2f} МБ"
            else:
                tag = "red"
                sz_str = f"{sz_mb:.2f} МБ"
            self.mon_tv.insert("", "end", values=(group, name, sz_str, lines, modified), tags=(tag,))
        total_mb = total_size / 1024 / 1024
        self.mon_summary.config(text=f"Всего: {len(rows)} файлов | {total_mb:.2f} МБ | Самый большой: {max_file[0]} ({max_file[1] / 1024 / 1024:.2f} МБ)")

    def _tab_cleanup(self):
        from tools.cleanup_old import scan_old, delete_old
        f = ttk.Frame(self.nb)
        
        # === МОНИТОРИНГ ФАЙЛОВ ===
        mon_frame = tk.Frame(f, bg=BG)
        mon_frame.pack(fill="x", padx=6, pady=(6, 4))
        
        tk.Label(mon_frame, text="📊 Мониторинг файлов", bg=BG, fg=ACCENT, font=FONT_B, anchor="w").pack(fill="x")
        
        self.mon_summary = tk.Label(mon_frame, text="—", bg=BG, fg=MUTED, font=FONT_MONO, anchor="w")
        self.mon_summary.pack(fill="x", pady=(2, 4))
        
        mon_btns = tk.Frame(mon_frame, bg=BG)
        mon_btns.pack(fill="x", pady=(0, 4))
        tk.Button(mon_btns, text="⟳ Обновить", command=self._monitor_refresh,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left")
        
        mon_cols = ("group", "name", "size", "lines", "modified")
        self.mon_tv = ttk.Treeview(mon_frame, columns=mon_cols, show="headings", height=8)
        self.mon_tv.tag_configure("green", foreground=GREEN)
        self.mon_tv.tag_configure("yellow", foreground=YELLOW)
        self.mon_tv.tag_configure("red", foreground=RED)
        for c, t, w in [("group", "Группа", 120), ("name", "Файл", 280), 
                        ("size", "Размер", 90), ("lines", "Строк", 70), ("modified", "Изменён", 110)]:
            self.mon_tv.heading(c, text=t)
            self.mon_tv.column(c, width=w, anchor="center" if c != "name" else "w")
        self.mon_tv.pack(fill="x", pady=(0, 4))
        
        ttk.Separator(f, orient="horizontal").pack(fill="x", padx=6, pady=4)
        
        # === СУЩЕСТВУЮЩАЯ ОЧИСТКА ===
        top = tk.Frame(f, bg=BG)
        top.pack(fill="x", padx=6, pady=(6, 2))
        tk.Label(top, text="Удалять старше (дней):", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        self.clean_days = tk.Entry(top, width=4, bg=BG3, fg=FG, insertbackground=FG, relief="flat")
        self.clean_days.insert(0, "2")
        self.clean_days.pack(side="left", padx=(4, 8))
        tk.Button(top, text="🔍 Показать", command=self._clean_scan,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left", padx=2)
        tk.Button(top, text="🗑 Удалить выбранное", command=self._clean_delete_selected,
                  bg="#5a2a2a", fg="white", relief="flat", font=FONT).pack(side="left", padx=2)
        tk.Button(top, text="🗑 Удалить всё найденное", command=self._clean_delete_all,
                  bg="#4a1a1a", fg="white", relief="flat", font=FONT).pack(side="left", padx=2)

        self.clean_msg = tk.Label(f, text="—", bg=BG, fg=MUTED, font=FONT_MONO, anchor="w")
        self.clean_msg.pack(fill="x", padx=6, pady=(2, 4))

        self.clean_tv = ttk.Treeview(f, columns=("name", "date", "size"), show="headings")
        for c, t, w in [("name", "Файл", 380), ("date", "Дата", 110), ("size", "Размер, МБ", 110)]:
            self.clean_tv.heading(c, text=t)
            self.clean_tv.column(c, width=w, anchor="w" if c == "name" else "center")
        self.clean_tv.pack(fill="both", expand=True, padx=6, pady=(0, 4))

        tk.Label(f, text="Резервные копии настроек (в корне, *.bak*)", bg=BG, fg=YELLOW, font=FONT_B, anchor="w").pack(fill="x", padx=6, pady=(8, 2))
        bbar = tk.Frame(f, bg=BG); bbar.pack(fill="x", padx=6, pady=(0, 2))
        tk.Button(bbar, text="🔍 Показать бэкапы", command=self._bak_scan,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left", padx=2)
        tk.Button(bbar, text="🗑 Удалить выбранные бэкапы", command=self._bak_delete_selected,
                  bg="#5a2a2a", fg="white", relief="flat", font=FONT).pack(side="left", padx=2)
        self.bak_msg = tk.Label(f, text="—", bg=BG, fg=MUTED, font=FONT_MONO, anchor="w")
        self.bak_msg.pack(fill="x", padx=6, pady=(2, 2))
        self.bak_tv = ttk.Treeview(f, columns=("name", "date", "size"), show="headings", height=5)
        for c, ttl, w in [("name", "Файл", 380), ("date", "Дата", 110), ("size", "Размер, МБ", 110)]:
            self.bak_tv.heading(c, text=ttl)
            self.bak_tv.column(c, width=w, anchor="w" if c == "name" else "center")
        self.bak_tv.pack(fill="x", padx=6, pady=(0, 4))

        return f

    def _clean_days_val(self):
        try:
            return max(1, int(self.clean_days.get().strip() or "2"))
        except ValueError:
            return 2

    def _clean_scan(self):
        try:
            from tools.cleanup_old import scan_old
            res = scan_old(self._clean_days_val())
            self.clean_tv.delete(*self.clean_tv.get_children())
            for name, sz, d in res["files"]:
                self.clean_tv.insert("", "end", iid=name, values=(name, d, f"{sz / 1024 / 1024:.2f}"))
            self.clean_msg.config(text=f"Найдено: {res['total_count']} файлов, {res['total_size'] / 1024 / 1024:.1f} МБ")
        except Exception as e:
            self.clean_msg.config(text=f"ошибка: {e}")

    def _clean_delete_selected(self):
        sel = list(self.clean_tv.selection())
        if not sel:
            self.clean_msg.config(text="выбери строки в таблице (Ctrl/Shift)")
            return
        from tkinter import messagebox
        if not messagebox.askyesno("Очистка", f"Удалить {len(sel)} выбранных файлов?"):
            return
        try:
            from tools.cleanup_old import delete_old
            r = delete_old(self._clean_days_val(), names=set(sel))
            self.clean_msg.config(text=f"Удалено: {r['count']}, освобождено {r['freed'] / 1024 / 1024:.1f} МБ")
            self._clean_scan()
        except Exception as e:
            self.clean_msg.config(text=f"ошибка: {e}")

    def _clean_delete_all(self):
        from tkinter import messagebox
        n = len(self.clean_tv.get_children())
        if n == 0:
            self.clean_msg.config(text="нечего удалять — сначала Показать")
            return
        if not messagebox.askyesno("Очистка", f"Удалить ВСЁ найденное ({n} файлов)?"):
            return
        try:
            from tools.cleanup_old import delete_old
            r = delete_old(self._clean_days_val())
            self.clean_msg.config(text=f"Удалено: {r['count']}, освобождено {r['freed'] / 1024 / 1024:.1f} МБ")
            self._clean_scan()
        except Exception as e:
            self.clean_msg.config(text=f"ошибка: {e}")



    def _bak_scan(self):
        try:
            from tools.cleanup_old import scan_config_backups
            res = scan_config_backups()
            self.bak_tv.delete(*self.bak_tv.get_children())
            for name, sz, d in res["files"]:
                self.bak_tv.insert("", "end", iid=name, values=(name, d, f"{sz / 1024 / 1024:.2f}"))
            self.bak_msg.config(text=f"Бэкапов: {res['total_count']}, {res['total_size'] / 1024 / 1024:.1f} МБ")
        except Exception as e:
            self.bak_msg.config(text=f"ошибка: {e}")

    def _bak_delete_selected(self):
        sel = list(self.bak_tv.selection())
        if not sel:
            self.bak_msg.config(text="выбери строки в таблице бэкапов")
            return
        from tkinter import messagebox
        if not messagebox.askyesno("Бэкапы конфигов", f"Удалить {len(sel)} бэкапов?"):
            return
        try:
            from tools.cleanup_old import delete_config_backups
            r = delete_config_backups(names=set(sel))
            self.bak_msg.config(text=f"Удалено: {r['count']}, {r['freed'] / 1024 / 1024:.1f} МБ")
            self._bak_scan()
        except Exception as e:
            self.bak_msg.config(text=f"ошибка: {e}")

    def _tab_stats(self):
        f = ttk.Frame(self.nb)
        top = tk.Frame(f, bg=BG); top.pack(fill="x", padx=6, pady=(6, 2))
        self.st_src = tk.StringVar(value="baseline")
        tk.Radiobutton(top, text="Эталон", variable=self.st_src, value="baseline",
                       bg=BG, fg=FG, selectcolor=BG3, font=FONT,
                       command=self._stats_refresh).pack(side="left")
        tk.Radiobutton(top, text="Кандидат", variable=self.st_src, value="challenger",
                       bg=BG, fg=FG, selectcolor=BG3, font=FONT,
                       command=self._stats_refresh).pack(side="left", padx=(4, 10))
        tk.Button(top, text="⟳ Обновить", command=self._stats_refresh,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="right")
        tk.Button(top, text="💾 Скачать выбранное", command=self._stats_download,
                  bg="#254e2b", fg="white", relief="flat", font=FONT).pack(side="right", padx=4)

        self.st_gran = tk.StringVar(value="hours")
        gframe = tk.Frame(top, bg=BG); gframe.pack(side="left", padx=(10, 4))
        tk.Label(gframe, text="Гистограмма:", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        for val, txt in [("days", "Дни"), ("hours", "Часы"), ("minutes", "Минуты")]:
            tk.Radiobutton(gframe, text=txt, variable=self.st_gran, value=val,
                           bg=BG, fg=FG, selectcolor=BG3, font=FONT,
                           command=self._stats_hist).pack(side="left", padx=2)

        flt = tk.Frame(f, bg=BG); flt.pack(fill="x", padx=6, pady=(2, 2))
        def ent(lbl, w=8):
            tk.Label(flt, text=lbl, bg=BG, fg=MUTED, font=FONT).pack(side="left")
            e = tk.Entry(flt, width=w, bg=BG3, fg=FG, insertbackground=FG, relief="flat")
            e.pack(side="left", padx=(2, 8)); return e
        self.st_sym = ent("Тикер:", 7)
        self.st_side = tk.StringVar(value="все")
        tk.Label(flt, text="Сторона:", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        tk.OptionMenu(flt, self.st_side, "все", "buy", "sell").pack(side="left", padx=(2, 8))
        self.st_session = tk.StringVar(value="все")
        tk.Label(flt, text="Сессия:", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        tk.OptionMenu(flt, self.st_session, "все", "утро", "основная", "вечер").pack(side="left", padx=(2, 8))
        self.st_qmin = ent("Объём от:", 6); self.st_qmax = ent("до:", 6)
        self.st_imin = ent("Инт. от:", 6); self.st_imax = ent("до:", 6)
        self.st_rep = ent("Повторов≥:", 4)
        self.st_h1 = ent("Час от:", 3); self.st_h2 = ent("до:", 3)
        self.st_sort = tk.StringVar(value="время↓")
        tk.Label(flt, text="Сортировка:", bg=BG, fg=MUTED, font=FONT).pack(side="left")
        tk.OptionMenu(flt, self.st_sort, "время↓", "время↑", "тикер", "длительность").pack(side="left", padx=(2, 8))

        self.st_info = tk.Label(f, text="—", bg=BG, fg=MUTED, font=FONT_MONO, anchor="w")
        self.st_info.pack(fill="x", padx=6, pady=(2, 2))

        mid = tk.Frame(f, bg=BG); mid.pack(fill="both", expand=True, padx=6, pady=(0, 4))
        left = ttk.Frame(mid); left.pack(side="left", fill="both", expand=True)
        self.st_subnb = ttk.Notebook(left)
        self.st_subnb.pack(fill="both", expand=True)
        self.st_subnb.bind("<<NotebookTabChanged>>", self._stats_sub_tab_changed)

        f_sess = ttk.Frame(self.st_subnb)
        cols = ("t1", "t2", "sym", "side", "qty", "iv", "dur", "hits", "rep", "reg")
        self.st_tv = ttk.Treeview(f_sess, columns=cols, show="headings")
        for c, ttl, w in [("t1", "Вкл.", 70), ("t2", "Выкл.", 70), ("sym", "Тикер", 70),
                          ("side", "Стор.", 50), ("qty", "Объём", 70), ("iv", "Инт.", 60),
                          ("dur", "Длит.", 70), ("hits", "Сигн.", 50),
                          ("rep", "Макс.повт", 70), ("reg", "Регулярн.", 70)]:
            self.st_tv.heading(c, text=ttl); self.st_tv.column(c, width=w, anchor="center")
        self.st_tv.pack(fill="both", expand=True)
        self.st_subnb.add(f_sess, text="Сессии")

        f_meta = ttk.Frame(self.st_subnb)
        mcols = ("sym", "side", "iv", "n", "in_h", "out_h", "qty", "hits", "dur")
        self.st_meta_tv = ttk.Treeview(f_meta, columns=mcols, show="headings")
        for c, ttl, w in [("sym", "Тикер", 70), ("side", "Стор.", 50), ("iv", "Период", 70),
                          ("n", "Сессий", 55), ("in_h", "Обычно вкл.", 95),
                          ("out_h", "Обычно выкл.", 95), ("qty", "Лот", 60),
                          ("hits", "Ударов", 65), ("dur", "Длит., мин", 80)]:
            self.st_meta_tv.heading(c, text=ttl); self.st_meta_tv.column(c, width=w, anchor="center")
        self.st_meta_tv.pack(fill="both", expand=True)
        self.st_subnb.add(f_meta, text="Мета (закономерности)")

        # Вкладка Арбитраж
        f_arb = ttk.Frame(self.st_subnb)
        arb_cols = ("ts", "pair", "spread", "ema", "dev", "signal", "max_day", "min_day")
        self.st_arb_tv = ttk.Treeview(f_arb, columns=arb_cols, show="headings")
        for c, ttl, w in [("ts", "Время", 130), ("pair", "Связка", 100), ("spread", "Спред", 90),
                          ("ema", "Средняя", 90), ("dev", "Откл.", 90), ("signal", "Сигнал", 80),
                          ("max_day", "Макс.день", 100), ("min_day", "Мин.день", 100)]:
            self.st_arb_tv.heading(c, text=ttl)
            self.st_arb_tv.column(c, width=w, anchor="center")
        self.st_arb_tv.pack(fill="both", expand=True)
        self.st_arb_tv.bind("<ButtonRelease-1>", lambda e: self._stats_on_arb_click(e))
        self.st_subnb.add(f_arb, text="Арбитраж")

        # Вкладка Фандинг
        f_fund = ttk.Frame(self.st_subnb)
        fund_cols = ("ts", "sym", "settled", "fpc", "position", "total")
        self.st_fund_tv = ttk.Treeview(f_fund, columns=fund_cols, show="headings")
        for c, ttl, w in [("ts", "Время", 130), ("sym", "Тикер", 80), ("settled", "Ставка", 100),
                          ("fpc", "За контракт", 110), ("position", "Позиция", 80), ("total", "Итого", 110)]:
            self.st_fund_tv.heading(c, text=ttl)
            self.st_fund_tv.column(c, width=w, anchor="center")
        self.st_fund_tv.pack(fill="both", expand=True)
        self.st_fund_tv.bind("<ButtonRelease-1>", lambda e: self._stats_on_fund_click(e))
        self.st_subnb.add(f_fund, text="Фандинг")

        right = tk.Frame(mid, bg=BG); right.pack(side="right", fill="y", padx=(6, 0))
        tk.Label(right, text="Гистограмма: Эталон", bg=BG, fg=ACCENT, font=FONT).pack(anchor="w")
        self.st_cv = tk.Canvas(right, width=420, height=120, bg=BG2, highlightthickness=0)
        self.st_cv.pack(pady=(0, 4))
        tk.Label(right, text="Гистограмма: Кандидат", bg=BG, fg=ACCENT, font=FONT).pack(anchor="w")
        self.st_cv2 = tk.Canvas(right, width=420, height=120, bg=BG2, highlightthickness=0)
        self.st_cv2.pack()

        tk.Label(right, text="Клик по строке: арбитраж/фандинг", bg=BG, fg=MUTED, font=FONT).pack(anchor="w", pady=(8, 0))
        self.st_arb_period = tk.StringVar(value="hour")
        pframe = tk.Frame(right, bg=BG)
        pframe.pack(anchor="w", pady=(2, 0))
        for val, txt in [("hour", "Час"), ("day", "День"), ("month", "Месяц")]:
            tk.Radiobutton(pframe, text=txt, variable=self.st_arb_period, value=val,
                           bg=BG, fg=FG, selectcolor=BG3, font=("Segoe UI", 8),
                           command=self._stats_redraw_arb).pack(side="left", padx=2)
        self.st_cv3 = tk.Canvas(right, width=420, height=120, bg=BG2, highlightthickness=0)
        self.st_cv3.pack()
        self.st_arb_stats_label = tk.Label(right, text="", bg=BG, fg=MUTED, font=("Consolas", 8), anchor="w")
        self.st_arb_stats_label.pack(fill="x", pady=(2, 0))

        self._stats_rows = []
        self._stats_sessions = []
        self._stats_refresh()
        return f

    def _stats_sub_tab_changed(self, ev=None):
        try:
            sel = self.st_subnb.index("current")
            txt = self.st_subnb.tab(sel, "text")
            if txt == "Арбитраж":
                self._stats_arb_fill()
            elif txt == "Фандинг":
                self._stats_fund_fill()
        except Exception:
            pass

    def _stats_arb_fill(self):
        self.st_arb_tv.delete(*self.st_arb_tv.get_children())
        if not self._arb_pairs:
            self.st_arb_tv.insert("", "end", values=("—", "нет пар", "", "", "", "", "", ""))
            return
        now = datetime.now().strftime("%d.%m %H:%M")
        for name, cfg in self._arb_pairs.items():
            st = self._arb_daily_stats.get(name) or {}
            tr = self._arb_trackers.get(name)
            unit = st.get("last_unit", "₽")
            sp = st.get("last_spread")
            ema = getattr(tr, "ema", None) if tr else None
            dev = tr.deviation() if tr else None
            thr = float(cfg.get("threshold", 0) or 0)
            sig = ""
            if thr and dev is not None and abs(dev) >= thr:
                sig = "▲" if dev > 0 else "▼"
            mx = st.get("max_spread"); mn = st.get("min_spread")
            self.st_arb_tv.insert("", "end", values=(
                now, name,
                f"{sp:+.4f}{unit}" if sp is not None else "—",
                f"{ema:+.4f}{unit}" if ema is not None else "—",
                f"{dev:+.4f}{unit}" if dev is not None else "—",
                sig,
                f"{mx:+.4f}{unit}" if mx not in (None, -float("inf")) else "—",
                f"{mn:+.4f}{unit}" if mn not in (None, float("inf")) else "—",
            ))

    def _stats_fund_fill(self):
        self._reload_funding()
        self.st_fund_tv.delete(*self.st_fund_tv.get_children())
        if not self._fund_funding:
            self.st_fund_tv.insert("", "end", values=("—", "нет данных", "", "", "", ""))
            return
        now = datetime.now().strftime("%d.%m %H:%M")
        items = []
        for sym, v in (self._fund_funding or {}).items():
            v = v or {}
            lot = v.get("lot") or 0
            s = v.get("settled_rub") if v.get("settled_rub") is not None else v.get("funding_per_unit")
            fpc = v.get("funding_per_contract") if v.get("funding_per_contract") is not None else (s * lot if (s is not None and lot) else None)
            pos = self._fund_mypos.get(sym, 0)
            total = (-pos * fpc) if (fpc is not None and pos) else None
            items.append((0 if pos else (1 if (fpc and abs(float(fpc)) > 0) else 2), -(abs(float(fpc or 0))), sym, s, fpc, pos, total))
        items.sort()
        for _, _, sym, s, fpc, pos, total in items:
            self.st_fund_tv.insert("", "end", values=(
                now, sym,
                f"{s:+.6f}" if s is not None else "—",
                f"{fpc:+.2f}" if fpc is not None else "—",
                f"{pos:+g}" if pos else "—",
                f"{total:+.2f}" if total is not None else "—",
            ))


    def _stats_on_arb_click(self, event):
        sel = self.st_arb_tv.selection()
        if not sel: return
        vals = self.st_arb_tv.item(sel[0])["values"]
        if len(vals) >= 2:
            pair = vals[1]  # колонка "Связка"
            self._arb_selected_pair = pair
            self._stats_draw_arb_hist(pair, self.st_arb_period.get())

    def _stats_redraw_arb(self):
        if hasattr(self, "_arb_selected_pair"):
            self._stats_draw_arb_hist(self._arb_selected_pair, self.st_arb_period.get())

    def _stats_on_fund_click(self, event):
        sel = self.st_fund_tv.selection()
        if not sel: return
        vals = self.st_fund_tv.item(sel[0])["values"]
        if len(vals) >= 2:
            sym = vals[1]  # колонка "Тикер"
            self._stats_draw_fund_hist(sym)

    def _stats_draw_arb_hist(self, pair, period="hour"):
        cv = self.st_cv3
        cv.delete("all")
        p = DATA / "arb_history.jsonl"
        records = []
        if p.exists():
            try:
                with open(p, encoding="utf-8") as fh:
                    for line in fh:
                        try:
                            r = json.loads(line)
                            if r.get("pair") != pair: continue
                            records.append(r)
                        except Exception:
                            continue
            except Exception:
                pass
        if not records:
            cv.create_text(210, 60, text="нет данных", fill=MUTED, font=("Consolas", 9))
            self.st_arb_stats_label.config(text="")
            return
        x0, y0, w, h = 12, 26, 396, 74
        cv.create_line(x0, y0 + h, x0 + w, y0 + h, fill=MUTED)
        if period == "hour":
            keys = [f"{(m // 5) * 5:02d}" for m in range(0, 60, 5)]
            cnt = {}
            for r in records:
                ts = r.get("timestamp", "")
                if not ts: continue
                dt = datetime.fromisoformat(ts)
                k = f"{(dt.minute // 5) * 5:02d}"
                av = r.get("avg_spread")
                if av is None: continue
                a, c = cnt.get(k, (0.0, 0))
                cnt[k] = (a + av, c + 1)
            vals = [(cnt[k][0] / cnt[k][1]) if k in cnt and cnt[k][1] else 0.0 for k in keys]
            title = f"Арбитраж: {pair} (час, 5мин)"
        elif period == "day":
            keys = [f"{h:02d}" for h in range(7, 24)]
            cnt = {}
            for r in records:
                ts = r.get("timestamp", "")
                if not ts: continue
                dt = datetime.fromisoformat(ts)
                k = f"{dt.hour:02d}"
                av = r.get("avg_spread")
                if av is None: continue
                a, c = cnt.get(k, (0.0, 0))
                cnt[k] = (a + av, c + 1)
            vals = [(cnt[k][0] / cnt[k][1]) if k in cnt and cnt[k][1] else 0.0 for k in keys]
            title = f"Арбитраж: {pair} (день, часы)"
        else:
            keys = sorted(set(datetime.fromisoformat(r["timestamp"]).strftime("%Y-%m-%d") for r in records if r.get("timestamp")))
            cnt = {}
            for r in records:
                ts = r.get("timestamp", "")
                if not ts: continue
                dt = datetime.fromisoformat(ts)
                k = dt.strftime("%Y-%m-%d")
                av = r.get("avg_spread")
                if av is None: continue
                a, c = cnt.get(k, (0.0, 0))
                cnt[k] = (a + av, c + 1)
            vals = [(cnt[k][0] / cnt[k][1]) if k in cnt and cnt[k][1] else 0.0 for k in keys]
            title = f"Арбитраж: {pair} (месяц, дни)"
        cv.create_text(6, 6, text=title, anchor="nw", fill=MUTED, font=("Consolas", 8))
        if not keys:
            cv.create_text(x0 + w // 2, y0 + h // 2, text="нет данных", fill=MUTED, font=("Consolas", 9))
            self.st_arb_stats_label.config(text="")
            return
        mx = max([abs(v) for v in vals] + [1])
        bw = max(1.0, w / len(keys))
        zero_y = y0 + h // 2
        for i, k in enumerate(keys):
            v = (cnt[k][0] / cnt[k][1]) if k in cnt and cnt[k][1] else 0.0
            bh = int(h * abs(v) / mx / 2)
            if v >= 0:
                cv.create_rectangle(x0 + i * bw, zero_y - bh, x0 + (i + 1) * bw - 1, zero_y, fill=GREEN, outline="")
            else:
                cv.create_rectangle(x0 + i * bw, zero_y, x0 + (i + 1) * bw - 1, zero_y + bh, fill=RED, outline="")
        lbls = [(0, keys[0], "w"), (len(keys) // 2, keys[len(keys) // 2], "center"), (len(keys) - 1, keys[-1], "e")]
        for i, txt, anc in lbls:
            cx = x0 + int((i + 0.5) * bw)
            cv.create_text(cx, y0 + h + 10, text=txt, fill=MUTED, font=("Consolas", 7), anchor=anc)
        all_min = min((r.get("min_spread", 0) for r in records), default=0)
        all_max = max((r.get("max_spread", 0) for r in records), default=0)
        rng = all_max - all_min
        self.st_arb_stats_label.config(text=f"min: {all_min:+.4f}₽  max: {all_max:+.4f}₽  диапазон: {rng:.4f}₽")

    def _stats_draw_fund_hist(self, sym):
        cv = self.st_cv3
        cv.delete("all")
        title = f"Фандинг: {sym} (ставка по дням)"
        cv.create_text(6, 6, text=title, anchor="nw", fill=MUTED, font=("Consolas", 8))
        p = DATA / "funding_history.jsonl"
        cnt = {}
        if p.exists():
            try:
                with open(p, encoding="utf-8") as fh:
                    for line in fh:
                        try:
                            r = json.loads(line)
                            if r.get("symbol") != sym: continue
                            ts = r.get("timestamp", "")
                            if not ts: continue
                            dt = datetime.fromisoformat(ts)
                            k = dt.strftime("%Y-%m-%d")
                            settled = r.get("settled")
                            if settled is None:
                                settled = r.get("funding_per_contract") if r.get("funding_per_contract") is not None else r.get("settled_rub")
                            if settled is not None:
                                cnt[k] = cnt.get(k, 0) + float(settled)
                        except Exception:
                            continue
            except Exception:
                pass
        keys = sorted(cnt.keys())
        x0, y0, w, h = 12, 26, 396, 74
        cv.create_line(x0, y0 + h, x0 + w, y0 + h, fill=MUTED)
        if not keys:
            cv.create_text(x0 + w // 2, y0 + h // 2, text="нет данных", fill=MUTED, font=("Consolas", 9))
            return
        vals = [cnt.get(k, 0) for k in keys]
        mx = max([abs(v) for v in vals] + [1])
        bw = max(1.0, w / len(keys))
        zero_y = y0 + h // 2
        for i, k in enumerate(keys):
            v = cnt.get(k, 0)
            bh = int(h * abs(v) / mx / 2)
            if v >= 0:
                cv.create_rectangle(x0 + i * bw, zero_y - bh, x0 + (i + 1) * bw - 1, zero_y, fill=GREEN, outline="")
            else:
                cv.create_rectangle(x0 + i * bw, zero_y, x0 + (i + 1) * bw - 1, zero_y + bh, fill=RED, outline="")
        if len(keys) > 1:
            lbls = [(0, keys[0], "w"), (len(keys) // 2, keys[len(keys) // 2], "center"), (len(keys) - 1, keys[-1], "e")]
            for i, txt, anc in lbls:
                cx = x0 + int((i + 0.5) * bw)
                cv.create_text(cx, y0 + h + 10, text=txt, fill=MUTED, font=("Consolas", 7), anchor=anc)

    def _stats_file(self):
        name = "challenger_history.jsonl" if self.st_src.get() == "challenger" else "robots_history.jsonl"
        return DATA / name

    def _stats_refresh(self):
        self.st_tv.delete(*self.st_tv.get_children())
        self._stats_rows = []
        self._stats_sessions = []
        p = self._stats_file()
        if not p.exists():
            self.st_info.config(text="нет файла " + p.name); self._stats_hist(); return
        def _f(e, default=None):
            try: return float(e.get().strip().replace(",", "."))
            except Exception: return default
        qmin, qmax = _f(self.st_qmin), _f(self.st_qmax)
        imin, imax = _f(self.st_imin), _f(self.st_imax)
        repmin = _f(self.st_rep)
        h1, h2 = _f(self.st_h1), _f(self.st_h2)
        side = self.st_side.get(); symflt = (self.st_sym.get() or "").strip().upper()
        rows = []
        try:
            with open(p, encoding="utf-8") as fh:
                for line in fh:
                    try: r = json.loads(line)
                    except Exception: continue
                    sym = (r.get("symbol") or "").upper()
                    if symflt and symflt not in sym: continue
                    if side != "все" and (r.get("side") or "").lower() != side: continue
                    qv = r.get("qty_variants") or []
                    q = float(qv[0]) if qv else 0.0
                    if qmin is not None and q < qmin: continue
                    if qmax is not None and q > qmax: continue
                    iv = float(r.get("interval_avg") or 0)
                    if imin is not None and iv < imin: continue
                    if imax is not None and iv > imax: continue
                    rep = int(r.get("repeats") or 0)
                    if repmin is not None and rep < repmin: continue
                    st_ts = r.get("start_ts") or 0
                    en_ts = r.get("end_ts") or st_ts
                    try:
                        dt = datetime.fromtimestamp(float(st_ts))
                    except Exception:
                        dt = None
                    if dt and h1 is not None and dt.hour < h1: continue
                    if dt and h2 is not None and dt.hour > h2: continue
                    rows.append({"sym": sym, "side": (r.get("side") or "").lower(),
                                 "qty": q, "iv": iv, "repeats": rep,
                                 "regularity": float(r.get("regularity") or 0),
                                 "start": float(st_ts), "end": float(en_ts)})
        except Exception as e:
            self.st_info.config(text="ошибка чтения: " + str(e)); return

        rows.sort(key=lambda r: (r["sym"], r["side"], round(r["qty"], 0), round(r["iv"], 1), r["start"]))
        sessions = []
        cur = None
        for r in rows:
            key = (r["sym"], r["side"], round(r["qty"], 0), round(r["iv"], 1))
            if cur is not None and cur["key"] == key:
                gap = r["start"] - cur["end"]
                thr = max(cur["iv"] * 5.0, 300.0)
                if gap <= thr:
                    cur["end"] = max(cur["end"], r["end"])
                    cur["count"] += 1
                    cur["max_rep"] = max(cur["max_rep"], r["repeats"])
                    cur["reg_sum"] += r["regularity"]
                    continue
            if cur is not None:
                sessions.append(cur)
            cur = {"key": key, "sym": r["sym"], "side": r["side"], "qty": r["qty"],
                   "iv": r["iv"], "start": r["start"], "end": r["end"],
                   "count": 1, "max_rep": r["repeats"], "reg_sum": r["regularity"]}
        if cur is not None:
            sessions.append(cur)

        # фильтр по сессии биржи
        sess_filter = self.st_session.get() if hasattr(self, "st_session") else "все"
        if sess_filter != "все":
            def _in_sess(ts):
                try: h = datetime.fromtimestamp(ts).hour
                except Exception: return True
                if sess_filter == "утро": return h < 10
                if sess_filter == "вечер": return h >= 19
                return 10 <= h < 19
            sessions = [x for x in sessions if _in_sess(x["start"])]

        # сортировка
        sort_opt = self.st_sort.get() if hasattr(self, "st_sort") else "время↓"
        if sort_opt == "время↑":
            sessions.sort(key=lambda x: x["start"])
        elif sort_opt == "тикер":
            sessions.sort(key=lambda x: (x["sym"], x["side"], x["start"]))
        elif sort_opt == "длительность":
            sessions.sort(key=lambda x: (x["end"] - x["start"]), reverse=True)
        else:
            sessions.sort(key=lambda x: x["start"], reverse=True)

        self._stats_sessions = sessions
        for x in sessions[:500]:
            try:
                dt1 = datetime.fromtimestamp(x["start"]).strftime("%d.%m %H:%M")
                dt2 = datetime.fromtimestamp(x["end"]).strftime("%d.%m %H:%M")
            except Exception:
                dt1 = dt2 = "—"
            dur = int(max(0, x["end"] - x["start"]))
            reg_avg = x["reg_sum"] / max(x["count"], 1)
            self.st_tv.insert("", "end", values=(dt1, dt2, x["sym"], x["side"],
                "%g" % x["qty"], "%.1fs" % x["iv"], "%ds" % dur,
                str(x["count"]), str(x["max_rep"]), "%.2f" % reg_avg))

        try:
            self._stats_build_meta(sessions)
        except Exception as e:
            print("stats meta error:", e)

        self.st_info.config(text="%s | сессий: %d (из %d записей)" % (p.name, len(sessions), len(rows)))
        try:
            self._stats_persist_sessions(sessions, self.st_src.get())
        except Exception as e:
            print("stats persist:", e)
        self._stats_hist()

    def _stats_build_meta(self, sessions):
        import statistics as _st
        from collections import Counter as _C
        tv = getattr(self, "st_meta_tv", None)
        if tv is None:
            return
        tv.delete(*tv.get_children())
        if not sessions:
            return
        groups = {}
        for x in sessions:
            key = (x["sym"], x["side"], round(x["iv"], 1))
            g = groups.setdefault(key, {"n": 0, "starts": [], "ends": [],
                                        "qty": _C(), "hits": [], "dur": []})
            g["n"] += 1
            g["starts"].append(x["start"]); g["ends"].append(x["end"])
            g["qty"][round(x["qty"], 0)] += 1
            g["hits"].append(x["count"]); g["dur"].append(max(0, x["end"] - x["start"]))

        def _med_time(ts_list):
            if not ts_list: return "—"
            mins = []
            for ts in ts_list:
                try:
                    d = datetime.fromtimestamp(ts); mins.append(d.hour * 60 + d.minute)
                except Exception:
                    pass
            if not mins: return "—"
            m = int(_st.median(mins))
            return "%02d:%02d" % (m // 60, m % 60)

        out = []
        for (sym, side, iv), g in groups.items():
            tq = g["qty"].most_common(1)[0][0] if g["qty"] else 0
            th = _st.median(g["hits"]) if g["hits"] else 0
            td = _st.median(g["dur"]) / 60.0 if g["dur"] else 0
            out.append((sym, side, "%.1fs" % iv, str(g["n"]),
                        _med_time(g["starts"]), _med_time(g["ends"]),
                        "%g" % tq, "%d" % round(th), "%.1f" % td))
        out.sort(key=lambda r: (-int(r[3]), r[0], r[1]))
        for r in out:
            tv.insert("", "end", values=r)

    def _stats_persist_sessions(self, sessions, source):
        p = DATA / "stats_robots_agg.json"
        try:
            agg = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except Exception:
            agg = {}
        for s in sessions:
            try:
                d = datetime.fromtimestamp(s["start"]).strftime("%Y-%m-%d")
            except Exception:
                continue
            src = agg.setdefault(d, {}).setdefault(source, {})
            key = "%s|%s|%g|%.1f|%d" % (s["sym"], s["side"], s["qty"], s["iv"], int(s["start"]))
            src[key] = {"symbol": s["sym"], "side": s["side"], "qty": s["qty"],
                        "interval": round(s["iv"], 2),
                        "start": datetime.fromtimestamp(s["start"]).isoformat(timespec="seconds"),
                        "end": datetime.fromtimestamp(s["end"]).isoformat(timespec="seconds"),
                        "duration_sec": int(max(0, s["end"] - s["start"])),
                        "hits": s["count"], "max_repeats": s["max_rep"],
                        "regularity": round(s["reg_sum"] / max(s["count"], 1), 3)}
        try:
            p.write_text(json.dumps(agg, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print("stats persist error:", e)

    def _stats_hist(self):
        gran = self.st_gran.get() if hasattr(self, "st_gran") else "hours"
        for cv, source, fname in ((getattr(self, "st_cv", None), "baseline", "robots_history.jsonl"),
                                  (getattr(self, "st_cv2", None), "challenger", "challenger_history.jsonl")):
            if cv is None: continue
            self._draw_hist(cv, source, fname, gran)

    def _draw_hist(self, cv, source, fname, gran):
        cv.delete("all")
        title = "%s (%s)" % (source, {"days": "дни", "hours": "часы", "minutes": "мин"}.get(gran, gran))
        cv.create_text(6, 6, text=title, anchor="nw", fill=MUTED, font=("Consolas", 8))
        p = DATA / fname
        cnt = {}
        if p.exists():
            try:
                with open(p, encoding="utf-8") as fh:
                    for line in fh:
                        try: r = json.loads(line)
                        except Exception: continue
                        ts = r.get("start_ts") or 0
                        if not ts: continue
                        try: dt = datetime.fromtimestamp(float(ts))
                        except Exception: continue
                        if gran == "days": k = dt.strftime("%Y-%m-%d")
                        elif gran == "minutes": k = "%02d:%02d" % (dt.hour, 0 if dt.minute < 30 else 30)
                        else: k = "%02d" % dt.hour
                        cnt[k] = cnt.get(k, 0) + 1
            except Exception:
                pass
        # ключи по сетке
        if gran == "hours":
            keys = ["%02d" % h for h in range(7, 24)]
        elif gran == "minutes":
            keys = ["%02d:%02d" % (h, m) for h in range(7, 24) for m in (0, 30)]
        else:
            keys = sorted(cnt.keys())
        x0, y0, w, h = 12, 26, 396, 74
        cv.create_line(x0, y0 + h, x0 + w, y0 + h, fill=MUTED)
        if not keys:
            cv.create_text(x0 + w // 2, y0 + h // 2, text="нет данных", fill=MUTED, font=("Consolas", 9))
            return
        mx = max([cnt.get(k, 0) for k in keys] + [1])
        bw = max(1.0, w / len(keys))
        for i, k in enumerate(keys):
            v = cnt.get(k, 0)
            if v:
                bh = int(h * v / mx)
                cv.create_rectangle(x0 + i * bw, y0 + h - bh, x0 + (i + 1) * bw - 1, y0 + h,
                                    fill=ACCENT, outline="")
        # подписи начала/середины/конца
        lbls = [(0, keys[0], "w"), (len(keys) // 2, keys[len(keys) // 2], "center"), (len(keys) - 1, keys[-1], "e")]
        for i, txt, anc in lbls:
            cx = x0 + int((i + 0.5) * bw)
            cv.create_text(cx, y0 + h + 10, text=txt, fill=MUTED, font=("Consolas", 7), anchor=anc)


    def _stats_download(self):
        import csv
        if not self._stats_sessions:
            self.st_info.config(text="нечего сохранять — сначала ⟳ Обновить/фильтры"); return
        name = "stats_sessions_%s_%s.csv" % (self.st_src.get(), datetime.now().strftime("%Y-%m-%d_%H%M"))
        out = _downloads_dir() / name
        try:
            with open(out, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(["start", "end", "symbol", "side", "qty", "interval",
                            "duration_sec", "hits", "max_repeats", "regularity"])
                for s in self._stats_sessions:
                    w.writerow([datetime.fromtimestamp(s["start"]).isoformat(timespec="seconds"),
                                datetime.fromtimestamp(s["end"]).isoformat(timespec="seconds"),
                                s["sym"], s["side"], s["qty"], round(s["iv"], 2),
                                int(max(0, s["end"] - s["start"])), s["count"], s["max_rep"],
                                round(s["reg_sum"] / max(s["count"], 1), 3)])
            self.st_info.config(text="сохранено: %s (сессий: %d)" % (name, len(self._stats_sessions)))
        except Exception as e:
            self.st_info.config(text="ошибка сохранения: %s" % e)



    def _svc_selected(self):
        sel = self.svc_tv.selection()
        if not sel:
            return None
        name = sel[0]
        for svc in self.services:
            if svc.name == name:
                return svc
        return None

    def _btn_stop_selected(self):
        svc = self._svc_selected()
        if not svc:
            self._pult_log("выбери службу в таблице")
            return
        if svc.name == "Overlay":
            self._pult_log("Overlay встроен в оболочку — отдельно не останавливается")
            return
        if svc.name == "PbSdk Bridge":
            from tkinter import messagebox
            if not messagebox.askyesno("Мост", "Остановить мост? Торговля/позиции могут пострадать."):
                return
        exes, py = self._scan_processes()
        if svc.stop(exes, py):
            self._pult_log(f"остановлено: {svc.name}")
        else:
            self._pult_log(f"не запущено: {svc.name}")
        self.root.after(800, self._tick_services)

    def _btn_active_toggle(self):
        """Старт/стоп активного источника (мост или T-Bank Stream)."""
        try:
            from connectors.tbank.bridge_controller import get_active_source, start_tbank, stop_tbank
            active = get_active_source()
            exes, py = self._scan_processes()
            if active == "tbank":
                stream = [s for s in self.services if s.name == "T-Bank Stream"][0]
                if stream.pid_in(exes, py) is not None:
                    stop_tbank()
                    self._pult_log("T-Bank Stream: остановлен")
                else:
                    start_tbank()
                    self._pult_log("T-Bank Stream: запущен")
            else:
                bridge = self.services[0]
                if bridge.pid_in(exes, py) is not None:
                    bridge.stop(exes, py)
                    self._pult_log("Мост: остановлен")
                else:
                    bridge.start()
                    self._pult_log("Мост: запущен")
        except Exception as e:
            self._pult_log(f"Ошибка: {e}")
        self.root.after(800, self._tick_services)

    def _btn_start_selected(self):
        svc = self._svc_selected()
        if not svc:
            self._pult_log("выбери службу в таблице")
            return
        if svc.name == "T-Bank Stream":
            try:
                from connectors.tbank.bridge_controller import start_tbank
                start_tbank()
                self._pult_log("T-Bank Stream: запущен")
            except Exception as e:
                self._pult_log(f"ошибка: {e}")
            self.root.after(800, self._tick_services)
            return
        if svc.name == "Challenger" and not _get_challenger_enabled():
            _set_challenger_enabled(True)
        if svc.name == "Overlay":
            self._pult_log("Overlay встроен в оболочку — уже работает")
            return
        exes, py = self._scan_processes()
        if svc.pid_in(exes, py) is not None:
            self._pult_log(f"уже работает: {svc.name}")
            return
        pid = svc.start()
        if pid:
            self._pult_log(f"запущено: {svc.name} (pid {pid})")
        else:
            self._pult_log(f"не удалось запустить: {svc.name}")
        self.root.after(800, self._tick_services)

    def _svc_dblclick(self, event):
        iid = self.svc_tv.identify_row(event.y)
        if not iid:
            return
        self.svc_tv.selection_set(iid)
        vals = self.svc_tv.item(iid, "values") or []
        st_txt = str(vals[1]).lower() if len(vals) > 1 else ""
        if "работает" in st_txt or "running" in st_txt:
            self._btn_stop_selected()
        else:
            self._btn_start_selected()

    def _svc_menu(self, event):
        iid = self.svc_tv.identify_row(event.y)
        if iid:
            self.svc_tv.selection_set(iid)
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="Запустить выбранный", command=self._btn_start_selected)
        m.add_command(label="Остановить выбранный", command=self._btn_stop_selected)
        m.tk_popup(event.x_root, event.y_root)

    def _autostart(self):
        exes, py = self._scan_processes()
        try:
            from connectors.tbank.bridge_controller import get_active_source
            active = get_active_source()
        except Exception:
            active = "bridge"
        for svc in self.services:
            if svc.name == "Overlay":
                continue
            if svc.name == "PbSdk Bridge" and active == "tbank":
                continue
            if svc.name == "T-Bank Stream" and active == "bridge":
                continue
            if svc.name == "Challenger" and not _get_challenger_enabled():
                continue
            if svc.pid_in(exes, py) is None:
                svc.start()
        self.root.after(3000, self._tick_services)

    def _lan_ip(self):
        try:
            _s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                _s.connect(("8.8.8.8", 80)); return _s.getsockname()[0]
            finally:
                _s.close()
        except Exception:
            return "127.0.0.1"

    def _show_qr(self):
        try:
            import segno
        except Exception as e:
            from tkinter import messagebox
            messagebox.showwarning("QR", f"segno не установлен: {e}"); return
        try:
            _s = socket.socket(); _s.settimeout(0.3)
            try:
                _s.connect(("127.0.0.1", 8788)); web_ok = True
            finally:
                _s.close()
        except Exception:
            web_ok = False
        url = "http://%s:8788" % self._lan_ip()
        top = tk.Toplevel(self.root); top.title("QR для телефона"); top.configure(bg=BG)
        top.attributes("-topmost", True)
        qr = segno.make(url, error="m")
        rows = [list(r) for r in qr.matrix]
        n = len(rows); border = 4; size = n + 2 * border
        cell = max(4, 380 // size); canvas_px = size * cell
        cv = tk.Canvas(top, width=canvas_px, height=canvas_px, bg="white", highlightthickness=0)
        cv.pack(padx=16, pady=(16, 8))
        for y, row in enumerate(rows):
            for x, bit in enumerate(row):
                if bit:
                    x0 = (x + border) * cell; y0 = (y + border) * cell
                    cv.create_rectangle(x0, y0, x0 + cell, y0 + cell, fill="black", outline="")
        tk.Label(top, text=url, bg=BG, fg=FG, font=("Consolas", 14, "bold")).pack()
        st = "веб-сервер: работает" if web_ok else "веб-сервер: не запущен (вкладка «Веб» → ▶ Запустить)"
        tk.Label(top, text=st, bg=BG, fg=(GREEN if web_ok else YELLOW), font=FONT).pack(pady=(2, 2))
        tk.Label(top, text="1) Телефон в той же Wi-Fi  2) Открой браузер  3) Наведи камеру на QR",
                 bg=BG, fg=MUTED, font=FONT).pack(pady=(0, 8))
        def _copy():
            try:
                self.root.clipboard_clear(); self.root.clipboard_append(url)
            except Exception:
                pass
        tk.Button(top, text="Скопировать адрес", command=_copy, bg=BG3, fg=FG,
                  relief="flat", font=FONT).pack(pady=(0, 12))

    def _tab_robots(self):
        from tools import paper_engine as pe
        f = ttk.Frame(self.nb)
        top = tk.Frame(f, bg=BG); top.pack(fill="x", padx=6, pady=(6, 2))
        tk.Button(top, text="➕ Создать робота", command=self._robots_create,
                  bg="#254e2b", fg="white", relief="flat", font=FONT).pack(side="left", padx=2)
        tk.Button(top, text="▶ Запустить", command=self._robots_start,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left", padx=2)
        tk.Button(top, text="⏹ Остановить", command=self._robots_stop,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left", padx=2)
        tk.Button(top, text="⇄ Перевернуть (BUY/SELL)", command=self._robots_toggle,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left", padx=2)
        tk.Button(top, text="⚙ Параметры", command=self._robots_settings,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="left", padx=2)
        tk.Button(top, text="⟳", command=self._robots_refresh,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="right", padx=2)

        self.robots_info = tk.Label(f, text="—", bg=BG, fg=MUTED, font=FONT_MONO, anchor="w")
        self.robots_info.pack(fill="x", padx=6, pady=(2, 2))

        cols = ("id", "name", "strategy", "ticker", "account", "side", "status")
        self.robots_tv = ttk.Treeview(f, columns=cols, show="headings")
        for c, ttl, w in [("id", "ID", 110), ("name", "Имя", 160), ("strategy", "Стратегия", 100),
                          ("ticker", "Тикер", 70), ("account", "Счёт", 80),
                          ("side", "Сторона", 70), ("status", "Статус", 130)]:
            self.robots_tv.heading(c, text=ttl)
            self.robots_tv.column(c, width=w, anchor="center" if c != "name" else "w")
        self.robots_tv.tag_configure("running", foreground=GREEN)
        self.robots_tv.tag_configure("stopped", foreground=MUTED)
        self.robots_tv.tag_configure("blocked", foreground=RED)
        self.robots_tv.tag_configure("side_buy", foreground=GREEN)
        self.robots_tv.tag_configure("side_sell", foreground=RED)
        self.robots_tv.pack(fill="both", expand=True, padx=6, pady=(0, 4))
        self._robots_refresh()
        try:
            self.root.after(3000, self._robots_autorefresh)
        except Exception:
            pass
        return f

    def _robots_refresh(self):
        from tools import paper_engine as pe
        try:
            tv = getattr(self, "robots_tv", None)
            if tv is None:
                return
            tv.delete(*tv.get_children())
            robots = pe.list_robots()
            n_run = n_stop = n_block = 0
            for r in robots:
                st = r.get("status", "stopped")
                if st == "running":
                    n_run += 1
                elif st.startswith("blocked"):
                    n_block += 1
                else:
                    n_stop += 1
                tag = "blocked" if st.startswith("blocked") else ("running" if st == "running" else "stopped")
                tv.insert("", "end", iid=r["id"], tags=(tag,), values=(
                    r.get("id"), r.get("name"), r.get("strategy"),
                    r.get("ticker"), r.get("account_id"),
                    r.get("side", "buy"), st))
            self.robots_info.config(
                text="роботов: %d | работает: %d | остановлено: %d | заблокировано: %d" %
                     (len(robots), n_run, n_stop, n_block))
        except Exception as e:
            print("[robots] refresh error:", e)

    def _robots_autorefresh(self):
        try:
            if hasattr(self, "tab_robots") and self.nb.index("current") == self.nb.index(self.tab_robots):
                self._robots_refresh()
        except Exception:
            pass
        self.root.after(3000, self._robots_autorefresh)

    def _robots_selected_id(self):
        tv = getattr(self, "robots_tv", None)
        if tv is None:
            return None
        sel = tv.selection()
        return sel[0] if sel else None

    def _robots_create(self):
        from tools import paper_engine as pe
        from tkinter import simpledialog
        name = simpledialog.askstring("Новый робот", "Имя робота:", parent=self.root)
        if not name:
            return
        ticker = simpledialog.askstring("Новый робот", "Тикер (например SBER):", parent=self.root)
        if not ticker:
            return
        rid, err = pe.create_robot(name, "robot_enter", ticker.strip().upper(), "acc_main")
        if err:
            from tkinter import messagebox
            messagebox.showwarning("Роботы", f"Не удалось создать робота.\nПричина: {err}\n\nВарианты решения:\n1. Проверьте статус и лимит просадки счёта во вкладке «Торговля».\n2. Проверьте правильность тикера в справочнике инструментов.\n3. Уменьшите рабочий объём или освободите капитал.")
        self._robots_refresh()

    def _robots_start(self):
        from tools import paper_engine as pe
        rid = self._robots_selected_id()
        if not rid:
            self.robots_info.config(text="выбери робота в таблице")
            return
        ok, err = pe.start_robot(rid)
        if not ok:
            self.robots_info.config(text=f"не запущен: {err}")
        self._robots_refresh()

    def _robots_stop(self):
        from tools import paper_engine as pe
        rid = self._robots_selected_id()
        if not rid:
            self.robots_info.config(text="выбери робота в таблице")
            return
        pe.stop_robot(rid)
        self._robots_refresh()

    def _robots_toggle(self):
        from tools import paper_engine as pe
        rid = self._robots_selected_id()
        if not rid:
            self.robots_info.config(text="выбери робота в таблице")
            return
        ok, res = pe.toggle_robot_side(rid)
        if not ok:
            self.robots_info.config(text=f"переворот: {res}")
        else:
            self.robots_info.config(text=f"сторона: {res}")
        self._robots_refresh()

    def _robots_settings(self):
        from tools import paper_engine as pe
        rid = self._robots_selected_id()
        if not rid:
            self.robots_info.config(text="выбери робота в таблице")
            return
        r = pe.get_robot(rid)
        if not r:
            return
        import json as _j
        top = tk.Toplevel(self.root); top.title("Параметры робота"); top.configure(bg=BG)
        top.attributes("-topmost", True)
        txt = _j.dumps(r, ensure_ascii=False, indent=2)
        tk.Label(top, text=r.get("name", rid), bg=BG, fg=FG, font=FONT_B).pack(anchor="w", padx=10, pady=(8, 2))
        tb = tk.Text(top, width=80, height=20, bg=BG2, fg=FG, relief="flat", font=("Consolas", 9))
        tb.insert("1.0", txt); tb.config(state="disabled"); tb.pack(padx=10, pady=4)
        tk.Button(top, text="Закрыть", command=top.destroy, bg=BG3, fg=FG,
                  relief="flat", font=FONT).pack(pady=(2, 8))

    def _tab_stub(self, name, text):
        f = ttk.Frame(self.nb)
        tk.Label(f, text=text, bg=BG, fg=MUTED, font=FONT).pack(pady=40)
        return f

    def _tab_instruction(self):
        f = ttk.Frame(self.nb)
        bar = tk.Frame(f, bg=BG)
        bar.pack(fill="x", padx=6, pady=(6, 2))
        tk.Button(bar, text="⟳ Обновить", command=self._reload_instruction,
                  bg=BG3, fg=FG, relief="flat", font=FONT).pack(side="right")
        self.instr_text = scrolledtext.ScrolledText(
            f, wrap="word", bg=BG2, fg=FG, insertbackground=FG,
            font=FONT, relief="flat", borderwidth=0)
        self.instr_text.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self._reload_instruction()
        return f

    def _reload_instruction(self):
        try:
            txt = INSTRUCTION.read_text(encoding="utf-8")
        except Exception as e:
            txt = f"Не удалось прочитать {INSTRUCTION.name}: {e}"
        self.instr_text.config(state="normal")
        self.instr_text.delete("1.0", "end")
        self.instr_text.insert("1.0", txt)
        self.instr_text.config(state="disabled")

    def _start_tray(self):
        try:
            import pystray
            from pystray import Menu, MenuItem
        except Exception as e:
            print("tray: pystray not available:", e)
            return
        img = _make_icon_image()
        menu = Menu(
            MenuItem("Показать", lambda: self.root.after(0, self._show)),
            MenuItem("Выход", lambda: self.root.after(0, self._quit)),
        )
        self._tray = pystray.Icon("pribluda", img,
                                  "Приблуда — панель управления", menu)
        threading.Thread(target=self._tray.run, daemon=True).start()

    def _show(self):
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(200, lambda: self.root.attributes("-topmost", False))
        except Exception:
            pass

    def _on_close(self):
        self.root.withdraw()

    def _quit(self):
        # 0) flush history & equity snapshots
        try:
            self._flush_arb_5min()
            self._flush_funding_daily()
            from tools import paper_engine as _pe
            for _a in (_pe.load_settings().get("accounts") or []):
                _pe.append_equity_snapshot(_a.get("id"))
        except Exception:
            pass
        # 1) веб-процесс
        try:
            wp = getattr(self, "web_process", None)
            if wp is not None:
                try: wp.terminate()
                except Exception: pass
                self.web_process = None
        except Exception:
            pass
        # 2) стрим T-Банка
        try:
            from connectors.tbank.bridge_controller import stop_tbank
            stop_tbank()
        except Exception:
            pass
        # 3) все сервисы (мост, aggregator, bot, snapshot, challenger) — кроме самого shell
        try:
            exes, py = self._scan_processes()
            for svc in self.services:
                if svc.name == "Overlay":
                    continue
                try:
                    svc.stop(exes, py)
                except Exception:
                    pass
        except Exception:
            pass
        # 4) lock-файл
        try:
            (DATA / "shell.lock").unlink(missing_ok=True)
        except Exception:
            pass
        # 5) трей + окно
        try:
            if self._tray is not None:
                self._tray.stop()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass
        os._exit(0)

    def _hotkey_tick(self):
        try:
            u = ctypes.windll.user32
            down = bool(u.GetAsyncKeyState(0x78) & 0x8000)
            if down and not self._f9_prev:
                self._toggle_window()
            self._f9_prev = down
        except Exception:
            pass
        self.root.after(80, self._hotkey_tick)

    def _toggle_window(self):
        try:
            if self.root.state() in ("withdrawn", "iconic"):
                self._show()
            else:
                self.root.withdraw()
        except Exception:
            pass

    def _tick_status(self):
        try:
            self.status.config(text="Обновлено: " +
                                    datetime.now().strftime("%H:%M:%S") +
                                    " | F9 — показать/скрыть окно | крестик — в трей")
        except Exception:
            pass
        self.root.after(2000, self._tick_status)

    def run(self):
        if hasattr(self, "_btn_funding_update"):
            self.root.after(2000, self._btn_funding_update)
        self.root.mainloop()


if __name__ == "__main__":
    App().run()