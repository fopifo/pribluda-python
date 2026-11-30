#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Rich Scanner - Красивый консольный сканер роботов
С группировкой по направлениям: BUY | SELL | MIXED
МОНИТОРИТ ВСЕ 112 ТИКЕРОВ TQBR
"""

import sys
import asyncio
import argparse
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from collections import defaultdict

# Добавляем корневую директорию
ROOT_DIR = Path(__file__).parent.parent.absolute()
sys.path.insert(0, str(ROOT_DIR))

# ============================================================================
# ПРОВЕРКА RICH
# ============================================================================

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.layout import Layout
    from rich.live import Live
    from rich.text import Text
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
    from rich import box
    from rich.align import Align
    from rich.console import Group
except ImportError:
    print("=" * 60)
    print("❌ RICH НЕ УСТАНОВЛЕН!")
    print("=" * 60)
    print("\nУстановите: pip install rich")
    sys.exit(1)

# ============================================================================
# ИМПОРТЫ ПРОЕКТА
# ============================================================================

from loguru import logger
from connectors.alor_connector import AlorConnector
from core.robot_detector import RobotDetector, RobotPattern, PATTERN_INFO
from config.settings import DETECTOR, TICKERS
from utils.logger import setup_logger
from utils.sound import sound_manager

# Настройка логирования
setup_logger()

# Отключаем лишние логи для чистоты вывода
logger.remove()
logger.add(lambda msg: None, level="ERROR")

# Для Windows - игнорируем deprecation warning
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)

if sys.platform == "win32":
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    except:
        pass


# ============================================================================
# КОНФИГУРАЦИЯ
# ============================================================================

@dataclass
class ScannerConfig:
    # ПО УМОЛЧАНИЮ - ВСЕ 112 ТИКЕРОВ TQBR
    tickers: List[str] = field(default_factory=lambda: TICKERS.ALL_TICKERS)
    limit: int = 100
    sound: bool = True
    refresh_rate: float = 0.3
    max_ticks: int = 50000


# ============================================================================
# ГРУППИРОВКА РОБОТОВ
# ============================================================================

class RobotGrouper:
    """Класс для группировки роботов по направлениям"""
    
    @staticmethod
    def group_robots(robots: List[Dict]) -> Dict[str, List[Dict]]:
        """
        Группировка роботов:
        - buy: только BUY
        - sell: только SELL
        - mixed: несколько роботов на одном тикере или разнонаправленные
        """
        groups = {
            'buy': [],
            'sell': [],
            'mixed': []
        }
        
        if not robots:
            return groups
        
        # Собираем роботов по тикерам
        ticker_robots: Dict[str, List[Dict]] = defaultdict(list)
        for robot in robots:
            ticker = robot.get('ticker', '')
            if ticker:
                ticker_robots[ticker].append(robot)
        
        # Анализируем каждый тикер
        for ticker, robot_list in ticker_robots.items():
            # Проверяем направления
            directions = set()
            for r in robot_list:
                direction = r.get('direction', '').upper()
                if direction:
                    directions.add(direction)
            
            # Если несколько разных направлений на одном тикере - mixed
            if len(directions) > 1:
                for r in robot_list:
                    r['_group'] = 'mixed'
                    groups['mixed'].append(r)
            elif 'BUY' in directions:
                for r in robot_list:
                    r['_group'] = 'buy'
                    groups['buy'].append(r)
            elif 'SELL' in directions:
                for r in robot_list:
                    r['_group'] = 'sell'
                    groups['sell'].append(r)
            else:
                # Неизвестное направление - в mixed
                for r in robot_list:
                    r['_group'] = 'mixed'
                    groups['mixed'].append(r)
        
        # Сортируем внутри групп по уверенности и количеству повторов
        for group in groups.values():
            group.sort(key=lambda x: (-x.get('confidence', 0), -x.get('hits', 0)))
        
        return groups


# ============================================================================
# ОСНОВНОЙ КЛАСС
# ============================================================================

class RichScanner:
    def __init__(self, config: ScannerConfig):
        self.config = config
        self.console = Console()
        
        # Инициализация
        detector_config = DETECTOR.get_config_dict()
        self.detector = RobotDetector(detector_config)
        self.connector: Optional[AlorConnector] = None
        self.grouper = RobotGrouper()
        
        # Состояние
        self.stats = {
            'ticks': 0,
            'patterns': 0,
            'robots_active': 0,
            'robots_total': 0,
            'start_time': datetime.now(),
            'last_update': datetime.now(),
            'is_running': False,
            'errors': 0,
        }
        
        self.table_data: List[Dict] = []
        self._update_counter = 0
        self._last_layout = None
        
        # События для управления потоками
        self._stop_event = asyncio.Event()
        self._connector_task: Optional[asyncio.Task] = None
        self._update_task: Optional[asyncio.Task] = None
        
        # Колбэки
        self.detector.set_table_callback(self._on_table_update)
        self.detector.set_callback(self._on_signal)
        self.detector.set_status_callback(self._on_status)
        
        # Звук
        self._sound_enabled = config.sound
        
        # Цвета для групп
        self.group_colors = {
            'buy': 'green',
            'sell': 'red',
            'mixed': 'yellow'
        }
        
        self.group_emojis = {
            'buy': '🟢',
            'sell': '🔴',
            'mixed': '🟡'
        }
        
        self.group_names = {
            'buy': 'ПОКУПАЮТ (BUY)',
            'sell': 'ПРОДАЮТ (SELL)',
            'mixed': 'СМЕШАННЫЕ / ДВОЙНЫЕ'
        }
        
        # Live объект будет создан один раз
        self._live: Optional[Live] = None
    
    def _on_table_update(self, data: List[Dict]):
        """Обновление таблицы данных"""
        self.table_data = data
        self.stats['robots_active'] = len(data)
        self.stats['last_update'] = datetime.now()
        self._update_counter += 1
    
    def _on_signal(self, pattern: RobotPattern):
        """Обработка нового сигнала"""
        self.stats['patterns'] += 1
        self.stats['robots_total'] += 1
        
        if self._sound_enabled:
            try:
                sound_manager.play_robot_detected(pattern.pattern_type)
            except:
                pass
        
        # Вывод в консоль
        direction_emoji = "🟢" if pattern.direction == "buy" else "🔴"
        confidence_str = f"{pattern.confidence:.0%}"
        
        self.console.print(
            f"\n[bold green]🎯 НОВЫЙ РОБОТ![/] "
            f"[bold cyan]{pattern.ticker}[/] "
            f"{direction_emoji} [{pattern.direction.upper()}] "
            f"уверенность: [bold]{confidence_str}[/]"
        )
    
    def _on_status(self, state, event):
        """Обработка изменения статуса робота"""
        if event == "disappeared" and self._sound_enabled:
            try:
                sound_manager.play_robot_disappeared()
            except:
                pass
    
    def _on_tick(self, tick_data: Dict):
        """Обработка тика"""
        self.stats['ticks'] += 1
        if self.stats['ticks'] > self.config.max_ticks:
            self.stats['ticks'] = self.config.max_ticks
        if self.detector:
            self.detector.add_tick(tick_data)
    
    # ========================================================================
    # СОЗДАНИЕ ТАБЛИЦ ДЛЯ ГРУПП
    # ========================================================================
    
    def _create_robot_table(self, robots: List[Dict], group: str) -> Table:
        """Создание таблицы для группы роботов"""
        color = self.group_colors.get(group, 'white')
        emoji = self.group_emojis.get(group, '')
        name = self.group_names.get(group, group.upper())
        
        # Если нет роботов - показываем пустую таблицу
        if not robots:
            table = Table(
                title=f"{emoji} {name}",
                title_style=f"bold {color}",
                box=box.ROUNDED,
                border_style=color,
                show_header=False,
                padding=(0, 1),
                expand=True,
            )
            table.add_column("", justify="center")
            table.add_row(f"[dim]Нет активных роботов[/]")
            return table
        
        table = Table(
            title=f"{emoji} {name}  [dim]({len(robots)})[/]",
            title_style=f"bold {color}",
            box=box.ROUNDED,
            border_style=color,
            show_header=True,
            header_style=f"bold {color}",
            padding=(0, 1),
            expand=True,
        )
        
        # Колонки
        table.add_column("Статус", width=6, justify="center")
        table.add_column("Тикер", width=10, justify="center", style="bold")
        table.add_column("Тип", width=14, justify="center")
        table.add_column("Лоты", width=14, justify="right")
        table.add_column("Инт.", width=8, justify="center")
        table.add_column("Повт.", width=6, justify="center")
        table.add_column("Увер.", width=8, justify="center")
        table.add_column("До след.", width=10, justify="center")
        
        # Добавляем роботов
        for row in robots[:self.config.limit]:
            status = "🟢" if row.get('status') != '💀' else "💀"
            ticker = row.get('ticker', '-')
            pattern = row.get('pattern', '🤖 Классический')
            
            volume = row.get('volume_lots', '0')
            interval = row.get('interval', '0s')
            hits = row.get('hits', 0)
            confidence = row.get('confidence', '0%')
            countdown = row.get('countdown', '-')
            
            # Цвет для уверенности
            try:
                conf_value = float(confidence.replace('%', ''))
                conf_color = "green" if conf_value > 70 else "yellow" if conf_value > 40 else "red"
            except:
                conf_color = "white"
            confidence_text = Text(confidence, style=conf_color)
            
            # Цвет для интервала
            try:
                int_value = float(interval.replace('s', ''))
                int_color = "green" if int_value < 2 else "yellow" if int_value < 5 else "red"
            except:
                int_color = "white"
            interval_text = Text(interval, style=int_color)
            
            # Стиль тикера
            ticker_style = f"bold {color}" if status == "🟢" else f"dim {color}"
            
            table.add_row(
                status,
                Text(ticker, style=ticker_style),
                pattern,
                volume,
                interval_text,
                str(hits),
                confidence_text,
                countdown
            )
        
        return table
    
    def _create_group_panels(self) -> List[Panel]:
        """Создание панелей для каждой группы"""
        groups = self.grouper.group_robots(self.table_data)
        
        panels = []
        
        # Порядок групп: BUY, SELL, MIXED
        for group in ['buy', 'sell', 'mixed']:
            robots = groups.get(group, [])
            table = self._create_robot_table(robots, group)
            # Оборачиваем таблицу в Panel с рамкой
            panel = Panel(
                table,
                border_style="blue",
                padding=(0, 0),
                expand=True,
            )
            panels.append(panel)
        
        return panels
    
    # ========================================================================
    # ОТРИСОВКА
    # ========================================================================
    
    def _create_header(self) -> Panel:
        """Создание заголовка"""
        uptime = (datetime.now() - self.stats['start_time']).total_seconds()
        hours = int(uptime // 3600)
        minutes = int((uptime % 3600) // 60)
        seconds = int(uptime % 60)
        
        status_color = "green" if self.stats['is_running'] else "red"
        status_text = "🟢 АКТИВЕН" if self.stats['is_running'] else "🔴 ОСТАНОВЛЕН"
        
        # Получаем статистику по группам
        groups = self.grouper.group_robots(self.table_data)
        buy_count = len(groups.get('buy', []))
        sell_count = len(groups.get('sell', []))
        mixed_count = len(groups.get('mixed', []))
        
        header = Text()
        header.append("🤖 ПРИБЛУДА НА PYTHON\n", style="bold cyan")
        header.append("═" * 80 + "\n", style="dim")
        
        # Строка статуса
        header.append("  ", style="white")
        header.append("Статус: ", style="white")
        header.append(status_text, style=status_color)
        header.append("   │   ", style="dim")
        header.append(f"Uptime: {hours:02d}:{minutes:02d}:{seconds:02d}", style="dim")
        header.append("   │   ", style="dim")
        header.append(f"Тикеров: {len(self.config.tickers)}", style="dim")
        header.append("   │   ", style="dim")
        header.append(f"Тиков: {self.stats['ticks']:,}", style="blue")
        
        header.append("\n  ", style="white")
        header.append(f"🟢 BUY: {buy_count}", style="green")
        header.append("   ", style="dim")
        header.append(f"🔴 SELL: {sell_count}", style="red")
        header.append("   ", style="dim")
        header.append(f"🟡 MIXED: {mixed_count}", style="yellow")
        header.append("   │   ", style="dim")
        header.append(f"Паттернов: {self.stats['patterns']}", style="bright_yellow")
        
        return Panel(
            Align.center(header), 
            border_style="cyan", 
            padding=(1, 2),
            title="[bold cyan]📊 МОНИТОРИНГ[/]",
            title_align="center"
        )
    
    def _create_footer(self) -> Panel:
        """Создание подвала"""
        footer = Text()
        footer.append("🔄 Сканер работает", style="dim")
        uptime = (datetime.now() - self.stats['start_time']).total_seconds()
        if uptime > 0:
            footer.append(f"  │  Тиков/сек: {self.stats['ticks']/uptime:.1f}", style="blue")
        footer.append(f"  │  Обновлений: {self._update_counter}", style="dim")
        footer.append("  │  ", style="dim")
        footer.append(f"{'🔊' if self._sound_enabled else '🔇'} Звук", style="dim")
        footer.append("  │  ", style="dim")
        footer.append("⌨️  Ctrl+C - выход", style="dim")
        
        return Panel(
            Align.center(footer), 
            border_style="dim", 
            padding=(0, 1),
            title_align="center"
        )
    
    def _create_stats_panel(self) -> Panel:
        """Создание панели статистики"""
        groups = self.grouper.group_robots(self.table_data)
        
        stats_text = Text()
        stats_text.append("📊 СТАТИСТИКА\n", style="bold cyan")
        stats_text.append("─" * 36 + "\n", style="dim")
        
        stats_text.append(f"   Всего роботов: ", style="white")
        stats_text.append(f"{self.stats['robots_total']}\n", style="yellow")
        
        stats_text.append(f"   Активных: ", style="white")
        stats_text.append(f"{self.stats['robots_active']}\n", style="green")
        
        stats_text.append(f"   🟢 BUY: ", style="white")
        stats_text.append(f"{len(groups.get('buy', []))}\n", style="green")
        
        stats_text.append(f"   🔴 SELL: ", style="white")
        stats_text.append(f"{len(groups.get('sell', []))}\n", style="red")
        
        stats_text.append(f"   🟡 MIXED: ", style="white")
        stats_text.append(f"{len(groups.get('mixed', []))}\n", style="yellow")
        
        stats_text.append("\n   Паттернов: ", style="white")
        stats_text.append(f"{self.stats['patterns']}", style="bright_yellow")
        
        delta = (datetime.now() - self.stats['last_update']).total_seconds()
        stats_text.append("\n   Обновлено: ", style="dim")
        stats_text.append(f"{delta:.1f}с назад", style="dim")
        stats_text.append(f"  (#{self._update_counter})", style="dim")
        
        return Panel(
            stats_text, 
            title="[bold green]📈 Статистика[/]", 
            border_style="green", 
            padding=(1, 2)
        )
    
    def _create_legend(self) -> Panel:
        """Создание легенды"""
        legend = Text()
        legend.append("🎯 ЛЕГЕНДА\n", style="bold cyan")
        legend.append("─" * 36 + "\n", style="dim")
        legend.append("  🟢 BUY    🟢 Активен\n", style="green")
        legend.append("  🔴 SELL   💀 Исчез\n", style="red")
        legend.append("  🟡 MIXED\n", style="yellow")
        legend.append("\n  📈 Лесенка цен", style="dim")
        legend.append("  🧊 Айсберг", style="dim")
        legend.append("  ⚡ Всплеск объема", style="dim")
        legend.append("  🔄 Маркетмейкер", style="dim")
        legend.append("  🤖 Классический", style="dim")
        
        return Panel(
            legend, 
            title="[bold yellow]ℹ️ Инфо[/]", 
            border_style="yellow", 
            padding=(1, 2)
        )
    
    def _create_layout(self) -> Layout:
        """Создание макета с группировкой"""
        layout = Layout()
        layout.split(
            Layout(name="header", size=9),
            Layout(name="main"),
            Layout(name="footer", size=3)
        )
        
        # Основная часть - группы роботов
        layout["main"].split_row(
            Layout(name="table", ratio=3),
            Layout(name="sidebar", ratio=1)
        )
        
        # Таблица с группами - используем VERTICAL стек
        panels = self._create_group_panels()
        
        if panels:
            # Создаем вертикальную группу
            table_content = Group(*panels)
            layout["table"].update(
                Panel(
                    table_content,
                    border_style="blue",
                    padding=(0, 0),
                    title="[bold cyan]🤖 РОБОТЫ ПО ГРУППАМ[/]",
                    title_align="center"
                )
            )
        else:
            layout["table"].update(
                Panel(
                    Align.center("[dim]⏳ Ожидание данных...[/]"),
                    border_style="blue",
                    padding=(2, 1),
                    title="[bold cyan]🤖 РОБОТЫ ПО ГРУППАМ[/]",
                    title_align="center"
                )
            )
        
        # Боковая панель
        layout["sidebar"].split(
            Layout(name="stats", size=12),
            Layout(name="legend")
        )
        layout["sidebar"]["stats"].update(self._create_stats_panel())
        layout["sidebar"]["legend"].update(self._create_legend())
        
        # Заголовок и подвал
        layout["header"].update(self._create_header())
        layout["footer"].update(self._create_footer())
        
        self._last_layout = layout
        return layout
    
    # ========================================================================
    # АСИНХРОННЫЕ ЗАДАЧИ
    # ========================================================================
    
    async def _run_connector(self):
        """Запуск и поддержка коннектора"""
        try:
            await self.connector.start()
            self.console.print("[green]✅ Коннектор запущен[/]")
            
            while not self._stop_event.is_set():
                await asyncio.sleep(1.0)
                
        except asyncio.CancelledError:
            pass
        except Exception as e:
            self.stats['errors'] += 1
            self.console.print(f"\n[red]❌ Ошибка коннектора: {e}[/]")
        finally:
            if self.connector:
                try:
                    await self.connector.stop()
                except:
                    pass
            self.console.print("[dim]🔌 Коннектор остановлен[/]")
    
    async def _run_updater(self):
        """Запуск обновления интерфейса"""
        with Live(
            self._create_layout(),
            console=self.console,
            refresh_per_second=int(1 / self.config.refresh_rate) if self.config.refresh_rate > 0 else 10,
            screen=True,
            vertical_overflow="crop"
        ) as live:
            self._live = live
            while not self._stop_event.is_set():
                try:
                    live.update(self._create_layout())
                    await asyncio.sleep(self.config.refresh_rate)
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.error(f"Ошибка обновления: {e}")
                    await asyncio.sleep(0.5)
    
    # ========================================================================
    # ЗАПУСК И ОСТАНОВКА
    # ========================================================================
    
    async def start(self):
        """Запуск сканера - ВСЕ 112 ТИКЕРОВ TQBR"""
        self.stats['is_running'] = True
        self.stats['start_time'] = datetime.now()
        self._stop_event.clear()
        
        self.console.clear()
        self.console.print()
        
        # Используем все тикеры TQBR
        tickers = self.config.tickers
        self.console.print(f"[dim]📋 Загружено {len(tickers)} тикеров (TQBR)[/]")
        
        self.connector = AlorConnector(
            tickers=tickers,
            callback=self._on_tick
        )
        
        # Показываем процесс подключения
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            console=self.console,
            transient=True,
        ) as progress:
            task = progress.add_task("🔄 Подключение к Alor API...", total=100)
            
            try:
                connected = await self.connector.connect()
                if connected:
                    progress.update(task, completed=50, description="✅ Подключено, запуск...")
                    
                    await asyncio.sleep(1)
                    
                    connector_task = asyncio.create_task(self._run_connector())
                    update_task = asyncio.create_task(self._run_updater())
                    
                    progress.update(task, completed=100, description="✅ Сканер запущен!")
                    await asyncio.sleep(0.5)
                    
                    try:
                        while not self._stop_event.is_set():
                            await asyncio.sleep(0.5)
                    except asyncio.CancelledError:
                        pass
                    except KeyboardInterrupt:
                        pass
                    finally:
                        self._stop_event.set()
                        
                        for task in [connector_task, update_task]:
                            if task and not task.done():
                                task.cancel()
                                try:
                                    await asyncio.wait_for(task, timeout=3.0)
                                except (asyncio.CancelledError, asyncio.TimeoutError):
                                    pass
                    
                else:
                    progress.update(task, completed=100, description="❌ Ошибка подключения")
                    self.stats['is_running'] = False
                    return
                    
            except Exception as e:
                progress.update(task, completed=100, description=f"❌ Ошибка: {e}")
                self.stats['errors'] += 1
                self.stats['is_running'] = False
                return
        
        # Вывод итогов
        self.console.print("\n[green]✅ Сканер остановлен[/]")
        self.console.print(f"[dim]Всего тиков: {self.stats['ticks']:,}[/]")
        self.console.print(f"[dim]Обнаружено паттернов: {self.stats['patterns']}[/]")
        self.console.print(f"[dim]Время работы: {(datetime.now() - self.stats['start_time']).total_seconds():.1f}с[/]")
    
    async def stop(self):
        """Остановка сканера"""
        self._stop_event.set()
        self.stats['is_running'] = False


# ============================================================================
# ЗАПУСК
# ============================================================================

def main():
    parser = argparse.ArgumentParser(description="Rich Scanner с группировкой роботов")
    parser.add_argument('--tickers', '-t', type=str, help='Тикеры через запятую (по умолчанию все TQBR)')
    parser.add_argument('--limit', '-l', type=int, default=100, help='Максимум роботов на группу')
    parser.add_argument('--no-sound', action='store_true', help='Без звука')
    parser.add_argument('--refresh', type=float, default=0.3, help='Частота обновления (сек)')
    parser.add_argument('--max-ticks', type=int, default=50000, help='Максимум тиков в истории')
    
    args = parser.parse_args()
    
    tickers = None
    if args.tickers:
        tickers = [t.strip().upper() for t in args.tickers.split(',') if t.strip()]
    else:
        # ПО УМОЛЧАНИЮ - ВСЕ 112 ТИКЕРОВ TQBR
        tickers = TICKERS.ALL_TICKERS
    
    config = ScannerConfig(
        tickers=tickers,
        limit=args.limit,
        sound=not args.no_sound,
        refresh_rate=args.refresh,
        max_ticks=args.max_ticks,
    )
    
    scanner = RichScanner(config)
    
    try:
        asyncio.run(scanner.start())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        Console().print(f"\n[red]❌ Ошибка: {e}[/]")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()