"""
Детектор роботов с визуальными маркерами паттернов
Использует настройки из TickerConfigManager
Добавлена интеграция с false_positive_tracker и order_book_analyzer
"""

from typing import Dict, List, Optional, Any, Deque, Tuple
from collections import deque, defaultdict
from datetime import datetime, timedelta
from dataclasses import dataclass, field
import math
import hashlib
from loguru import logger

from core.ticker_config import ticker_config
from utils.false_positive_tracker import false_positive_tracker
from utils.logger_extended import log_detection


# ================================================================
# КОНСТАНТЫ ДЛЯ ВИЗУАЛЬНЫХ МАРКЕРОВ
# ================================================================

PATTERN_INFO = {
    "equal_volume": {
        "emoji": "🤖",
        "color": "#00ff88",
        "name": "Классический",
        "description": "Одинаковые объемы"
    },
    "market_maker": {
        "emoji": "🔄",
        "color": "#aa66ff",
        "name": "Маркетмейкер",
        "description": "Чередование buy/sell"
    },
    "market_maker_v2": {
        "emoji": "🔄",
        "color": "#aa66ff",
        "name": "Маркетмейкер+",
        "description": "Чередование с фильтрацией"
    },
    "volume_spike": {
        "emoji": "⚡",
        "color": "#ff8800",
        "name": "Всплеск объема",
        "description": "Резкий рост объема"
    },
    "price_ladder": {
        "emoji": "📈",
        "color": "#4488ff",
        "name": "Лесенка цен",
        "description": "Последовательное движение"
    },
    "iceberg": {
        "emoji": "🧊",
        "color": "#aabbcc",
        "name": "Айсберг",
        "description": "Разбитая крупная заявка"
    },
    "whale": {
        "emoji": "🐋",
        "color": "#ff44aa",
        "name": "Крупный игрок",
        "description": "Объем > 10x от среднего"
    },
    "arbitrage": {
        "emoji": "⚖️",
        "color": "#44ffcc",
        "name": "Арбитраж",
        "description": "Связь между инструментами"
    },
    "pair_arbitrage": {
        "emoji": "🔗",
        "color": "#ffaa44",
        "name": "Парный арбитраж",
        "description": "Корреляция между инструментами"
    }
}


@dataclass
class TradeTick:
    ticker: str
    price: float
    volume_lots: int
    volume_shares: int
    time: datetime
    bid: Optional[float] = None
    ask: Optional[float] = None
    direction: str = "unknown"
    flag: int = 0
    lot_size: int = 1


@dataclass
class RobotPattern:
    ticker: str
    direction: str
    pattern_type: str
    volumes_lots: List[int]
    exact_volume_lots: int
    exact_volume_shares: int
    trade_count: int
    time_start: datetime
    time_end: datetime
    avg_interval: float
    price_impact: float
    start_price: float
    end_price: float
    total_volume_lots: int
    total_volume_shares: int
    confidence: float = 0.0
    category: str = "default"
    _hash: Optional[str] = field(default=None, repr=False)
    
    def __post_init__(self):
        if self._hash is None:
            hash_str = f"{self.ticker}_{self.direction}_{self.pattern_type}_{self.exact_volume_lots}_{self.trade_count}_{self.time_start.isoformat()}"
            self._hash = hashlib.md5(hash_str.encode()).hexdigest()[:12]
    
    @property
    def emoji(self) -> str:
        return PATTERN_INFO.get(self.pattern_type, {}).get("emoji", "🤖")
    
    @property
    def pattern_name(self) -> str:
        return PATTERN_INFO.get(self.pattern_type, {}).get("name", "Неизвестный")
    
    def to_string(self) -> str:
        direction_emoji = "🟢" if self.direction == "buy" else "🔴"
        return (f"{self.emoji}{direction_emoji} {self.pattern_name} РОБОТ {self.ticker} | "
                f"{self.direction.upper()} | "
                f"объем: {self.exact_volume_lots:,.0f} лотов | "
                f"сделок: {self.trade_count} | "
                f"интервал: {self.avg_interval:.2f}с | "
                f"уверенность: {self.confidence:.0%}")


