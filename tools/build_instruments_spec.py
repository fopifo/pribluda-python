# -*- coding: utf-8 -*-
import json
import ssl
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
OUT = DATA / "instruments_spec.json"
MSK = ZoneInfo("Europe/Moscow")
SSL_CTX = ssl._create_unverified_context()

def _iss_root():
    src = (BASE / "tools" / "build_futures_families.py").read_text(encoding="utf-8")
    part = src.split("ISS_URL")[1].split("https://")[1]
    return "https://" + part.split("/engines/")[0]

ROOT = _iss_root()
URL_STOCK = ROOT + "/engines/stock/markets/shares/boards/TQBR/securities.json?iss.only=securities&securities.columns=SECID,LOTSIZE,MINSTEP,PREVPRICE"
URL_FUT = ROOT + "/engines/futures/markets/forts/securities.json?iss.only=securities&securities.columns=SECID,SHORTNAME,ASSETCODE,MINSTEP,STEPPRICE,INITIALMARGIN,LASTSETTLEPRICE,LASTTRADEDATE"

def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20, context=SSL_CTX) as resp:
        d = json.loads(resp.read().decode("utf-8"))
    sec = (d or {}).get("securities") or {}
    cols = sec.get("columns") or []
    rows = sec.get("data") or []
    return {c: i for i, c in enumerate(cols)}, rows

def _f(val, default=0.0):
    try:
        return float(val) if val is not None else default
    except (TypeError, ValueError):
        return default

def main():
    print("ISS root:", ROOT)
    specs = {}
    idx, rows = _fetch(URL_STOCK)
    for r in rows:
        secid = (r[idx["SECID"]] or "").upper()
        if not secid:
            continue
        lot = max(1, int(_f(r[idx["LOTSIZE"]], 1)))
        mstep = _f(r[idx["MINSTEP"]], 0.01) or 0.01
        specs[secid] = {
            "kind": "stock",
            "lot_size": lot,
            "min_step": mstep,
            "step_price": round(mstep * lot, 6),
            "rub_per_point": float(lot),
            "initial_margin": 0.0,
            "ref_price": _f(r[idx["PREVPRICE"]], 0.0),
        }

    idx, rows = _fetch(URL_FUT)
    for r in rows:
        ticker = (r[idx["SHORTNAME"]] or r[idx["SECID"]] or "").upper()
        if not ticker:
            continue
        mstep = _f(r[idx["MINSTEP"]], 0.01) or 0.01
        sprice = _f(r[idx["STEPPRICE"]], 0.0)
        rub_pt = round(sprice / mstep, 4) if (sprice > 0 and mstep > 0) else 1.0
        specs[ticker] = {
            "kind": "futures",
            "moex_secid": r[idx["SECID"]],
            "family": r[idx["ASSETCODE"]] or ticker.split("-", 1)[0],
            "lot_size": 1,
            "min_step": mstep,
            "step_price": sprice,
            "rub_per_point": rub_pt,
            "initial_margin": _f(r[idx["INITIALMARGIN"]], 0.0),
            "ref_price": _f(r[idx["LASTSETTLEPRICE"]], 0.0),
            "last_trade_date": r[idx["LASTTRADEDATE"]],
        }

    OUT.write_text(json.dumps({
        "updated_at": datetime.now(MSK).isoformat(timespec="seconds"),
        "instruments": specs,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("instruments saved:", len(specs), "->", OUT)
    for k in ("SBER", "MTLR", "MTLRP", "ED-3.27", "ED-6.27", "Si-3.27", "CNYRUBF"):
        if k in specs:
            print(k, "->", specs[k])

if __name__ == "__main__":
    main()
