"""
connectors/tbank/bridge_controller.py — переключение источников данных.
Взаимоисключение: одновременно работает только один источник (bridge или tbank).
"""
import json
import logging
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent.parent
SETTINGS_FILE = BASE / "detector_settings.json"

_log = logging.getLogger("bridge_controller")


def load_settings() -> dict:
    """Загружает detector_settings.json."""
    if SETTINGS_FILE.exists():
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_settings(data: dict):
    """Сохраняет detector_settings.json."""
    SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get_active_source() -> str:
    """Возвращает текущий источник: 'bridge' или 'tbank'."""
    settings = load_settings()
    return settings.get("active_source", "bridge")


def set_active_source(source: str):
    """
    Переключает источник данных.
    source: 'bridge' или 'tbank'
    """
    if source not in ("bridge", "tbank"):
        raise ValueError(f"Invalid source: {source}. Must be 'bridge' or 'tbank'")

    settings = load_settings()
    old_source = settings.get("active_source", "bridge")

    if old_source == source:
        _log.info(f"Source already set to {source}")
        return

    _log.info(f"Switching source: {old_source} → {source}")

    # Останавливаем старый источник
    if old_source == "bridge":
        stop_bridge()
    elif old_source == "tbank":
        stop_tbank()

    # Запускаем новый источник
    if source == "bridge":
        start_bridge()
    elif source == "tbank":
        start_tbank()

    # Сохраняем настройку
    settings["active_source"] = source
    save_settings(settings)

    _log.info(f"Source switched to {source}")


def start_bridge():
    """Запускает мост CScalp."""
    _log.info("Starting bridge (CScalp)...")
    # TODO: добавить запуск моста через subprocess
    # subprocess.Popen(["python", "connectors/bridge/backend.py"])


def stop_bridge():
    """Останавливает мост CScalp."""
    _log.info("Stopping bridge (CScalp)...")
    # TODO: добавить остановку моста (kill process)


def start_tbank():
    """Запускает стрим Т-Инвестиций."""
    _log.info("Starting T-Bank stream...")
    # TODO: добавить запуск стрима через subprocess
    # subprocess.Popen(["python", "connectors/tbank/stream_client.py"])


def stop_tbank():
    """Останавливает стрим Т-Инвестиций."""
    _log.info("Stopping T-Bank stream...")
    # TODO: добавить остановку стрима (kill process)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python bridge_controller.py <bridge|tbank>")
        sys.exit(1)

    source = sys.argv[1]
    set_active_source(source)
    print(f"Active source: {get_active_source()}")