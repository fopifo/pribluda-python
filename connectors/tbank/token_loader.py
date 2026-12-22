"""
connectors/tbank/token.py — загрузка и валидация токена Т-Инвестиций.
Читает TBANK_TOKEN_READONLY из .env в корне проекта.
"""
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def load_token() -> str:
    """
    Возвращает токен из .env (TBANK_TOKEN_READONLY).
    Пустая строка если не найден или невалиден.
    """
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return ""
    
    try:
        raw = env_path.read_text(encoding="utf-8-sig")
    except Exception:
        return ""
    
    m = re.search(r"^\s*TBANK_TOKEN_READONLY\s*=\s*(.*)$", raw, re.M)
    if not m:
        return ""
    
    token = m.group(1).strip().strip('"').strip("'")
    
    # Валидация: должен начинаться с t. и быть не короче 20 символов
    if not token.startswith("t.") or len(token) < 20:
        return ""
    
    return token


if __name__ == "__main__":
    token = load_token()
    if token:
        print(f"✅ Токен найден: {token[:10]}... (len={len(token)})")
    else:
        print("❌ Токен не найден или невалиден")