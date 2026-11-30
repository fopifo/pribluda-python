#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Отслеживание ложных срабатываний детектора
Позволяет автоматически корректировать пороги уверенности
"""

from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from collections import defaultdict
import json
from pathlib import Path

ROOT_DIR = Path(__file__).parent.parent.absolute()
DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


class FalsePositiveTracker:
    """
    Отслеживает ложные срабатывания для каждого тикера и паттерна
    """
    
    def __init__(self, data_file: str = "data/false_positives.json"):
        self.data_file = Path(data_file)
        self.data = {
            'tickers': {},      # {ticker: {pattern_type: {'total': 0, 'false': 0, 'confidence_adjust': 0}}}
            'global': {'total': 0, 'false': 0},
            'history': []       # Последние 100 записей
        }
        self._load()
    
    def _load(self):
        """Загружает данные из файла"""
        if self.data_file.exists():
            try:
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    self.data = json.load(f)
            except:
                pass
    
    def _save(self):
        """Сохраняет данные в файл"""
        try:
            # Ограничиваем историю
            if len(self.data.get('history', [])) > 100:
                self.data['history'] = self.data['history'][-100:]
            
            with open(self.data_file, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Ошибка сохранения false_positives: {e}")
    
    def register_detection(self, ticker: str, pattern_type: str, confidence: float):
        """Регистрирует обнаружение робота"""
        # Инициализируем структуру
        if ticker not in self.data['tickers']:
            self.data['tickers'][ticker] = {}
        if pattern_type not in self.data['tickers'][ticker]:
            self.data['tickers'][ticker][pattern_type] = {'total': 0, 'false': 0, 'confidence_adjust': 0.0}
        
        self.data['tickers'][ticker][pattern_type]['total'] += 1
        self.data['global']['total'] += 1
        self.data['history'].append({
            'timestamp': datetime.now().isoformat(),
            'ticker': ticker,
            'pattern_type': pattern_type,
            'confidence': confidence,
            'result': 'pending'  # pending, true, false
        })
        self._save()
    
    def mark_result(self, ticker: str, pattern_type: str, was_correct: bool):
        """
        Отмечает результат обнаружения (верное или ложное)
        """
        if ticker in self.data['tickers'] and pattern_type in self.data['tickers'][ticker]:
            self.data['tickers'][ticker][pattern_type]['false'] += 0 if was_correct else 1
            self.data['global']['false'] += 0 if was_correct else 1
            
            # Обновляем корректировку уверенности
            total = self.data['tickers'][ticker][pattern_type]['total']
            false = self.data['tickers'][ticker][pattern_type]['false']
            if total > 0:
                false_rate = false / total
                # Если много ложных — снижаем уверенность
                adjust = -false_rate * 0.3  # Максимальная корректировка -0.3
                self.data['tickers'][ticker][pattern_type]['confidence_adjust'] = max(-0.3, min(0.0, adjust))
            
            # Обновляем последнюю запись в истории
            if self.data['history']:
                for entry in reversed(self.data['history']):
                    if entry['ticker'] == ticker and entry['pattern_type'] == pattern_type and entry['result'] == 'pending':
                        entry['result'] = 'true' if was_correct else 'false'
                        break
            
            self._save()
    
    def get_confidence_adjustment(self, ticker: str, pattern_type: str) -> float:
        """
        Получить корректировку уверенности для тикера и паттерна
        """
        if ticker in self.data['tickers'] and pattern_type in self.data['tickers'][ticker]:
            return self.data['tickers'][ticker][pattern_type]['confidence_adjust']
        return 0.0
    
    def get_false_positive_rate(self, ticker: str, pattern_type: str) -> float:
        """
        Получить процент ложных срабатываний для тикера и паттерна
        """
        if ticker in self.data['tickers'] and pattern_type in self.data['tickers'][ticker]:
            entry = self.data['tickers'][ticker][pattern_type]
            if entry['total'] > 0:
                return entry['false'] / entry['total']
        return 0.0
    
    def get_stats(self) -> Dict:
        """
        Получить общую статистику
        """
        total = self.data['global']['total']
        false = self.data['global']['false']
        return {
            'total_detections': total,
            'false_positives': false,
            'accuracy': (total - false) / total if total > 0 else 0.0,
            'tickers': len(self.data['tickers'])
        }
    
    def get_ticker_stats(self, ticker: str) -> Optional[Dict]:
        """
        Получить статистику по конкретному тикеру
        """
        if ticker in self.data['tickers']:
            return self.data['tickers'][ticker]
        return None
    
    def reset(self):
        """Сброс всех данных"""
        self.data = {
            'tickers': {},
            'global': {'total': 0, 'false': 0},
            'history': []
        }
        self._save()


# Глобальный экземпляр
false_positive_tracker = FalsePositiveTracker()