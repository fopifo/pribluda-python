# -*- coding: utf-8 -*-
import json, os, time, statistics, signal, sys

def handle_signal(signum, frame):
    print("Остановлено.")
    sys.exit(0)

signal.signal(signal.SIGINT, handle_signal)
signal.signal(signal.SIGTERM, handle_signal)
from collections import deque
from datetime import datetime

ROOT = r"C:\Users\Public\MI_CODES\Qwen_coder"
DATA = os.path.join(ROOT, "data")
SETTINGS_FILE = os.path.join(ROOT, "detector_settings.json")

# --- Настройки ---
MIN_N = 8                # Мин. сделок для активации
LOT_TOLERANCE = 1        # Допуск по лоту (±1)
TIME_JITTER = 1.5        # Допуск по времени (сек)
GRACE_PERIOD = 5.0       # Время до перехода в ожидание (сек)
MAX_WAIT_TIME = 300.0    # Макс. время ожидания цены (сек)
REFRESH = 0.5            # Частота записи файла (сек)
MAX_ROWS = 150           # Сколько отдавать в Радар

def now_ms(): return int(time.time() * 1000)
def _get_active_source():
    if not os.path.exists(SETTINGS_FILE):
        return "bridge"
    try:
        return json.loads(open(SETTINGS_FILE, encoding="utf-8").read()).get("active_source", "bridge")
    except Exception:
        return "bridge"


def today(): return time.strftime("%Y-%m-%d")

class Bot:
    def __init__(self, bot_id, symbol, side, qty, interval, last_time, price):
        self.id = bot_id
        self.symbol = symbol
        self.side = side
        self.qty = qty
        self.interval = interval
        self.last_time = last_time
        self.count = 1
        self.start_time = last_time
        self.p_first = price if price > 0 else None
        self.p_min = price if price > 0 else 0.0
        self.p_max = price if price > 0 else 0.0
        
        self.min_qty = qty
        self.max_qty = qty
        
        self.recent_times = [last_time]
        self.prices = [price] if price > 0 else []
        
        self.waiting_price = False
        self.debt_lots = 0

    def update(self, qty, last_time, price):
        elapsed = last_time - self.last_time
        if elapsed > 0 and elapsed <= self.interval * 1.6:
            self.interval = (self.interval * 0.75) + (elapsed * 0.25)
        
        self.last_time = last_time
        self.count += 1
        
        if qty < self.min_qty: self.min_qty = qty
        if qty > self.max_qty: self.max_qty = qty
        
        if price > 0:
            self.prices.append(price)
            if len(self.prices) > 100: self.prices.pop(0)
            if getattr(self, "p_first", None) is None:
                self.p_first = price
            if getattr(self, "p_min", 0.0) <= 0 or price < self.p_min:
                self.p_min = price
            if price > getattr(self, "p_max", 0.0):
                self.p_max = price
            
        self.recent_times.append(last_time)
        if len(self.recent_times) > 8: self.recent_times.pop(0)
        
        self.waiting_price = False
        self.debt_lots = 0

    def get_ms_str(self):
        if len(self.recent_times) < 3:
            return "—"
        
        intervals = [self.recent_times[i] - self.recent_times[i-1] for i in range(1, len(self.recent_times))]
        if not intervals: return "—"
        
        med_iv = statistics.median(intervals)
        parts = []
        for dt in intervals[-3:]:
            diff = dt - med_iv
            if med_iv > 0 and abs(diff) > med_iv * 0.45:
                parts.append("skip")
            else:
                diff_ms = int(round(diff * 1000.0))
                parts.append(f"{diff_ms:+d}" if diff_ms != 0 else "0")
        return " ".join(parts)

    def to_dict(self):
        last_p = self.prices[-1] if self.prices else 0.0
        p_min = min(self.prices) if self.prices else last_p
        p_max = max(self.prices) if self.prices else last_p
        
        return {
            "bot_id": self.id,
            "symbol": self.symbol,
            "side": self.side,
            "qty": self.qty,
            "min_qty": self.min_qty,
            "max_qty": self.max_qty,
            "interval": round(self.interval, 2),
            "count": self.count,
            "last_time": self.last_time,
            "last_price": last_p,
            "min_price": p_min,
            "max_price": p_max,
            "waiting_price": self.waiting_price,
            "debt_lots": self.debt_lots,
            "ms_str": self.get_ms_str()
        }

