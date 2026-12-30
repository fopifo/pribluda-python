import shutil
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SAMPLE = ROOT / "data_sample"
ENV_FILE = ROOT / ".env"
ENV_EX = ROOT / ".env.example"

def init_data():
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "paper").mkdir(parents=True, exist_ok=True)
    if SAMPLE.exists():
        for src in SAMPLE.glob("*.json"):
            dst = DATA / src.name
            if not dst.exists():
                shutil.copy2(src, dst)

def ask_env_wizard():
    if ENV_FILE.exists():
        return
    base_txt = ENV_EX.read_text(encoding="utf-8") if ENV_EX.exists() else "TBANK_TOKEN_READONLY=\n"
    win = tk.Tk()
    win.title("Первый запуск — Настройка доступа")
    win.geometry("580x270")
    win.resizable(False, False)
    tk.Label(win, text="Обнаружен первый запуск программы на этом компьютере.\nФайл настроек .env ещё не создан.", font=("Segoe UI", 10, "bold"), justify="left").pack(padx=16, pady=(12, 6), anchor="w")
    tk.Label(win, text="Выберите вариант запуска:\n1. Введите токен чтения Т-Инвестиций (TBANK_TOKEN_READONLY) для живых котировок.\n2. Или запустите без токена, чтобы просто посмотреть интерфейс и графики.", justify="left").pack(padx=16, pady=4, anchor="w")
    ent = tk.Entry(win, width=68)
    ent.pack(padx=16, pady=8)

    def save_and_go(with_token=True):
        tok = ent.get().strip() if with_token else ""
        lines = []
        for ln in base_txt.splitlines():
            lines.append(f"TBANK_TOKEN_READONLY={tok}" if ln.startswith("TBANK_TOKEN_READONLY=") else ln)
        ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        win.destroy()

    bf = tk.Frame(win)
    bf.pack(pady=10)
    tk.Button(bf, text="Сохранить токен и запустить", width=26, command=lambda: save_and_go(True)).pack(side="left", padx=6)
    tk.Button(bf, text="Запустить без токена (обзор)", width=26, command=lambda: save_and_go(False)).pack(side="left", padx=6)
    win.mainloop()

if __name__ == "__main__":
    init_data()
    ask_env_wizard()
