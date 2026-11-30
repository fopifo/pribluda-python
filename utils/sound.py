"""
Модуль для звуковых оповещений
Поддерживает разные звуки для разных паттернов
"""

import os
import sys
import platform
from pathlib import Path
from typing import Optional, Dict
from loguru import logger

# Определяем ОС
IS_WINDOWS = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"

# Пытаемся импортировать звуковые библиотеки
try:
    if IS_WINDOWS:
        import winsound
        HAS_SOUND = True
    elif IS_MAC:
        try:
            import Cocoa
            HAS_SOUND = True
        except ImportError:
            HAS_SOUND = False
    elif IS_LINUX:
        try:
            import pyglet
            HAS_SOUND = True
        except ImportError:
            HAS_SOUND = False
    else:
        HAS_SOUND = False
except ImportError:
    HAS_SOUND = False
    logger.warning("⚠️ Звуковые библиотеки не установлены")


class SoundManager:
    """
    Менеджер звуковых оповещений
    """
    
    # Частоты для разных паттернов (в Гц)
    PATTERN_FREQUENCIES = {
        "equal_volume": (800, 200),    # Классический - короткий сигнал
        "market_maker": (1000, 150),   # Маркетмейкер - высокий сигнал
        "volume_spike": (600, 300),    # Всплеск объема - низкий сигнал
        "price_ladder": (900, 250),    # Лесенка цен - средний сигнал
        "iceberg": (700, 400),         # Айсберг - длинный сигнал
        "default": (800, 200)
    }
    
    def __init__(self, enabled: bool = True):
        self.enabled = enabled and HAS_SOUND
        self._last_sound_time = {}
        self._cooldown = 2.0  # Секунд между звуками
        
        if not HAS_SOUND and enabled:
            logger.warning("⚠️ Звук не доступен. Установите зависимости:")
            if IS_LINUX:
                logger.info("   sudo apt-get install python3-pyglet")
    
    def play(self, pattern_type: str = "default") -> bool:
        """
        Воспроизведение звука для паттерна
        
        Args:
            pattern_type: Тип паттерна
        
        Returns:
            True если звук воспроизведен
        """
        if not self.enabled:
            return False
        
        # Проверяем cooldown
        import time
        current_time = time.time()
        if pattern_type in self._last_sound_time:
            if current_time - self._last_sound_time[pattern_type] < self._cooldown:
                return False
        
        self._last_sound_time[pattern_type] = current_time
        
        # Получаем частоту и длительность для паттерна
        freq, duration = self.PATTERN_FREQUENCIES.get(
            pattern_type, 
            self.PATTERN_FREQUENCIES["default"]
        )
        
        return self._play_sound(freq, duration)
    
    def _play_sound(self, frequency: int, duration: int) -> bool:
        """Воспроизведение звука в зависимости от ОС"""
        try:
            if IS_WINDOWS:
                # Windows: используем winsound
                winsound.Beep(frequency, duration)
                return True
                
            elif IS_MAC:
                # Mac: используем Cocoa
                try:
                    import Cocoa
                    # Используем системный звук
                    Cocoa.NSBeep()
                    return True
                except:
                    return False
                    
            elif IS_LINUX:
                # Linux: используем pyglet или играем через /dev/console
                try:
                    import pyglet
                    # Создаем простой звук
                    pyglet.media.play(
                        pyglet.media.create_sine_wave(frequency, duration/1000)
                    )
                    return True
                except:
                    # Пробуем через терминал
                    try:
                        os.system(f'play -n synth {duration/1000} sine {frequency} 2>/dev/null')
                        return True
                    except:
                        return False
            else:
                return False
                
        except Exception as e:
            logger.debug(f"Ошибка воспроизведения звука: {e}")
            return False
    
    def play_robot_detected(self, pattern_type: str) -> bool:
        """
        Специальный сигнал при обнаружении робота
        """
        if not self.enabled:
            return False
        
        # Играем два звука с разной частотой
        self._play_sound(600, 150)
        import time
        time.sleep(0.15)
        self._play_sound(900, 200)
        return True
    
    def play_robot_disappeared(self) -> bool:
        """Сигнал при исчезновении робота"""
        if not self.enabled:
            return False
        
        # Нисходящий сигнал
        self._play_sound(800, 100)
        import time
        time.sleep(0.1)
        self._play_sound(400, 200)
        return True
    
    def set_enabled(self, enabled: bool):
        """Включение/отключение звука"""
        self.enabled = enabled and HAS_SOUND
        if enabled and not HAS_SOUND:
            logger.warning("⚠️ Звук не доступен")


# Глобальный экземпляр
sound_manager = SoundManager()


def test_sound():
    """Тест звуков"""
    print("\n" + "=" * 60)
    print("🔊 ТЕСТ ЗВУКОВЫХ ОПОВЕЩЕНИЙ")
    print("=" * 60)
    
    if not HAS_SOUND:
        print("❌ Звук не доступен")
        return
    
    sm = SoundManager(enabled=True)
    
    print("\n⏳ Воспроизведение тестовых звуков...")
    
    # Тест всех паттернов
    patterns = [
        ("equal_volume", "Классический"),
        ("market_maker", "Маркетмейкер"),
        ("volume_spike", "Всплеск объема"),
        ("price_ladder", "Лесенка цен"),
        ("iceberg", "Айсберг")
    ]
    
    import time
    for pattern_type, name in patterns:
        print(f"   {name}...")
        sm.play(pattern_type)
        time.sleep(0.5)
    
    print("\n✅ Тест завершен")


if __name__ == "__main__":
    test_sound()