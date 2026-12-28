# -*- coding: utf-8 -*-
"""
connectors/tbank/stream_client.py - T-Bank Invest trade + orderbook stream.
Поддерживает маппинг фьючерсов (ED-3.27 <-> EDH7) через data/futures_families.json.
"""
import asyncio
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent.parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from t_tech.invest import (
    AsyncClient,
    MarketDataRequest,
    OrderBookInstrument,
    SubscribeOrderBookRequest,
    SubscribeTradesRequest,
    SubscriptionAction,
    TradeDirection,
    TradeInstrument,
)

from connectors.tbank.token_loader import load_token
from core.ticker_settings import load_settings

MSK = ZoneInfo("Europe/Moscow")
DATA_DIR = BASE / "data"
OUTPUT_DIR = BASE / "output"

_log = logging.getLogger("tbank_stream")
if not _log.handlers:
    OUTPUT_DIR.mkdir(exist_ok=True)
    _handler = logging.FileHandler(OUTPUT_DIR / "tbank.log", encoding="utf-8")
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"))
    _log.addHandler(_handler)
    _log.setLevel(logging.INFO)

def _futures_alias_map():
    """Возвращает (short_to_secid, secid_to_short) из data/futures_families.json."""
    s2m, m2s = {}, {}
    fp = DATA_DIR / "futures_families.json"
    if fp.exists():
        try:
            fams = json.loads(fp.read_text(encoding="utf-8")).get("families") or {}
            for fam in fams.values():
                for c in fam.get("contracts") or []:
                    tk = (c.get("ticker") or "").upper()
                    sec = (c.get("moex_secid") or "").upper()
                    if tk and sec:
                        s2m[tk] = sec
                        m2s[sec] = tk
        except Exception:
            pass
    return s2m, m2s

def get_allowed_tickers() -> set:
    settings = load_settings()
    return {t.upper() for t in settings.keys()}

def get_book_tickers(allowed: set) -> set:
    want = {"ED-3.27", "ED-6.27", "MTLR", "MTLRP", "SBER", "CNYRUBF"}
    for fn in ("trading_settings.json", "spread_pairs.json"):
        fp = DATA_DIR / fn
        if not fp.exists():
            continue
        try:
            j = json.loads(fp.read_text(encoding="utf-8"))
            for r in j.get("robots") or ():
                if r.get("ticker"):
                    want.add(str(r["ticker"]).upper())
            for p in j.get("pairs") or ():
                for k in ("leg_a", "leg_b"):
                    if p.get(k):
                        want.add(str(p[k]).upper())
        except Exception:
            pass
    return want & allowed

async def fetch_instruments(client, allowed: set) -> dict:
    s2m, m2s = _futures_alias_map()
    secids_wanted = {s2m[t] for t in allowed if t in s2m}
    all_wanted = allowed | secids_wanted
    ticker_to_figi = {}

    async def fetch_group(coro):
        try:
            resp = await coro
            out = {}
            for x in resp.instruments:
                tk = x.ticker.upper()
                if tk in all_wanted:
                    canonical = m2s.get(tk, tk)
                    if canonical in allowed:
                        out[canonical] = x.figi
            return out
        except Exception as e:
            _log.warning("fetch instruments: %s", e)
            return {}

    results = await asyncio.gather(
        fetch_group(client.instruments.shares()),
        fetch_group(client.instruments.futures()),
        fetch_group(client.instruments.bonds()),
        fetch_group(client.instruments.currencies()),
        return_exceptions=True,
    )
    for res in results:
        if isinstance(res, dict):
            ticker_to_figi.update(res)
    return ticker_to_figi

def _q_float(q):
    return q.units + q.nano * 1e-9

