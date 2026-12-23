# -*- coding: utf-8 -*-
"""
tools/funding_scraper.py - парсер ежедневного фандинга по вечным фьючерсам MOEX.

Механика фандинга MOEX:
  положительный фандинг -> платят ПОКУПАТЕЛИ (лонг), получают ПРОДАВЦЫ (шорт).
  Итог по позиции: funding = -pos * lot * swap_rate.

Алгоритм:
1. Список вечников + лоты из ISS securities.json.
2. SWAPRATE для всех вечников одним запросом (chunks по 50).
3. Позиции из bridge_state.json -> расчёт итога.
4. Сохранение в data/funding_YYYY-MM-DD.json.

Использование:
    python tools/funding_scraper.py              # за сегодня
    python tools/funding_scraper.py 2026-11-17   # за конкретную дату
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    import requests
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
except ImportError:
    print("[!] нет requests - выполни: pip install requests")
    sys.exit(1)

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
MSK = ZoneInfo("Europe/Moscow")

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
}


def get_perpetual_futures_with_lots():
    url = "https://iss.moex.com/iss/engines/futures/markets/forts/securities.json"
    try:
        r = requests.get(url, headers=HEADERS, verify=False, timeout=15)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        print(f"[!] Ошибка ISS API: {e}")
        return {}

    sec_block = data.get("securities", {})
    cols = sec_block.get("columns", [])
    rows = sec_block.get("data", [])

    if "SECID" not in cols or "LOTVOLUME" not in cols:
        print(f"[!] В ответе ISS нет нужных колонок. Доступные: {cols}")
        return {}

    i_secid = cols.index("SECID")
    i_lot = cols.index("LOTVOLUME")

    out = {}
    for row in rows:
        if len(row) <= max(i_secid, i_lot):
            continue
        secid = str(row[i_secid] or "")
        if not secid.endswith("F"):
            continue
        lot = row[i_lot]
        try:
            lot = int(lot) if lot is not None else None
        except Exception:
            lot = None
        out[secid] = lot

    print(f"  Всего фьючерсов на ISS: {len(rows)}, вечных (на 'F'): {len(out)}")
    return out


def get_swap_rates(tickers):
    if not tickers:
        return {}
    chunk_size = 50
    all_rates = {}
    for i in range(0, len(tickers), chunk_size):
        chunk = tickers[i:i+chunk_size]
        tickers_str = ",".join(chunk)
        url = f"https://iss.moex.com/iss/engines/futures/markets/forts/securities.json?securities={tickers_str}&iss.meta=off&iss.only=marketdata&marketdata.columns=SECID,SWAPRATE"
        try:
            r = requests.get(url, headers=HEADERS, verify=False, timeout=15)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            print(f"[!] Ошибка SWAPRATE для chunk {i}: {e}")
            continue
        md = data.get("marketdata", {})
        cols = md.get("columns", [])
        rows = md.get("data", [])
        if "SECID" not in cols or "SWAPRATE" not in cols:
            continue
        i_secid = cols.index("SECID")
        i_swap = cols.index("SWAPRATE")
        for row in rows:
            if len(row) <= max(i_secid, i_swap):
                continue
            secid = str(row[i_secid] or "")
            swap = row[i_swap]
            try:
                swap = float(swap) if swap is not None else None
            except Exception:
                swap = None
            all_rates[secid] = swap
    return all_rates


def load_bridge_positions():
    p = DATA / "bridge_state.json"
    if not p.exists():
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            state = json.load(f)
        syms = state.get("symbols", {})
        return {s: i.get("position", 0) for s, i in syms.items() if i.get("position", 0) != 0}
    except Exception:
        return {}


def main():
    today = datetime.now(MSK).date().isoformat()
    date_arg = sys.argv[1] if len(sys.argv) > 1 else today
    DATA.mkdir(exist_ok=True)

    print("=" * 70)
    print(" ПАРСЕР ФАНДИНГА ВЕЧНЫХ ФЬЮЧЕРСОВ MOEX (ISS SWAPRATE)")
    print("=" * 70)
    print(f"Дата: {date_arg}\n")

    print("[1/3] Получаю список вечных фьючерсов + лоты из ISS API...")
    lots = get_perpetual_futures_with_lots()
    if not lots:
        print("[!] Список вечных фьючерсов пуст.")
        sys.exit(1)

    tickers = sorted(lots.keys())
    print(f"\n[2/3] Получаю SWAPRATE для {len(tickers)} вечников...")
    swap_rates = get_swap_rates(tickers)
    print(f"  Получено SWAPRATE: {len(swap_rates)} из {len(tickers)}")

    print("\n[3/3] Считаем фандинг по позициям...")
    positions = load_bridge_positions()

    results = {}
    for ticker in tickers:
        lot = lots.get(ticker)
        swap = swap_rates.get(ticker)
        results[ticker] = {
            "lot": lot,
            "swap_rate": swap,
            "funding_per_contract": (swap * lot) if (swap is not None and lot) else None,
        }

    my_positions = {}
    total_funding = 0.0
    for ticker, pos in positions.items():
        if ticker not in results:
            continue
        v = results[ticker]
        lot = v.get("lot") or 0
        swap = v.get("swap_rate")
        if swap is None or lot == 0:
            continue
        funding = -pos * lot * swap
        my_positions[ticker] = {
            "position": pos,
            "lot": lot,
            "funding_per_unit": swap,
            "funding_per_contract": swap * lot,
            "total_funding": funding,
        }
        total_funding += funding

    out_file = DATA / f"funding_{date_arg}.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump({
            "funding": results,
            "my_positions": my_positions,
            "note": "SWAPRATE из ISS; позиция из bridge_state.json (текущая)"
        }, f, ensure_ascii=False, indent=2)

    print()
    print("=" * 70)
    print(f" РЕЗУЛЬТАТЫ ({len(results)} тикеров)")
    print("=" * 70)
    print(f"{'TICKER':<12} {'ЛОТ':>6} {'SWAPRATE':>12} {'ФАНД/КОНТРАКТ':>14}")
    print("-" * 48)
    rows = sorted(results.items(),
                  key=lambda kv: (kv[1]["swap_rate"] is None, -(kv[1]["swap_rate"] or 0)))
    for ticker, v in rows:
        lot = v["lot"] or 0
        swap = v["swap_rate"]
        fpc = v["funding_per_contract"]
        swap_s = f"{swap:+.5f}" if swap is not None else "—"
        fpc_s = f"{fpc:+.2f}" if fpc is not None else "—"
        print(f"{ticker:<12} {lot:>6} {swap_s:>12} {fpc_s:>14}")

    if my_positions:
        print()
        print("=" * 70)
        print(f" МОИ ПОЗИЦИИ ПО ФАНДИНГУ ({len(my_positions)} тикеров)")
        print("=" * 70)
        print(f"{'TICKER':<12} {'ПОЗИЦИЯ':>10} {'ФАНД/КОНТРАКТ':>14} {'ИТОГО':>12}")
        print("-" * 52)
        for ticker in sorted(my_positions.keys()):
            mp = my_positions[ticker]
            sign = "+" if mp["total_funding"] >= 0 else "-"
            print(f"{ticker:<12} {mp['position']:>+10.0f} {mp['funding_per_contract']:>+14.2f} "
                  f"{sign} {abs(mp['total_funding']):>10.2f}")
        print("-" * 52)
        print(f"{'ИТОГО:':<40} {total_funding:>+11.2f}")
    else:
        print()
        print("[!] Открытых позиций по вечным фьючерсам нет.")

    print()
    print(f"[OK] Сохранено: {out_file}")


if __name__ == "__main__":
    main()
