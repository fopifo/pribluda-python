# -*- coding: utf-8 -*-
"""
tools/cleanup_old.py — безопасная очистка старых сырых данных.
По умолчанию — только просмотр. Удаление — с --do или через delete_old().
"""
import argparse
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"

ALLOW_PATTERNS = [
    "pbsdk_trades_*.jsonl",
    "tbank_trades_*.jsonl",
    "orderbook_*.jsonl",
    "tbank_orderbook_*.jsonl",
    "events_*.jsonl",
]

PROTECT_NAMES = {
    "robots_history.jsonl", "challenger_history.jsonl", "challenger_matches.jsonl",
    "arb_history.jsonl", "funding_history.jsonl", "stats_robots_agg.json",
    "bridge_state.json", "entities_live.json", "entities_live_interval.json",
    "overlay_layout.json", "trade_commands.jsonl", "spoof_live.jsonl",
    "reader_state.json", "detector_settings.json", "ticker_settings.json",
    "arb_pairs.json", "spring_settings.json",
    "futures_families.json", "instruments_spec.json",
    "commissions_stocks.json",
    "commissions_futures.json",
    "commissions_meta.json",
    "trading_settings.json", "spread_pairs.json",
}
PROTECT_PREFIX = ("positions_", "funding_", "entities_", "stats_", "history_")

_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _is_protected(name: str) -> bool:
    return name in PROTECT_NAMES or name.startswith(PROTECT_PREFIX)


def _file_date(name: str):
    m = _DATE_RE.search(name)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y-%m-%d").date()
    except ValueError:
        return None


def scan_old(days: int = 2):
    days = max(1, int(days))
    cutoff = datetime.now().date() - timedelta(days=days)
    files = []
    for pat in ALLOW_PATTERNS:
        for p in DATA.glob(pat):
            if not p.is_file():
                continue
            if _is_protected(p.name):
                continue
            d = _file_date(p.name)
            if d is None or d >= cutoff:
                continue
            try:
                sz = p.stat().st_size
            except OSError:
                sz = 0
            files.append((p.name, sz, d.isoformat()))
    files.sort(key=lambda x: (x[2], x[0]))
    return {"files": files, "total_size": sum(f[1] for f in files), "total_count": len(files)}


def delete_old(days: int = 2, names=None):
    res = scan_old(days)
    allowed = {f[0] for f in res["files"]}
    targets = [f for f in res["files"] if names is None or f[0] in names]
    targets = [f for f in targets if f[0] in allowed]
    deleted, freed = [], 0
    for name, sz, _ in targets:
        p = DATA / name
        if not p.exists() or _is_protected(p.name):
            continue
        try:
            p.unlink()
            deleted.append(name)
            freed += sz
        except OSError:
            pass
    return {"deleted": deleted, "freed": freed, "count": len(deleted)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--do", action="store_true")
    args = ap.parse_args()
    res = scan_old(args.days)
    print(f"Файлов старше {args.days} дн.: {res['total_count']}, "
          f"{res['total_size'] / 1024 / 1024:.1f} МБ")
    for name, sz, d in res["files"]:
        print(f"  {name}  {sz / 1024 / 1024:.2f} МБ  ({d})")
    if args.do:
        d = delete_old(args.days)
        print(f"Удалено: {d['count']}, освобождено {d['freed'] / 1024 / 1024:.1f} МБ")


if __name__ == "__main__":
    main()


CONFIG_BACKUP_PATTERNS = ("*.bak", "*.bak_*", "*.bak-*", "*_bak_*", "*.bak.*")


def scan_config_backups():
    files, seen = [], set()
    for pat in CONFIG_BACKUP_PATTERNS:
        for f in BASE.glob(pat):
            if not f.is_file() or f.name in seen:
                continue
            seen.add(f.name)
            try:
                sz = f.stat().st_size
                mt = datetime.fromtimestamp(f.stat().st_mtime).date().isoformat()
            except OSError:
                sz, mt = 0, "—"
            files.append((f.name, sz, mt))
    files.sort(key=lambda x: x[0])
    return {"files": files, "total_size": sum(x[1] for x in files), "total_count": len(files)}


def delete_config_backups(names=None):
    res = scan_config_backups()
    deleted, freed = [], 0
    for name, sz, _ in res["files"]:
        if names is not None and name not in names:
            continue
        f = BASE / name
        if not f.exists():
            continue
        try:
            f.unlink(); deleted.append(name); freed += sz
        except OSError:
            pass
    return {"deleted": deleted, "freed": freed, "count": len(deleted)}

