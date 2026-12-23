# -*- coding: utf-8 -*-
"""
tools/reader.py — единый читатель ленты (пока только trades).
Читает data/pbsdk_trades_YYYY-MM-DD.jsonl (tail), пишет нормализованные
события в data/events_YYYY-MM-DD.jsonl и состояние в data/reader_state.json.
Старые файлы не меняет.

Проверка без моста:
  python tools/reader.py --file data/pbsdk_trades_2026-12-11.jsonl --once --max-lines 5000 --out output/events_test.jsonl
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
SETTINGS_FILE = BASE / "detector_settings.json"
MSK = ZoneInfo("Europe/Moscow")


def _get_active_source():
    if not SETTINGS_FILE.exists():
        return "bridge"
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8")).get("active_source", "bridge")
    except Exception:
        return "bridge"


def today_str():
    return datetime.now(MSK).strftime("%Y-%m-%d")


def now_ms():
    return int(time.time() * 1000)


def parse_trade(line):
    try:
        d = json.loads(line)
    except Exception:
        return None
    sym = d.get("symbol")
    side = (d.get("side") or "").lower()
    if not sym or side not in ("buy", "sell"):
        return None
    try:
        qty = float(d.get("qty") or 0)
        price = float(d.get("price") or 0)
        ts = int(d.get("timestamp") or 0)
    except (TypeError, ValueError):
        return None
    if qty <= 0 or ts <= 0:
        return None
    return {"type": "trade", "symbol": sym, "side": side,
            "qty": qty, "price": price, "ts": ts}


def write_state(path, state):
    tmp = str(path) + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=None, help="specific trades jsonl")
    ap.add_argument("--out", default=None, help="specific events jsonl")
    ap.add_argument("--once", action="store_true", help="process file then exit")
    ap.add_argument("--max-lines", type=int, default=0)
    ap.add_argument("--from-start", action="store_true", help="live: read from start")
    args = ap.parse_args()

    src_path = Path(args.file) if args.file else None
    out_path = None
    if src_path:
        if args.out:
            out_path = Path(args.out)
        else:
            tag = src_path.stem.replace("pbsdk_trades_", "")
            out_path = DATA / f"events_{tag}.jsonl"
        if not src_path.exists():
            print(f"[reader] file not found: {src_path}")
            return 2

    state_path = DATA / "reader_state.json"
    state = {"updated_ms": 0, "source": "", "offset": 0,
             "events": 0, "last_ts": 0, "error": ""}

    fh = None
    out_fh = None
    processed = 0
    last_state_write = 0.0

    try:
        if src_path:
            fh = open(src_path, "r", encoding="utf-8", errors="ignore")
            if not args.from_start and not args.once:
                fh.seek(0, 2)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_fh = open(out_path, "a", encoding="utf-8")
            state["source"] = str(src_path)
        else:
            print("[reader] live mode: waiting for today's pbsdk_trades file...")
    except Exception as e:
        print(f"[reader] init error: {e}")
        return 1

    try:
        while True:
            try:
                if not src_path and fh is None:
                    source = _get_active_source()
                    prefix = "tbank_trades" if source == "tbank" else "pbsdk_trades"
                    p = DATA / f"{prefix}_{today_str()}.jsonl"
                    if p.exists():
                        fh = open(p, "r", encoding="utf-8", errors="ignore")
                        if not args.from_start:
                            fh.seek(0, 2)
                        out_path = DATA / f"events_{today_str()}.jsonl"
                        out_fh = open(out_path, "a", encoding="utf-8")
                        state["source"] = str(p)
                        print(f"[reader] opened {p.name} (source={source})")

                if fh is None:
                    time.sleep(0.5)
                    continue


                    # Check if source changed
                    if not src_path:
                        new_source = _get_active_source()
                        new_prefix = "tbank_trades" if new_source == "tbank" else "pbsdk_trades"
                        new_p = DATA / f"{new_prefix}_{today_str()}.jsonl"
                        if str(new_p) != state["source"]:
                            print(f"[reader] source changed to {new_source}, reopening...")
                            fh.close()
                            out_fh.close()
                            fh = None
                            out_fh = None
                            state["source"] = ""
                            continue
                while True:
                    line = fh.readline()
                    if not line:
                        break
                    ev = parse_trade(line)
                    if ev:
                        out_fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
                        state["events"] += 1
                        state["last_ts"] = ev["ts"]
                        processed += 1
                    if args.max_lines and processed >= args.max_lines:
                        break

                try:
                    state["offset"] = fh.tell()
                except Exception:
                    pass
                state["updated_ms"] = now_ms()
                if time.time() - last_state_write > 1.0:
                    write_state(state_path, state)
                    last_state_write = time.time()

                if args.once or (args.max_lines and processed >= args.max_lines):
                    break
                time.sleep(0.2)
            except KeyboardInterrupt:
                break
            except Exception as e:
                state["error"] = f"{type(e).__name__}: {e}"
                write_state(state_path, state)
                print(f"[reader] error: {e}")
                time.sleep(1)
                if args.once:
                    break
    finally:
        try:
            if out_fh:
                out_fh.flush()
                out_fh.close()
        except Exception:
            pass
        try:
            if fh:
                fh.close()
        except Exception:
            pass
        write_state(state_path, state)

    print(f"[reader] done, events={state['events']}, processed={processed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())