"""
connectors/tbank/bridge_controller.py - source switcher (trades stream only).
Does NOT touch the bridge (PbSdkConsole) - bridge stays alive for trading.
Only starts/stops the T-Bank stream and writes active_source flag.
"""
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent.parent
SETTINGS_FILE = BASE / "detector_settings.json"
PYTHONW = Path(sys.executable).with_name("pythonw.exe")
if not PYTHONW.exists():
    PYTHONW = Path(sys.executable)

_log = logging.getLogger("bridge_controller")
if not _log.handlers:
    (BASE / "output").mkdir(exist_ok=True)
    _h = logging.FileHandler(BASE / "output" / "tbank.log", encoding="utf-8")
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"))
    _log.addHandler(_h)
    _log.setLevel(logging.INFO)


def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_settings(data: dict):
    SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get_active_source() -> str:
    return load_settings().get("active_source", "bridge")


def _stream_running() -> bool:
    try:
        import psutil
        for proc in psutil.process_iter(["name", "cmdline"]):
            try:
                name = (proc.info.get("name") or "").lower()
                if name not in ("python.exe", "pythonw.exe"):
                    continue
                cmdline = " ".join(proc.info.get("cmdline") or [])
                if "stream_client.py" in cmdline:
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except ImportError:
        pass
    return False


def start_tbank():
    if _stream_running():
        _log.info("stream already running, skip")
        return True
    stream_path = BASE / "connectors/tbank/stream_client.py"
    if not stream_path.exists():
        _log.error("stream_client.py not found: %s", stream_path)
        return False
    try:
        p = subprocess.Popen(
            [str(PYTHONW), str(stream_path)],
            cwd=str(BASE), env=os.environ.copy(), creationflags=0x00000008,
        )
        _log.info("stream started PID %d", p.pid)
        return True
    except Exception as e:
        _log.error("start_tbank error: %s", e)
        return False


def stop_tbank():
    try:
        import psutil
        killed = False
        for proc in psutil.process_iter(["name", "cmdline"]):
            try:
                name = (proc.info.get("name") or "").lower()
                if name not in ("python.exe", "pythonw.exe"):
                    continue
                cmdline = " ".join(proc.info.get("cmdline") or [])
                if "stream_client.py" in cmdline:
                    proc.terminate()
                    killed = True
                    _log.info("stream terminated PID %d", proc.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        if not killed:
            _log.info("stream not running, nothing to stop")
        return True
    except ImportError:
        _log.error("psutil not installed")
        return False


def set_active_source(source: str):
    if source not in ("bridge", "tbank"):
        raise ValueError(f"Invalid source: {source}")
    settings = load_settings()
    old = settings.get("active_source", "bridge")
    if old == source:
        return
    if source == "tbank":
        ok = start_tbank()
        if not ok:
            _log.error("failed to start tbank, source NOT switched")
            return
    else:
        stop_tbank()
    settings["active_source"] = source
    save_settings(settings)
    _log.info("source switched: %s -> %s", old, source)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python bridge_controller.py <bridge|tbank>")
        sys.exit(1)
    set_active_source(sys.argv[1])
    print("Active source:", get_active_source())