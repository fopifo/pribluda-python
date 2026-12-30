import ast, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTR = ROOT / "ИНСТРУКЦИЯ.md"
README = ROOT / "README.md"
STRUCT = ROOT / "СТРУКТУРА.md"
REQS = ROOT / "requirements.txt"

IMPORT_MAP = {
    "dotenv": "python-dotenv>=1.0", "requests": "requests>=2.31",
    "matplotlib": "matplotlib>=3.8", "aiohttp": "aiohttp>=3.9",
    "loguru": "loguru>=0.7", "pystray": "pystray>=0.19.5",
    "PIL": "pillow>=10.0", "psutil": "psutil>=5.9",
    "t_tech": "tinkoff-investments>=0.2.0b59", "segno": "segno>=1.6.1",
}

def sync_all():
    if INSTR.exists():
        lines = [ln for ln in INSTR.read_text(encoding="utf-8").splitlines() if ln.strip()]
        head = ["# Торговый комплекс и терминал (Мосбиржа)", "", "Ветка `clean-no-ethalon`. Запуск в один клик: `start_all.bat`.", ""]
        README.write_text("\n".join(head + lines) + "\n", encoding="utf-8")

    pkgs = set(IMPORT_MAP.values())
    for p in list(ROOT.glob("tools/*.py")) + list(ROOT.glob("connectors/**/*.py")):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for n in ast.walk(tree):
                mod = (n.names[0].name if isinstance(n, ast.Import) else (n.module or "")).split(".")[0]
                if mod in IMPORT_MAP:
                    pkgs.add(IMPORT_MAP[mod])
        except Exception:
            pass
    REQS.write_text("\n".join(sorted(pkgs)) + "\n", encoding="utf-8")

    s_lines = ["# Структура проекта (автообновление)", ""]
    for folder in ("tools", "connectors", "bridge_src", "core", "detectors"):
        d = ROOT / folder
        if d.exists():
            files = sorted(f.name for f in d.rglob("*") if f.is_file() and "__pycache__" not in str(f))
            s_lines.append(f"## `{folder}/` ({len(files)} файлов)")
            s_lines.extend(f"- `{fn}`" for fn in files[:40])
            s_lines.append("")
    STRUCT.write_text("\n".join(s_lines), encoding="utf-8")
    print("ok: README.md, СТРУКТУРА.md и requirements.txt синхронизированы")

if __name__ == "__main__":
    sync_all()
    if "--commit" in sys.argv:
        subprocess.run(["git", "add", "README.md", "СТРУКТУРА.md", "requirements.txt"], cwd=ROOT)
        r = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT)
        if r.returncode != 0:
            subprocess.run(["git", "commit", "-m", "автосинхронизация документации и зависимостей"], cwd=ROOT)