class Aggregator:
    def __init__(self):
        self.active_bots = {}
        self.history = {}
        self.pending_trades = {}
        self.last_prices = {}
        self.file_offset = 0

    def _write_bot_history(self, bot):
        if getattr(bot, "_history_written", False):
            return
        bot._history_written = True
        try:
            qv = sorted(set(int(round(x)) for x in (bot.min_qty, bot.max_qty)))
            rec = {
                "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                "symbol": bot.symbol,
                "side": bot.side,
                "qty_variants": qv,
                "interval_avg": round(float(bot.interval), 3),
                "repeats": int(bot.count),
                "start_ts": float(bot.last_time - (bot.count - 1) * bot.interval),
                "end_ts": float(bot.last_time),
                "regularity": 1.0,
                "jitter_ms": None,
                "price_first": getattr(bot, "p_first", None),
                "price_last": bot.prices[-1] if bot.prices else None,
                "detector": "aggregator",
            }
            with open(os.path.join(DATA, "robots_history.jsonl"), "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception as e:
            print("[aggregator] history write error:", e)

    def process_trade(self, tr):
        symbol = tr.get("symbol")
        side = tr.get("side")
        qty = float(tr.get("qty", 0))
        price = float(tr.get("price", 0))
        ts = tr.get("timestamp", now_ms()) / 1000.0

        if not symbol or qty <= 0: return

        self.last_prices[symbol] = price

        prev = self.pending_trades.get(symbol)
        if prev is not None:
            diff_ms = (ts - prev["time"]) * 1000
            if prev["side"] == side and diff_ms <= 60:
                prev["qty"] += qty
                prev["time"] = ts
                prev["price"] = price
                return
            else:
                self._process_bot_logic(symbol, prev["time"], prev["qty"], prev["side"], prev["price"])
                
        self.pending_trades[symbol] = {"time": ts, "qty": qty, "side": side, "price": price}

    def _process_bot_logic(self, symbol, ts, qty, side, price):
        if symbol not in self.history:
            self.history[symbol] = deque(maxlen=5000)

        matched_bot = None
        best_diff = 9999.0

        for bot in list(self.active_bots.values()):
            if bot.symbol != symbol or bot.side != side: continue
            
            elapsed = ts - bot.last_time
            is_sleeping = bot.waiting_price
            
            if is_sleeping:
                if elapsed > MAX_WAIT_TIME:
                    self._write_bot_history(bot)
                    del self.active_bots[bot.id]
                    continue
                if qty >= bot.qty - LOT_TOLERANCE:
                    matched_bot = bot
                    break
                continue

            if elapsed > bot.interval + GRACE_PERIOD:
                cur_p = self.last_prices.get(symbol, price)
                out_of_range = (side == "buy" and cur_p > bot.prices[-1]) or (side == "sell" and cur_p < bot.prices[-1])
                if out_of_range and elapsed <= MAX_WAIT_TIME:
                    bot.waiting_price = True
                    missed = max(1, int(elapsed // bot.interval))
                    bot.debt_lots = missed * bot.qty
                    continue
                
                self._write_bot_history(bot)
                
                del self.active_bots[bot.id]
                continue

            max_allowed_diff = min(TIME_JITTER, max(0.35, bot.interval * 0.15))
            time_diff = abs(elapsed - bot.interval)
            
            if abs(qty - bot.qty) <= LOT_TOLERANCE and time_diff <= max_allowed_diff:
                if time_diff < best_diff:
                    best_diff = time_diff
                    matched_bot = bot

        if matched_bot:
            matched_bot.update(qty, ts, price)
            self.history[symbol].append((ts, qty, side, price))
            return

        self.history[symbol].append((ts, qty, side, price))
        
        cutoff = ts - 300.0
        recent = [x for x in self.history[symbol] if x[0] >= cutoff and x[2] == side and abs(x[1] - qty) <= LOT_TOLERANCE]

        if len(recent) >= MIN_N:
            times = [x[0] for x in recent]
            intervals = [times[i] - times[i-1] for i in range(1, len(times))]
            avg_interval = sum(intervals) / len(intervals)
            
            if avg_interval >= 0.5:
                strict_jitter = min(TIME_JITTER, max(0.4, avg_interval * 0.15))
                is_rhythmic = all(abs(iv - avg_interval) <= strict_jitter for iv in intervals)

                if is_rhythmic:
                    is_clone = False
                    for bot in self.active_bots.values():
                        if bot.symbol == symbol and bot.side == side and abs(qty - bot.qty) <= LOT_TOLERANCE:
                            for mult in (2, 3, 4):
                                if abs(bot.interval - avg_interval * mult) <= TIME_JITTER * mult:
                                    is_clone = True
                                    break
                    if is_clone: return

                    bot_id = f"{symbol}_{side}_{int(ts)}"
                    new_bot = Bot(bot_id, symbol, side, round(sum(x[1] for x in recent)/len(recent)), avg_interval, ts, price)
                    new_bot.count = len(recent)
                    new_bot.min_qty = min(x[1] for x in recent)
                    new_bot.max_qty = max(x[1] for x in recent)
                    self.active_bots[bot_id] = new_bot

    def flush_pending(self):
        now = time.time()
        for sym in list(self.pending_trades.keys()):
            if now - self.pending_trades[sym]["time"] > 0.1:
                tr = self.pending_trades.pop(sym)
                self._process_bot_logic(sym, tr["time"], tr["qty"], tr["side"], tr["price"])

    def get_snapshot(self):
        self.flush_pending()
        now = time.time()
        
        for bot_id in list(self.active_bots.keys()):
            b = self.active_bots[bot_id]
            if not b.waiting_price and (now - b.last_time > b.interval + GRACE_PERIOD + 2.0):
                self._write_bot_history(b)
                del self.active_bots[bot_id]

        rows = list(self.active_bots.values())
        rows.sort(key=lambda b: (b.qty * 60) / b.interval, reverse=True)
        
        return {
            "updated_ms": now_ms(),
            "clusters": [b.to_dict() for b in rows[:MAX_ROWS]]
        }

def follow():
    source = _get_active_source()
    prefix = "tbank_trades" if source == "tbank" else "pbsdk_trades"
    file_path = os.path.join(DATA, f"{prefix}_{today()}.jsonl")
    print(f"[aggregator] source={source}, file={os.path.basename(file_path)}")
    out_path = os.path.join(DATA, "entities_live.json")
    
    agg = Aggregator()
    
    # При старте начинаем с конца файла — история не нужна
    if os.path.exists(file_path):
        agg.file_offset = os.path.getsize(file_path)
    
    print(f"Агрегатор запущен. Слушаю: {file_path}")
    
    iteration = 0
    while True:
        try:
            iteration += 1
            if not os.path.exists(file_path):
                time.sleep(1)
                continue
                
            with open(file_path, "r", encoding="utf-8") as f:
                f.seek(agg.file_offset)
                lines = f.readlines()
                agg.file_offset = f.tell()
                
                for line in lines:
                    line = line.strip()
                    if line:
                        try:
                            tr = json.loads(line)
                            agg.process_trade(tr)
                        except: pass

            snap = agg.get_snapshot()
            
            # ИСПРАВЛЕНИЕ WINERROR 32: Безопасная запись
            try:
                tmp = out_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(snap, f, ensure_ascii=False)
                os.replace(tmp, out_path)

            except Exception:
                pass
                
            time.sleep(REFRESH)

        except KeyboardInterrupt:
            print("Остановлено.")
            break
        except Exception as e:
            print(f"Ошибка: {e}")
            time.sleep(1)

if __name__ == "__main__":
    follow()