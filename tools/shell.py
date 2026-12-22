# -*- coding: utf-8 -*-
"""
tools/shell.py — оболочка «Приблуда — панель управления».
Этап A1: каркас окна, вкладки, «Инструкция», трей, F9.
"""
import json
import os
import sys
import threading
import ctypes
import tkinter as tk
from tkinter import ttk, scrolledtext
from pathlib import Path
from datetime import datetime

BASE = Path(__file__).resolve().parent.parent
OUTPUT = BASE / "output"
INSTRUCTION = BASE / "ИНСТРУКЦИЯ.md"

# перехват stdout/stderr для pythonw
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

FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")
FONT_MONO = ("Consolas", 10)


def load_env():
    """Прочитать .env в os.environ (utf-8-sig, иначе cp1251)."""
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
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        os.environ[k] = v


def _make_icon_image():
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (64, 64), BG)
    d = ImageDraw.Draw(img)
    d.ellipse((6, 6, 58, 58), fill=BG3, outline=ACCENT, width=3)
    d.text((22, 20), "П", fill=GREEN)
    return img


class App:
    def __init__(self):
        load_env()
        self.root = tk.Tk()
        self.root.title("Приблуда — панель управления")
        self.root.geometry("1180x640")
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._f9_prev = False
        self._tray = None

        self._style()
        self._build()

        self._start_tray()
        self.root.after(80, self._hotkey_tick)
        self.root.after(1000, self._tick_status)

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

    def _build(self):
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=6, pady=(6, 4))

        self.tab_pult = self._tab_stub("Пульт",
                                       "Этап A2: кнопки управления и дашборд сервисов.")
        self.tab_radar = self._tab_stub("Радар",
                                        "Этап A3: таблица роботов (покупки/продажи).")
        self.tab_overlay = self._tab_stub("Оверлей",
                                          "Этап A5: управление полосками (сами полоски плавают поверх).")
        self.tab_web = self._tab_stub("Веб",
                                      "Этап A4: сервер, адреса, QR, кнопки браузеров.")
        self.tab_instr = self._tab_instruction()

        self.nb.add(self.tab_pult, text="Пульт")
        self.nb.add(self.tab_radar, text="Радар")
        self.nb.add(self.tab_overlay, text="Оверлей")
        self.nb.add(self.tab_web, text="Веб")
        self.nb.add(self.tab_instr, text="Инструкция")

        self.status = tk.Label(self.root, text="Готово", bg=BG2, fg=MUTED,
                               font=("Consolas", 9), anchor="w", padx=6)
        self.status.pack(side="bottom", fill="x")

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

    # -------- трей --------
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
        self._tray = pystray.Icon("pribluda", img, "Приблуда — панель управления", menu)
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
        # крестик — в трей
        self.root.withdraw()

    def _quit(self):
        try:
            if self._tray is not None:
                self._tray.stop()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

    # -------- F9 / статус --------
    def _hotkey_tick(self):
        try:
            u = ctypes.windll.user32
            down = bool(u.GetAsyncKeyState(0x78) & 0x8000)  # F9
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
            self.status.config(text="Обновлено: " + datetime.now().strftime("%H:%M:%S") +
                                    " | F9 — показать/скрыть окно | крестик — в трей")
        except Exception:
            pass
        self.root.after(1000, self._tick_status)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().run()