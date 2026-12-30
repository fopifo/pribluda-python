import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTR = ROOT / "ИНСТРУКЦИЯ.md"
README = ROOT / "README.md"
REQS = ROOT / "requirements.txt"

CORE_PKGS = [
    "requests>=2.31",
    "python-dotenv>=1.0",
    "matplotlib>=3.8",
    "aiohttp>=3.9",
    "loguru>=0.7",
    "pystray>=0.19.5",
    "pillow>=10.0",
    "psutil>=5.9",
    "tinkoff-investments>=0.2.0b59",
    "pytest>=8.0",
]


def sync_readme():
    if not INSTR.exists():
        print("ошибка: файл ИНСТРУКЦИЯ.md не найден")
        return
    text = INSTR.read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    header = [
        "# Торговый комплекс и терминал (Мосбиржа)",
        "",
        "Лёгкий терминал бумажной и реальной торговли на Python (ветка `clean-no-ethalon`, без тяжёлых зависимостей).",
        "",
        "## Быстрый запуск",
        "1. Установите зависимости: `pip install -r requirements.txt`",
        "2. Создайте файл `.env` с токеном Т-Банка или данными подключения к мосту.",
        "3. Запустите оболочку: `python tools/shell.py`",
        "",
        "## Актуальная архитектура и журнал обновлений",
        "*(Автоматически синхронизировано из `ИНСТРУКЦИЯ.md`)*",
        "",
    ]
    README.write_text("\n".join(header + lines) + "\n", encoding="utf-8")
    print(f"ok: README.md обновлён ({len(lines)} строк)")


def sync_requirements():
    existing = []
    if REQS.exists():
        raw = REQS.read_text(encoding="utf-8")
        raw = re.sub(r"([0-9])([a-zA-Z])", r"\1\n\2", raw)
        for line in raw.splitlines():
            s = line.strip()
            if s and not s.startswith("#") and not s.lower().startswith("pyside6"):
                existing.append(s)
    merged = list(dict.fromkeys(CORE_PKGS + existing))
    REQS.write_text("\n".join(merged) + "\n", encoding="utf-8")
    print(f"ok: requirements.txt обновлён ({len(merged)} пакетов)")


if __name__ == "__main__":
    sync_readme()
    sync_requirements()
