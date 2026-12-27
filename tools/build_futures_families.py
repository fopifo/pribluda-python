# -*- coding: utf-8 -*-
"""
tools/build_futures_families.py — строит data/futures_families.json
из ISS (все фьючерсы, SHORTNAME = T-Invest тикер, ASSETCODE = семейство,
LASTTRADEDATE) + комиссии из data/commissions_futures.json.
"""
import json
import ssl
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
OUT = DATA / "futures_families.json"
COMM = DATA / "commissions_futures.json"
MSK = ZoneInfo("Europe/Moscow")
SSL_CTX = ssl._create_unverified_context()
ISS_URL = ("https://iss.moex.com/iss/engines/futures/markets/forts/securities.json"
           "?iss.only=securities&securities.columns=SECID,SHORTNAME,ASSETCODE,LASTTRADEDATE,LOTVOLUME")
PERPETUAL_DATE = "2100-01-01"


def fetch_iss():
    req = urllib.request.Request(ISS_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20, context=SSL_CTX) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    sec = (data or {}).get("securities") or {}
    cols = sec.get("columns") or []
    rows = sec.get("data") or []
    idx = {c: i for i, c in enumerate(cols)}
    out = []
    for r in rows:
        try:
            out.append({
                "secid": r[idx["SECID"]],
                "ticker": r[idx["SHORTNAME"]] or r[idx["SECID"]],
                "asset": r[idx.get("ASSETCODE", -1)] if "ASSETCODE" in idx else None,
                "ltd": r[idx["LASTTRADEDATE"]] if "LASTTRADEDATE" in idx else None,
                "lot": r[idx["LOTVOLUME"]] if "LOTVOLUME" in idx else None,
            })
        except (KeyError, IndexError):
            continue
    return out


def _month(ticker):
    if "-" not in ticker:
        return None
    try:
        return int(ticker.split("-", 1)[1].split(".", 1)[0])
    except (ValueError, IndexError):
        return None


def _date(s):
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None


def main():
    rows = fetch_iss()
    comm = json.loads(COMM.read_text(encoding="utf-8")) if COMM.exists() else {}
    today = datetime.now(MSK).date()
    fams = {}
    for r in rows:
        t = r["ticker"]
        ltd = r["ltd"]
        if ltd == PERPETUAL_DATE or (ltd and _date(ltd) is None):
            ftype = "perpetual"
            fam = t
        else:
            fam = (r["asset"] or t.split("-", 1)[0])
        fams.setdefault(fam, []).append(r)

    result = {}
    for fam, items in sorted(fams.items()):
        contracts = []
        for r in items:
            d = _date(r["ltd"])
            contracts.append({
                "ticker": r["ticker"],
                "moex_secid": r["secid"],
                "last_trade_date": d.isoformat() if d else None,
            })
        contracts.sort(key=lambda c: (c["last_trade_date"] or "9999-12-31"))
        months = {m for m in (_month(c["ticker"]) for c in contracts) if m is not None}
        if all(c["last_trade_date"] in (None, PERPETUAL_DATE) for c in contracts) and not months:
            ftype = "perpetual"
        elif months and months <= {3, 6, 9, 12}:
            ftype = "quarterly"
        else:
            ftype = "monthly"
        cur = nxt = None
        if ftype != "perpetual":
            for i, c in enumerate(contracts):
                d = _date(c["last_trade_date"])
                if d and d >= today:
                    cur = c
                    if i + 1 < len(contracts):
                        nxt = contracts[i + 1]
                    break
        else:
            cur = contracts[0] if contracts else None
        status = "ok"
        if ftype != "perpetual":
            if cur is None:
                status = "expired"
            else:
                d = _date(cur["last_trade_date"])
                if d == today:
                    status = "expiring_today"
                elif nxt is None:
                    status = "no_next"
        # комиссия: по текущему тикеру из commissions_futures, иначе по семейству (если есть)
        ckey = cur["ticker"] if cur else None
        cfee = None
        if ckey and ckey in comm:
            cfee = comm[ckey].get("taker")
        if cfee is None:
            for k, v in comm.items():
                if k.startswith(fam + "-"):
                    cfee = v.get("taker")
                    break
        result[fam] = {
            "type": ftype,
            "contracts": contracts,
            "current": cur["ticker"] if cur else None,
            "next": nxt["ticker"] if nxt else None,
            "roll_before_days": 0,
            "status": status,
            "commission_taker": cfee,
        }

    OUT.write_text(json.dumps(
        {"updated_at": datetime.now(MSK).isoformat(timespec="seconds"),
         "families": result}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("семейств: %d, контрактов: %d -> %s" % (len(result), sum(len(v["contracts"]) for v in result.values()), OUT))
    for f in ("ED", "Si", "NG", "CNYRUBF", "AMDF"):
        if f in result:
            r = result[f]
            print("%s: %s cur=%s next=%s status=%s" % (f, r["type"], r["current"], r["next"], r["status"]))


if __name__ == "__main__":
    main()