async def stream_trades(token: str, allowed: set):
    if not token or not token.startswith("t."):
        _log.error("invalid token")
        return
    _log.info("connecting to T-Bank (allowed=%d)", len(allowed))

    while True:
        try:
            async with AsyncClient(token) as client:
                ticker_to_figi = await fetch_instruments(client, allowed)
                if not ticker_to_figi:
                    _log.error("no tickers matched")
                    await asyncio.sleep(10)
                    continue
                book_tickers = get_book_tickers(set(ticker_to_figi.keys()))
                _log.info("subscribed trades=%d, orderbook=%d (%s)", len(ticker_to_figi), len(book_tickers), sorted(book_tickers))
                figi_to_ticker = {f: t for t, f in ticker_to_figi.items()}

                today = datetime.now(MSK).strftime("%Y-%m-%d")
                DATA_DIR.mkdir(exist_ok=True)
                fh_tr = open(DATA_DIR / f"tbank_trades_{today}.jsonl", "a", encoding="utf-8")
                fh_ob = open(DATA_DIR / f"tbank_orderbook_{today}.jsonl", "a", encoding="utf-8")
                last_ob_ts = {}
                try:
                    t_insts = [TradeInstrument(instrument_id=f) for f in ticker_to_figi.values()]
                    b_insts = [OrderBookInstrument(instrument_id=ticker_to_figi[t], depth=10) for t in book_tickers if t in ticker_to_figi]

                    async def req_gen():
                        yield MarketDataRequest(
                            subscribe_trades_request=SubscribeTradesRequest(
                                subscription_action=SubscriptionAction.SUBSCRIPTION_ACTION_SUBSCRIBE,
                                instruments=t_insts,
                            )
                        )
                        if b_insts:
                            yield MarketDataRequest(
                                subscribe_order_book_request=SubscribeOrderBookRequest(
                                    subscription_action=SubscriptionAction.SUBSCRIPTION_ACTION_SUBSCRIBE,
                                    instruments=b_insts,
                                )
                            )
                        cur_watch = None
                        while True:
                            await asyncio.sleep(0.25)
                            wfp = DATA_DIR / "dom_watch.json"
                            if wfp.exists():
                                try:
                                    wt = (json.loads(wfp.read_text(encoding="utf-8")).get("symbol") or "").upper()
                                    if wt and wt != cur_watch and wt in ticker_to_figi and wt not in book_tickers:
                                        cur_watch = wt
                                        yield MarketDataRequest(
                                            subscribe_order_book_request=SubscribeOrderBookRequest(
                                                subscription_action=SubscriptionAction.SUBSCRIPTION_ACTION_SUBSCRIBE,
                                                instruments=[OrderBookInstrument(instrument_id=ticker_to_figi[wt], depth=10)],
                                            )
                                        )
                                except Exception:
                                    pass

                    async for resp in client.market_data_stream.market_data_stream(req_gen()):
                        if resp.trade:
                            tr = resp.trade
                            ticker = figi_to_ticker.get(tr.figi)
                            if ticker:
                                side = "buy" if tr.direction == TradeDirection.TRADE_DIRECTION_BUY else "sell"
                                rec = {
                                    "symbol": ticker, "side": side, "qty": tr.quantity,
                                    "price": _q_float(tr.price),
                                    "timestamp": int(tr.time.timestamp() * 1000),
                                }
                                fh_tr.write(json.dumps(rec, ensure_ascii=False) + "\n")
                                fh_tr.flush()
                        elif resp.orderbook:
                            ob = resp.orderbook
                            ticker = figi_to_ticker.get(ob.figi)
                            now_m = time.monotonic()
                            if ticker and (now_m - last_ob_ts.get(ticker, 0.0)) >= 0.4:
                                last_ob_ts[ticker] = now_m
                                bids = [[_q_float(x.price), int(x.quantity)] for x in ob.bids[:10]]
                                asks = [[_q_float(x.price), int(x.quantity)] for x in ob.asks[:10]]
                                if bids and asks:
                                    rec = {
                                        "symbol": ticker,
                                        "timestamp": int(ob.time.timestamp() * 1000),
                                        "best_bid": bids[0][0], "best_ask": asks[0][0],
                                        "bids": bids, "asks": asks,
                                    }
                                    fh_ob.write(json.dumps(rec, ensure_ascii=False) + "\n")
                                    fh_ob.flush()
                finally:
                    fh_tr.close()
                    fh_ob.close()
        except Exception as e:
            _log.error("stream error: %s", e)
            await asyncio.sleep(5)

def main():
    token = load_token()
    if not token:
        print("Error: token not found in .env (TBANK_TOKEN_READONLY)")
        sys.exit(1)
    allowed = get_allowed_tickers()
    if not allowed:
        print("Error: no allowed tickers in core/ticker_settings")
        sys.exit(1)
    print(f"Starting T-Bank stream: trades={len(allowed)}, book={len(get_book_tickers(allowed))}")
    asyncio.run(stream_trades(token, allowed))

if __name__ == "__main__":
    main()
