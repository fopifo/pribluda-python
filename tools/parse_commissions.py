# -*- coding: utf-8 -*-
"""
tools/parse_commissions.py — парсит сырой текст комиссий (ММВБ MOEX бот)
в data/commissions_stocks.json и data/commissions_futures.json.
"""
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
OUT = BASE / "output"

STOCK_RE = re.compile(r"^([A-Za-z0-9.\-]+)\s*-\s*([0-9]+(?:[.,][0-9]+)?)\s*-\s*([0-9]+(?:[.,][0-9]+)?)\s*-\s*([0-9]+(?:[.,][0-9]+)?)")
FUT_RE = re.compile(r"^([A-Za-z0-9.\-]+)\s*:\s*([0-9]+(?:[.,][0-9]+)?)\s*-\s*([0-9]+(?:[.,][0-9]+)?)\s*-\s*([0-9]+(?:[.,][0-9]+)?)")

SKIP_PREFIXES = ("[", "Акция", "Тикер", "Комиссия", "Фондовые", "Товарные", "Валютные", "Индексы", "Название")


def _num(s):
    return float(s.replace(",", "."))


def parse_stocks(text):
    data = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or any(line.startswith(p) for p in SKIP_PREFIXES):
            continue
        m = STOCK_RE.match(line)
        if not m:
            continue
        t = m.group(1)
        try:
            comm = _num(m.group(2))
            pts = _num(m.group(3))
            price = _num(m.group(4))
        except ValueError:
            continue
        data[t] = {"taker": comm, "maker": comm, "points": pts, "price": price}
    return data


def parse_futures(text):
    data = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or any(line.startswith(p) for p in SKIP_PREFIXES):
            continue
        m = FUT_RE.match(line)
        if not m:
            continue
        t = m.group(1)
        try:
            comm = _num(m.group(2))
            pts = _num(m.group(3))
            price = _num(m.group(4))
        except ValueError:
            continue
        data[t] = {"taker": comm, "points": pts, "price": price}
    return data


def main():
    src_s = OUT / "commissions_raw_stocks.txt"
    src_f = OUT / "commissions_raw_futures.txt"

    if src_s.exists():
        data = parse_stocks(src_s.read_text(encoding="utf-8"))
        (DATA / "commissions_stocks.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"stocks: {len(data)} тикеров -> data/commissions_stocks.json")
    else:
        print(f"нет файла {src_s}")

    if src_f.exists():
        data = parse_futures(src_f.read_text(encoding="utf-8"))
        (DATA / "commissions_futures.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"futures: {len(data)} тикеров -> data/commissions_futures.json")
    else:
        print(f"нет файла {src_f}")


if __name__ == "__main__":
    main()