class RobotDetector:
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        
        # Базовые параметры
        self.volume_threshold = config.get("volume_threshold", 100)
        self.min_series_length = config.get("min_series_length", 3)
        self.lookback_seconds = config.get("lookback_seconds", 60)
        self.price_impact_threshold = config.get("price_impact_threshold", 0.5)
        self.max_interval_deviation = config.get("max_interval_deviation", 0.5)
        self.min_confidence = config.get("min_confidence", 0.4)
        self.signal_cooldown = config.get("signal_cooldown", 3.0)
        self.robot_timeout = config.get("robot_timeout", 30.0)
        
        self.tick_history: Dict[str, Deque[TradeTick]] = defaultdict(
            lambda: deque(maxlen=config.get("max_trades_in_history", 2000))
        )
        
        self.active_robots: Dict[str, RobotState] = {}
        self.detected_patterns: Dict[str, RobotPattern] = {}
        self._last_signal_time: Dict[str, datetime] = {}
        
        self._last_prices: Dict[str, float] = {}
        self._last_volumes: Dict[str, int] = {}
        self._last_tick_time: Dict[str, datetime] = {}
        
        self._total_ticks_processed = 0
        self._patterns_found = 0
        self._signals_sent = 0
        self._robot_appeared = 0
        self._robot_disappeared = 0
        
        self._signal_callback = None
        self._status_callback = None
        self._table_callback = None
        self._last_robot_status: Dict[str, bool] = {}
        self._last_table_update = datetime.now()
        self._table_update_interval = 1.0
        
        # ============================================================
        # НОВЫЕ КОМПОНЕНТЫ
        # ============================================================
        self._false_positive_tracker = false_positive_tracker
        
        # Для интеграции с OrderBookAnalyzer (будет добавлен позже)
        self._order_book_analyzer = None
    
    def set_order_book_analyzer(self, analyzer):
        """Устанавливает анализатор стакана"""
        self._order_book_analyzer = analyzer
    
    def set_callback(self, callback):
        self._signal_callback = callback
    
    def set_status_callback(self, callback):
        self._status_callback = callback
    
    def set_table_callback(self, callback):
        self._table_callback = callback
    
    # ================================================================
    # ВСЕ СУЩЕСТВУЮЩИЕ МЕТОДЫ (НЕ ИЗМЕНЯЕМ)
    # ================================================================
    
    def _get_ticker_config(self, ticker: str) -> Dict[str, Any]:
        """Получение настроек для тикера из TickerConfigManager"""
        return ticker_config.get_ticker_settings(ticker)
    
    def _is_ticker_enabled(self, ticker: str) -> bool:
        """Проверка, активен ли тикер"""
        settings = self._get_ticker_config(ticker)
        return settings.get("enabled", True)
    
    def _get_min_interval(self, ticker: str) -> float:
        """Получение минимального интервала для тикера"""
        settings = self._get_ticker_config(ticker)
        return settings.get("min_interval", 2.0)
    
    def _get_min_volume(self, ticker: str) -> int:
        """Получение минимального объема для тикера"""
        settings = self._get_ticker_config(ticker)
        return settings.get("min_volume_lots", 100)
    
    def _get_min_series_length(self, ticker: str) -> int:
        """Получение минимальной длины серии"""
        settings = self._get_ticker_config(ticker)
        return settings.get("min_series_length", 3)
    
    def _get_lookback_seconds(self, ticker: str) -> int:
        """Получение периода анализа"""
        settings = self._get_ticker_config(ticker)
        return settings.get("lookback_seconds", 60)
    
    def _get_patterns(self, ticker: str) -> List[str]:
        """Получение списка активных паттернов"""
        settings = self._get_ticker_config(ticker)
        patterns = settings.get("patterns", ["equal_volume"])
        if "all" in patterns:
            return list(PATTERN_INFO.keys())
        return patterns
    
    # ================================================================
    # ОСНОВНОЙ МЕТОД add_tick - с интеграцией false_positive_tracker
    # ================================================================
    
    def add_tick(self, tick_data: Dict) -> Optional[RobotPattern]:
        ticker = tick_data.get("ticker")
        price = tick_data.get("price")
        volume_lots = tick_data.get("volume", 0)
        volume_shares = tick_data.get("volume_shares", 0)
        time = tick_data.get("time", datetime.now())
        bid = tick_data.get("bid")
        ask = tick_data.get("ask")
        flag = tick_data.get("flag", 0)
        lot_size = tick_data.get("lot_size", 1)
        
        if not ticker or price is None or price <= 0:
            return None
        
        # Проверяем, активен ли тикер
        if not self._is_ticker_enabled(ticker):
            return None
        
        # Проверяем минимальный интервал
        min_interval = self._get_min_interval(ticker)
        if ticker in self._last_tick_time:
            elapsed = (time - self._last_tick_time[ticker]).total_seconds()
            if elapsed < min_interval:
                return None
        self._last_tick_time[ticker] = time
        
        # Проверяем минимальный объем
        min_volume = self._get_min_volume(ticker)
        if volume_lots < min_volume:
            return None
        
        direction = "unknown"
        if flag == 1026:
            direction = "buy"
        elif flag == 1025:
            direction = "sell"
        elif ticker in self._last_prices:
            if price > self._last_prices[ticker]:
                direction = "buy"
            elif price < self._last_prices[ticker]:
                direction = "sell"
        
        tick = TradeTick(
            ticker=ticker,
            price=float(price),
            volume_lots=volume_lots,
            volume_shares=volume_shares,
            time=time,
            bid=bid,
            ask=ask,
            direction=direction,
            flag=flag,
            lot_size=lot_size
        )
        
        self._last_prices[ticker] = tick.price
        self._last_volumes[ticker] = tick.volume_lots
        self._total_ticks_processed += 1
        
        self.tick_history[ticker].append(tick)
        self._clean_old_ticks(ticker)
        
        # Получаем активные паттерны для тикера
        active_patterns = self._get_patterns(ticker)
        
        patterns = []
        if "equal_volume" in active_patterns:
            patterns.extend(self._detect_equal_volume(ticker))
        if "market_maker" in active_patterns:
            patterns.extend(self._detect_market_maker(ticker))
        if "market_maker_v2" in active_patterns:
            patterns.extend(self._detect_market_maker_v2(ticker))
        if "volume_spike" in active_patterns:
            patterns.extend(self._detect_volume_spike(ticker))
        if "price_ladder" in active_patterns:
            patterns.extend(self._detect_price_ladder(ticker))
        if "iceberg" in active_patterns:
            patterns.extend(self._detect_iceberg(ticker))
        if "whale" in active_patterns:
            patterns.extend(self._detect_whale(ticker))
        if "arbitrage" in active_patterns:
            patterns.extend(self._detect_arbitrage(ticker))
        if "pair_arbitrage" in active_patterns:
            patterns.extend(self._detect_pair_arbitrage(ticker))
        
        result = None
        for pattern in patterns:
            # Получаем корректировку уверенности от false_positive_tracker
            adjustment = self._false_positive_tracker.get_confidence_adjustment(
                pattern.ticker, pattern.pattern_type
            )
            adjusted_confidence = max(0.0, min(1.0, pattern.confidence + adjustment))
            pattern.confidence = adjusted_confidence
            
            if pattern.confidence < self.min_confidence:
                continue
            if pattern._hash in self.detected_patterns:
                continue
            if ticker in self._last_signal_time:
                if (datetime.now() - self._last_signal_time[ticker]).total_seconds() < self.signal_cooldown:
                    continue
            
            self.detected_patterns[pattern._hash] = pattern
            self._patterns_found += 1
            self._signals_sent += 1
            self._last_signal_time[ticker] = datetime.now()
            
            self._update_robot_state(pattern)
            
            # Регистрируем обнаружение для false_positive_tracker
            self._false_positive_tracker.register_detection(
                pattern.ticker, pattern.pattern_type, pattern.confidence
            )
            
            # Логируем в detection.log
            log_detection({
                'ticker': pattern.ticker,
                'pattern_type': pattern.pattern_type,
                'pattern_name': pattern.pattern_name,
                'confidence': pattern.confidence,
                'volume_lots': pattern.exact_volume_lots,
                'trade_count': pattern.trade_count
            })
            
            logger.info(f"🎯 {pattern.to_string()}")
            
            if self._signal_callback:
                self._signal_callback(pattern)
            result = pattern
        
        self._check_robot_status()
        self._update_table()
        return result
    
    # ================================================================
    # ВСЕ МЕТОДЫ ДЕТЕКЦИИ (без изменений)
    # ================================================================
    
    def _detect_equal_volume(self, ticker: str) -> List[RobotPattern]:
        if ticker not in self.tick_history:
            return []
        
        ticks = list(self.tick_history[ticker])
        min_series = self._get_min_series_length(ticker)
        
        if len(ticks) < min_series:
            return []
        
        patterns = []
        
        for direction in ["buy", "sell"]:
            filtered = [t for t in ticks if t.direction == direction and t.volume_lots >= self.volume_threshold]
            if len(filtered) < min_series:
                continue
            
            clusters = self._find_equal_volume_clusters(filtered, min_series)
            for cluster in clusters:
                if len(cluster) >= min_series:
                    pattern = self._create_pattern(ticker, direction, cluster, "equal_volume")
                    if pattern:
                        patterns.append(pattern)
        
        return patterns
    
    def _find_equal_volume_clusters(self, ticks: List[TradeTick], min_series: int) -> List[List[TradeTick]]:
        if len(ticks) < min_series:
            return []
        
        clusters = []
        current = [ticks[0]]
        base_volume = ticks[0].volume_lots
        
        for tick in ticks[1:]:
            if tick.volume_lots == base_volume:
                current.append(tick)
            else:
                if len(current) >= min_series:
                    clusters.append(current)
                current = [tick]
                base_volume = tick.volume_lots
        
        if len(current) >= min_series:
            clusters.append(current)
        
        return clusters
    
    def _detect_market_maker(self, ticker: str) -> List[RobotPattern]:
        if ticker not in self.tick_history:
            return []
        
        ticks = list(self.tick_history[ticker])
        min_series = self._get_min_series_length(ticker)
        
        if len(ticks) < 6:
            return []
        
        recent = ticks[-20:] if len(ticks) > 20 else ticks
        recent = [t for t in recent if t.volume_lots >= self.volume_threshold]
        
        if len(recent) < 4:
            return []
        
        directions = [t.direction for t in recent if t.direction in ["buy", "sell"]]
        if len(directions) < 4:
            return []
        
        is_alternating = True
        for i in range(1, len(directions)):
            if directions[i] == directions[i-1]:
                is_alternating = False
                break
        
        if not is_alternating:
            return []
        
        volumes = [t.volume_lots for t in recent[:8]]
        if not volumes:
            return []
        
        avg_volume = sum(volumes) / len(volumes)
        volume_std = math.sqrt(sum((v - avg_volume) ** 2 for v in volumes) / len(volumes))
        
        if volume_std > avg_volume * 0.3:
            return []
        
        pattern = self._create_pattern(ticker, directions[0], recent[:min(8, len(recent))], "market_maker")
        if pattern:
            pattern.confidence = min(0.7, pattern.confidence + 0.2)
            return [pattern]
        
        return []
    
    def _detect_market_maker_v2(self, ticker: str) -> List[RobotPattern]:
        if ticker not in self.tick_history:
            return []
        
        ticks = list(self.tick_history[ticker])
        min_series = self._get_min_series_length(ticker)
        
        if len(ticks) < 8:
            return []
        
        recent = ticks[-30:] if len(ticks) > 30 else ticks
        
        filtered = [t for t in recent if t.volume_lots >= self.volume_threshold * 2]
        
        if len(filtered) < 6:
            return []
        
        directions = [t.direction for t in filtered if t.direction in ["buy", "sell"]]
        if len(directions) < 6:
            return []
        
        series = []
        current_series = [filtered[0]]
        
        for i in range(1, len(filtered)):
            if filtered[i].direction != filtered[i-1].direction:
                current_series.append(filtered[i])
            else:
                if len(current_series) >= 6:
                    series.append(current_series)
                current_series = [filtered[i]]
        
        if len(current_series) >= 6:
            series.append(current_series)
        
        for s in series:
            if len(s) < 6:
                continue
            
            volumes = [t.volume_lots for t in s]
            avg_vol = sum(volumes) / len(volumes)
            
            vol_std = math.sqrt(sum((v - avg_vol) ** 2 for v in volumes) / len(volumes))
            if vol_std > avg_vol * 0.05:
                continue
            
            intervals = []
            for i in range(1, len(s)):
                delta = (s[i].time - s[i-1].time).total_seconds()
                if delta > 0:
                    intervals.append(delta)
            
            if not intervals:
                continue
            
            avg_interval = sum(intervals) / len(intervals)
            interval_std = math.sqrt(sum((x - avg_interval) ** 2 for x in intervals) / len(intervals))
            
            if interval_std > avg_interval * 0.3:
                continue
            
            pattern = self._create_pattern(ticker, s[0].direction, s, "market_maker_v2")
            if pattern:
                pattern.confidence = min(0.85, pattern.confidence + 0.3)
                return [pattern]
        
        return []
    
    def _detect_volume_spike(self, ticker: str) -> List[RobotPattern]:
        if ticker not in self.tick_history:
            return []
        
        ticks = list(self.tick_history[ticker])
        if len(ticks) < 10:
            return []
        
        recent = ticks[-15:]
        
        avg_volume = sum(t.volume_lots for t in recent) / len(recent)
        if avg_volume < 1:
            return []
        
        spikes = []
        for i, tick in enumerate(recent):
            if tick.volume_lots > avg_volume * 3:
                spikes.append(tick)
        
        if len(spikes) < 2:
            return []
        
        intervals = []
        for i in range(1, len(spikes)):
            delta = (spikes[i].time - spikes[i-1].time).total_seconds()
            if delta > 0:
                intervals.append(delta)
        
        if not intervals:
            return []
        
        avg_interval = sum(intervals) / len(intervals)
        if avg_interval > 60:
            return []
        
        pattern = self._create_pattern(ticker, spikes[0].direction, spikes, "volume_spike")
        if pattern:
            pattern.confidence = min(0.8, pattern.confidence + 0.2)
            return [pattern]
        
        return []
    
    def _detect_price_ladder(self, ticker: str) -> List[RobotPattern]:
        if ticker not in self.tick_history:
            return []
        
        ticks = list(self.tick_history[ticker])
        min_series = self._get_min_series_length(ticker)
        
        if len(ticks) < min_series:
            return []
        
        recent = ticks[-20:] if len(ticks) > 20 else ticks
        
        prices = [t.price for t in recent]
        if len(prices) < 3:
            return []
        
        is_up = all(prices[i] < prices[i+1] for i in range(len(prices)-1))
        is_down = all(prices[i] > prices[i+1] for i in range(len(prices)-1))
        
        if not (is_up or is_down):
            return []
        
        direction = "buy" if is_up else "sell"
        
        volumes = [t.volume_lots for t in recent if t.volume_lots >= self.volume_threshold]
        if not volumes or len(volumes) < min_series:
            return []
        
        avg_volume = sum(volumes) / len(volumes)
        volume_std = math.sqrt(sum((v - avg_volume) ** 2 for v in volumes) / len(volumes))
        
        if volume_std > avg_volume * 0.5:
            return []
        
        pattern = self._create_pattern(ticker, direction, recent[:min(8, len(recent))], "price_ladder")
        if pattern:
            pattern.confidence = min(0.7, pattern.confidence + 0.15)
            return [pattern]
        
        return []
    
    def _detect_iceberg(self, ticker: str) -> List[RobotPattern]:
        if ticker not in self.tick_history:
            return []
        
        ticks = list(self.tick_history[ticker])
        min_series = self._get_min_series_length(ticker)
        
        if len(ticks) < 10:
            return []
        
        recent = ticks[-30:] if len(ticks) > 30 else ticks
        
        volume_groups = defaultdict(list)
        for tick in recent:
            if tick.volume_lots >= self.volume_threshold:
                volume_groups[tick.volume_lots].append(tick)
        
        for volume, group in volume_groups.items():
            if len(group) >= 3:
                intervals = []
                for i in range(1, len(group)):
                    delta = (group[i].time - group[i-1].time).total_seconds()
                    if delta > 0:
                        intervals.append(delta)
                
                if not intervals:
                    continue
                
                avg_interval = sum(intervals) / len(intervals)
                if avg_interval > 60:
                    continue
                
                if len(group) > 15:
                    continue
                
                pattern = self._create_pattern(ticker, group[0].direction, group, "iceberg")
                if pattern:
                    pattern.confidence = min(0.75, pattern.confidence + 0.25)
                    return [pattern]
        
        return []
    
    def _detect_whale(self, ticker: str) -> List[RobotPattern]:
        if ticker not in self.tick_history:
            return []
        
        ticks = list(self.tick_history[ticker])
        if len(ticks) < 20:
            return []
        
        recent = ticks[-50:] if len(ticks) > 50 else ticks
        
        avg_volume = sum(t.volume_lots for t in recent) / len(recent)
        if avg_volume < 10:
            return []
        
        whale_trades = []
        for tick in recent:
            if tick.volume_lots > avg_volume * 10:
                whale_trades.append(tick)
        
        if not whale_trades:
            return []
        
        if len(whale_trades) > 1:
            intervals = []
            for i in range(1, len(whale_trades)):
                delta = (whale_trades[i].time - whale_trades[i-1].time).total_seconds()
                if delta > 0:
                    intervals.append(delta)
            
            if intervals:
                avg_interval = sum(intervals) / len(intervals)
                if avg_interval < 5:
                    pass
        
        pattern = self._create_pattern(ticker, whale_trades[0].direction, whale_trades, "whale")
        if pattern:
            pattern.confidence = min(0.9, pattern.confidence + 0.4)
            return [pattern]
        
        return []
    
    def _detect_arbitrage(self, ticker: str) -> List[RobotPattern]:
        if len(self.tick_history) < 2:
            return []
        
        current_ticks = list(self.tick_history[ticker])
        if len(current_ticks) < 10:
            return []
        
        recent_current = current_ticks[-20:] if len(current_ticks) > 20 else current_ticks
        
        patterns = []
        
        for other_ticker, other_ticks in self.tick_history.items():
            if other_ticker == ticker:
                continue
            
            if len(other_ticks) < 10:
                continue
            
            recent_other = list(other_ticks)[-20:] if len(other_ticks) > 20 else list(other_ticks)
            
            for ct in recent_current:
                for ot in recent_other:
                    time_diff = abs((ct.time - ot.time).total_seconds())
                    if time_diff < 5:
                        vol_ratio = ct.volume_lots / ot.volume_lots if ot.volume_lots > 0 else 0
                        if 0.8 < vol_ratio < 1.2:
                            if ct.direction != ot.direction:
                                pattern_data = [ct, ot]
                                pattern = self._create_pattern(
                                    f"{ticker}/{other_ticker}", 
                                    f"{ct.direction}/{ot.direction}", 
                                    pattern_data, 
                                    "arbitrage"
                                )
                                if pattern:
                                    pattern.confidence = min(0.8, pattern.confidence + 0.3)
                                    patterns.append(pattern)
        
        return patterns
    
    def _detect_pair_arbitrage(self, ticker: str) -> List[RobotPattern]:
        """
        Паттерн: Парный арбитраж
        Ищет коррелирующие движения между двумя инструментами
        """
        if len(self.tick_history) < 2:
            return []
        
        ticker_ticks = list(self.tick_history.get(ticker, []))
        if len(ticker_ticks) < 10:
            return []
        
        patterns = []
        
        for other_ticker, other_ticks in self.tick_history.items():
            if other_ticker == ticker:
                continue
            
            other_ticks_list = list(other_ticks)
            if len(other_ticks_list) < 10:
                continue
            
            recent_ticker = ticker_ticks[-10:]
            recent_other = other_ticks_list[-10:]
            
            vol_corr = self._calculate_volume_correlation(recent_ticker, recent_other)
            
            if vol_corr > 0.7:
                pattern = self._create_pattern(
                    f"{ticker}/{other_ticker}",
                    "arbitrage",
                    recent_ticker + recent_other,
                    "pair_arbitrage"
                )
                if pattern:
                    pattern.confidence = min(0.85, vol_corr * 0.8 + 0.1)
                    patterns.append(pattern)
        
        return patterns
    
    def _calculate_volume_correlation(self, list1: List[TradeTick], list2: List[TradeTick]) -> float:
        """Вычисляет корреляцию объемов между двумя списками тиков"""
        if len(list1) < 3 or len(list2) < 3:
            return 0.0
        
        n = min(len(list1), len(list2), 10)
        vol1 = [t.volume_lots for t in list1[-n:]]
        vol2 = [t.volume_lots for t in list2[-n:]]
        
        if len(vol1) < 2 or len(vol2) < 2:
            return 0.0
        
        mean1 = sum(vol1) / len(vol1)
        mean2 = sum(vol2) / len(vol2)
        
        std1 = math.sqrt(sum((x - mean1) ** 2 for x in vol1) / len(vol1))
        std2 = math.sqrt(sum((x - mean2) ** 2 for x in vol2) / len(vol2))
        
        if std1 == 0 or std2 == 0:
            return 0.0
        
        covariance = sum((vol1[i] - mean1) * (vol2[i] - mean2) for i in range(len(vol1))) / len(vol1)
        correlation = covariance / (std1 * std2)
        
        return max(0.0, min(1.0, correlation))
    
    # ================================================================
    # ОБЩИЕ МЕТОДЫ (без изменений)
    # ================================================================
    
    def _create_pattern(self, ticker: str, direction: str, cluster: List[TradeTick], pattern_type: str) -> Optional[RobotPattern]:
        min_series = self._get_min_series_length(ticker)
        
        if len(cluster) < min_series:
            return None
        
        volumes = [t.volume_lots for t in cluster]
        exact_volume = volumes[0]
        
        if pattern_type == "equal_volume":
            for v in volumes:
                if v != exact_volume:
                    return None
        
        intervals = []
        for i in range(1, len(cluster)):
            delta = (cluster[i].time - cluster[i-1].time).total_seconds()
            if delta > 0:
                intervals.append(delta)
        
        if not intervals:
            return None
        
        avg_interval = sum(intervals) / len(intervals)
        
        if len(intervals) > 1:
            interval_std = math.sqrt(sum((x - avg_interval) ** 2 for x in intervals) / len(intervals))
            if interval_std > avg_interval * self.max_interval_deviation:
                return None
        
        first_price = cluster[0].price
        last_price = cluster[-1].price
        price_impact = last_price - first_price
        
        total_volume_lots = sum(volumes)
        total_volume_shares = sum(t.volume_shares for t in cluster)
        
        confidence = self._calculate_confidence(cluster, intervals, avg_interval, price_impact, pattern_type)
        
        if direction == "buy" and price_impact < 0:
            confidence *= 0.7
        elif direction == "sell" and price_impact > 0:
            confidence *= 0.7
        
        return RobotPattern(
            ticker=ticker,
            direction=direction,
            pattern_type=pattern_type,
            volumes_lots=volumes,
            exact_volume_lots=exact_volume,
            exact_volume_shares=cluster[0].volume_shares if cluster else 0,
            trade_count=len(cluster),
            time_start=cluster[0].time,
            time_end=cluster[-1].time,
            avg_interval=avg_interval,
            price_impact=price_impact,
            start_price=first_price,
            end_price=last_price,
            total_volume_lots=total_volume_lots,
            total_volume_shares=total_volume_shares,
            confidence=min(confidence, 1.0)
        )
    
    def _calculate_confidence(self, cluster: List[TradeTick], intervals: List[float], 
                              avg_interval: float, price_impact: float, pattern_type: str) -> float:
        confidence = 0.0
        
        if intervals:
            interval_std = math.sqrt(sum((x - avg_interval) ** 2 for x in intervals) / len(intervals))
            if avg_interval > 0:
                relative_std = interval_std / avg_interval
                if relative_std < 0.1:
                    confidence += 0.4
                elif relative_std < 0.25:
                    confidence += 0.3
                elif relative_std < 0.5:
                    confidence += 0.15
        
        volumes = [t.volume_lots for t in cluster]
        if volumes:
            volume_mean = sum(volumes) / len(volumes)
            if volume_mean > 0:
                volume_std = math.sqrt(sum((v - volume_mean) ** 2 for v in volumes) / len(volumes))
                relative_volume_std = volume_std / volume_mean
                if relative_volume_std < 0.05:
                    confidence += 0.3
                elif relative_volume_std < 0.1:
                    confidence += 0.25
                elif relative_volume_std < 0.2:
                    confidence += 0.15
        
        abs_impact = abs(price_impact)
        if abs_impact > self.price_impact_threshold:
            confidence += 0.2
        elif abs_impact > self.price_impact_threshold * 0.5:
            confidence += 0.1
        
        if len(cluster) >= 5:
            confidence += 0.1
        elif len(cluster) >= 3:
            confidence += 0.05
        
        pattern_bonus = {
            "equal_volume": 0.1,
            "market_maker": 0.15,
            "market_maker_v2": 0.25,
            "volume_spike": 0.1,
            "price_ladder": 0.1,
            "iceberg": 0.15,
            "whale": 0.3,
            "arbitrage": 0.25,
            "pair_arbitrage": 0.2
        }
        confidence += pattern_bonus.get(pattern_type, 0)
        
        return min(confidence, 1.0)
    
    def _clean_old_ticks(self, ticker: str):
        if ticker not in self.tick_history:
            return
        
        lookback = self._get_lookback_seconds(ticker)
        cutoff_time = datetime.now() - timedelta(seconds=lookback)
        history = self.tick_history[ticker]
        
        while history and history[0].time < cutoff_time:
            history.popleft()
    
    def _update_robot_state(self, pattern: RobotPattern):
        key = f"{pattern.ticker}_{pattern.direction}_{pattern.pattern_type}"
        
        if key not in self.active_robots:
            state = RobotState(pattern.ticker, pattern.direction, pattern.pattern_type)
            state.category = pattern.category
            state.is_new = True
            self.active_robots[key] = state
            self._robot_appeared += 1
        else:
            state = self.active_robots[key]
            if not state.active:
                state.active = True
                state.is_new = True
                self._robot_appeared += 1
                logger.info(f"🔄 {pattern.to_string()}")
            else:
                state.is_new = False
        state.update(pattern)
    
    def _check_robot_status(self):
        current_status = {}
        current_time = datetime.now()
        
        for key, state in self.active_robots.items():
            is_active = state.is_active(self.robot_timeout)
            current_status[key] = is_active
            
            if key in self._last_robot_status:
                if self._last_robot_status[key] and not is_active:
                    state.active = False
                    self._robot_disappeared += 1
                    logger.warning(f"💀 РОБОТ ИСЧЕЗ: {state.ticker} | {state.direction.upper()} | "
                                  f"{state.emoji} {state.pattern_name} | "
                                  f"повторов: {state.hits_count} | "
                                  f"объем: {state.exact_volume_lots:,.0f} лотов")
                    if self._status_callback:
                        self._status_callback(state, "disappeared")
        
        self._last_robot_status = current_status
    
    def _update_table(self):
        current_time = datetime.now()
        if (current_time - self._last_table_update).total_seconds() < self._table_update_interval:
            return
        
        self._last_table_update = current_time
        if not self._table_callback:
            return
        
        table_data = []
        active_robots = [s for s in self.active_robots.values() if s.is_active(self.robot_timeout)]
        
        sorted_robots = sorted(
            active_robots,
            key=lambda s: (0 if s.direction == "buy" else 1, -s.hits_count)
        )
        
        for state in sorted_robots:
            table_data.append(state.to_table_row(current_time))
        
        self._table_callback(table_data)
    
    def get_stats(self) -> Dict:
        active_robots = [s for s in self.active_robots.values() if s.is_active(self.robot_timeout)]
        inactive_robots = [s for s in self.active_robots.values() if not s.is_active(self.robot_timeout)]
        
        return {
            "tickers_in_history": len(self.tick_history),
            "total_ticks": sum(len(h) for h in self.tick_history.values()),
            "total_ticks_processed": self._total_ticks_processed,
            "patterns_found": self._patterns_found,
            "signals_sent": self._signals_sent,
            "active_robots": len(active_robots),
            "inactive_robots": len(inactive_robots),
            "total_robots": len(self.active_robots),
            "robot_appeared": self._robot_appeared,
            "robot_disappeared": self._robot_disappeared
        }


