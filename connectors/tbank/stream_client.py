"""
connectors/tbank/stream_client.py вЂ” T-Bank Invest API trade stream.
Writes to data/pbsdk_trades_*.jsonl in bridge format (symbol, side, qty, price, timestamp_ms).
Reconnects on error. Reads allowed tickers from core/ticker_settings.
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
    """Load allowed tickers from core/ticker_settings (same as backend)."""
    settings = load_settings()
    return {t.upper() for t in settings.keys()}


async def stream_trades(token: str, allowed: set):
    """Subscribe to trade stream and write to pbsdk_trades_*.jsonl."""
    if not token or not token.startswith("t."):
        _log.error("Invalid token")
        return

    _log.info(f"Connecting to T-Bank (allowed={len(allowed)} tickers)")

    while True:
        try:
            async with AsyncClient(token) as client:
                # Get ticker в†’ figi mapping
                shares_resp = await client.instruments.shares()
                ticker_to_figi = {}
                for s in shares_resp.instruments:
                    if (
                        s.class_code == "TQBR"
                        and s.currency == "rub"
                        and s.ticker.upper() in allowed
                    ):
                        ticker_to_figi[s.ticker.upper()] = s.figi

                if not ticker_to_figi:
                    _log.error("No tickers found in allowed list")
                    await asyncio.sleep(10)
                    continue

                _log.info(f"Subscribed to {len(ticker_to_figi)} tickers")

                # Open today's file
                today = datetime.now(MSK).strftime("%Y-%m-%d")
                path = DATA_DIR / f"pbsdk_trades_{today}.jsonl"
                DATA_DIR.mkdir(exist_ok=True)
                fh = open(path, "a", encoding="utf-8")

                try:
                    instruments = [
                        TradeInstrument(instrument_id=figi)
                        for figi in ticker_to_figi.values()
                    ]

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
                            ticker = None
                            for t, f in ticker_to_figi.items():
                                if f == trade.figi:
                                    ticker = t
                                    break
                            if not ticker:
                                continue

                            price = trade.price.units + trade.price.nano * 1e-9
                            side = (
                                "buy"
                                if trade.direction == TradeDirection.TRADE_DIRECTION_BUY
                                else "sell"
                            )
                            qty = trade.quantity
                            timestamp = int(trade.time.timestamp() * 1000)

                            record = {
                                "symbol": ticker,
                                "side": side,
                                "qty": qty,
                                "price": price,
                                "timestamp": timestamp,
                            }
                            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                            fh.flush()

                finally:
                    fh.close()

        except Exception as e:
            _log.error(f"Stream error: {e}")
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

    print(f"Starting T-Bank stream: {len(allowed)} tickers")
    asyncio.run(stream_trades(token, allowed))


if __name__ == "__main__":
    main()
