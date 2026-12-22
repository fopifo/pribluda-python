"""
connectors/tbank/stream_client.py - T-Bank Invest trade stream.
Writes to data/tbank_trades_*.jsonl (SEPARATE from bridge pbsdk_trades).
Bridge format: symbol, side, qty, price, timestamp_ms.
Reconnects on error. Reads allowed tickers from core/ticker_settings.
All venues: shares, futures, bonds, currencies.
"""
import asyncio
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent.parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from t_tech.invest import (
    AsyncClient,
    MarketDataRequest,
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


def get_allowed_tickers() -> set:
    settings = load_settings()
    return {t.upper() for t in settings.keys()}


async def fetch_instruments(client, allowed: set) -> dict:
    ticker_to_figi = {}

    async def fetch_shares():
        try:
            resp = await client.instruments.shares()
            return {s.ticker.upper(): s.figi for s in resp.instruments if s.ticker.upper() in allowed}
        except Exception as e:
            _log.warning("fetch shares: %s", e)
            return {}

    async def fetch_futures():
        try:
            resp = await client.instruments.futures()
            return {f.ticker.upper(): f.figi for f in resp.instruments if f.ticker.upper() in allowed}
        except Exception as e:
            _log.warning("fetch futures: %s", e)
            return {}

    async def fetch_bonds():
        try:
            resp = await client.instruments.bonds()
            return {b.ticker.upper(): b.figi for b in resp.instruments if b.ticker.upper() in allowed}
        except Exception as e:
            _log.warning("fetch bonds: %s", e)
            return {}

    async def fetch_currencies():
        try:
            resp = await client.instruments.currencies()
            return {c.ticker.upper(): c.figi for c in resp.instruments if c.ticker.upper() in allowed}
        except Exception as e:
            _log.warning("fetch currencies: %s", e)
            return {}

    results = await asyncio.gather(
        fetch_shares(), fetch_futures(), fetch_bonds(), fetch_currencies(),
        return_exceptions=True,
    )
    for res in results:
        if isinstance(res, dict):
            ticker_to_figi.update(res)
    return ticker_to_figi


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
                _log.info("subscribed to %d tickers", len(ticker_to_figi))
                figi_to_ticker = {f: t for t, f in ticker_to_figi.items()}

                today = datetime.now(MSK).strftime("%Y-%m-%d")
                path = DATA_DIR / f"tbank_trades_{today}.jsonl"
                DATA_DIR.mkdir(exist_ok=True)
                fh = open(path, "a", encoding="utf-8")
                try:
                    instruments = [TradeInstrument(instrument_id=f) for f in ticker_to_figi.values()]

                    async def req_gen():
                        yield MarketDataRequest(
                            subscribe_trades_request=SubscribeTradesRequest(
                                subscription_action=SubscriptionAction.SUBSCRIPTION_ACTION_SUBSCRIBE,
                                instruments=instruments,
                            )
                        )
                        while True:
                            await asyncio.sleep(1)

                    async for resp in client.market_data_stream.market_data_stream(req_gen()):
                        if resp.trade:
                            trade = resp.trade
                            ticker = figi_to_ticker.get(trade.figi)
                            if not ticker:
                                continue
                            price = trade.price.units + trade.price.nano * 1e-9
                            side = "buy" if trade.direction == TradeDirection.TRADE_DIRECTION_BUY else "sell"
                            record = {
                                "symbol": ticker,
                                "side": side,
                                "qty": trade.quantity,
                                "price": price,
                                "timestamp": int(trade.time.timestamp() * 1000),
                            }
                            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                            fh.flush()
                finally:
                    fh.close()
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
    print(f"Starting T-Bank stream: {len(allowed)} tickers -> tbank_trades_*.jsonl")
    asyncio.run(stream_trades(token, allowed))


if __name__ == "__main__":
    main()