class RobotState:
    def __init__(self, ticker: str, direction: str, pattern_type: str):
        self.ticker = ticker
        self.direction = direction
        self.pattern_type = pattern_type
        self.first_seen = datetime.now()
        self.last_seen = datetime.now()
        self.patterns: List[RobotPattern] = []
        self.exact_volume_lots = 0
        self.exact_volume_shares = 0
        self.current_avg_interval = 0.0
        self.active = True
        self.confidence = 0.0
        self.category = "default"
        self.total_trades = 0
        self.total_volume_lots = 0
        self.total_volume_shares = 0
        self.hits_count = 0
        self.next_expected_time: Optional[datetime] = None
        self.is_new = False
    
    def update(self, pattern: RobotPattern):
        self.last_seen = datetime.now()
        self.patterns.append(pattern)
        self.exact_volume_lots = pattern.exact_volume_lots
        self.exact_volume_shares = pattern.exact_volume_shares
        self.current_avg_interval = pattern.avg_interval
        self.confidence = pattern.confidence
        self.category = pattern.category
        self.total_trades += pattern.trade_count
        self.total_volume_lots += pattern.total_volume_lots
        self.total_volume_shares += pattern.total_volume_shares
        self.hits_count += 1
        self.is_new = False
        
        if self.current_avg_interval > 0:
            self.next_expected_time = self.last_seen + timedelta(seconds=self.current_avg_interval)
    
    def is_active(self, timeout_seconds: float = 30.0) -> bool:
        if not self.active:
            return False
        elapsed = (datetime.now() - self.last_seen).total_seconds()
        return elapsed < timeout_seconds
    
    @property
    def emoji(self) -> str:
        return PATTERN_INFO.get(self.pattern_type, {}).get("emoji", "🤖")
    
    @property
    def pattern_name(self) -> str:
        return PATTERN_INFO.get(self.pattern_type, {}).get("name", "Неизвестный")
    
    def to_table_row(self, current_time: datetime) -> Dict:
        status = "🟢" if self.is_active(30.0) else "💀"
        countdown = None
        if self.active and self.next_expected_time:
            remaining = (self.next_expected_time - current_time).total_seconds()
            if remaining > 0:
                countdown = f"{remaining:.1f}s"
        
        pattern_display = f"{self.emoji} {self.pattern_name}"
        
        return {
            "status": status,
            "ticker": self.ticker,
            "pattern": pattern_display,
            "hits": self.hits_count,
            "volume_lots": f"{self.exact_volume_lots:,.0f}".replace(",", " "),
            "interval": f"{self.current_avg_interval:.2f}s",
            "confidence": f"{self.confidence:.0%}",
            "countdown": countdown or "-",
            "is_new": self.is_new,
            "pattern_type": self.pattern_type,
            "emoji": self.emoji
        }