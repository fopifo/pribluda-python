"""
bot.py вЂ” РњРњР’Р‘ РђРіРµРЅС‚ (v3.34)
- Р¤РёРєСЃ MOEX SSL: РѕС‚РґРµР»СЊРЅР°СЏ СЃРµСЃСЃРёСЏ СЃ ssl=False РґР»СЏ РїСѓР±Р»РёС‡РЅС‹С… РґР°РЅРЅС‹С… ISS.
- Р¤РѕРЅРѕРІС‹Рµ live-РјРёРіР°Р»РєРё РћРўРљР›Р®Р§Р•РќР«. Р”РЅРµРІРЅР°СЏ СЃС‚Р°С‚РёСЃС‚РёРєР° РїРѕ РєРЅРѕРїРєРµ СЂР°Р±РѕС‚Р°РµС‚.
- Kill-switch, watchdog РјРѕСЃС‚Р°, С‚РѕСЂРіРѕРІР»СЏ DRY/LIVE, Р±Р°Р»Р°РЅСЃ lite-СЃС‚РёР»СЊ.
- v3.33: /balance = РѕРґРЅР° РѕР±С‰Р°СЏ = СЃСѓРјРјР° РїРѕ РїР»РѕС‰Р°РґРєР°Рј, cur=ISS last (РєР°Рє Р›Рљ).
- v3.34: РСЃРїСЂР°РІР»РµРЅ СЂР°СЃС‡С‘С‚ PnL С„СЊСЋС‡РµСЂСЃРѕРІ. ISS РѕС‚РґР°С‘С‚ LOTSIZ=None РґР»СЏ RFUD,
         РїРѕСЌС‚РѕРјСѓ РґРѕР±Р°РІР»РµРЅ С„РѕР»Р±СЌРє-СЃР»РѕРІР°СЂСЊ РјРЅРѕР¶РёС‚РµР»РµР№ (CNY=1000 Рё С‚.Рґ.), 
         С‡С‚РѕР±С‹ С†РёС„СЂС‹ Р±РёР»РёСЃСЊ СЃ Р›Рљ.
"""
import asyncio
import aiohttp
import ssl
import os
import sys
import json
import time
import uuid
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

BOT_TOKEN = os.getenv("MAX_BOT_TOKEN", "")
BASE_URL = "https://platform-api2.max.ru"
HEADERS = {"Authorization": BOT_TOKEN}
MOEX_HEADERS = {"User-Agent": "MMVB-Agent-Bot/3.34"}
BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / "data"
MSK = ZoneInfo("Europe/Moscow")

BRIDGE_URL = "http://127.0.0.1:8787"
BRIDGE_TOKEN = os.getenv("BRIDGE_TOKEN", "")

WATCHDOG_STALE_SEC = 60
WATCHDOG_POLL_SEC = 15
WATCHDOG_COOLDOWN_SEC = 300

SPOOF_ENABLED = False
SPOOF_POLL_SEC = 10
SPOOF_ALERT_COOLDOWN_SEC = 300

FUNDING_CLEARING_HOUR = 18
FUNDING_CLEARING_MIN = 50
FUNDING_CHECK_SEC = 60
FUNDING_RETRY_SEC = 1800
_funding_state = {"last_update_date": None, "clearing_done_date": None, "next_retry_ts": 0}

TW_WATCHDOG_SILENT_SEC = 120
TW_WATCHDOG_COOLDOWN_SEC = 600
_tw_watchdog_state = {"last_alert_ts": 0}

TRADE_CONFIG = {
    "MTLR":      {"lots": [1, 99, 100, 200, 300, 500], "label": "рџ”№ MTLR"},
    "MTLRP":     {"lots": [1, 9, 10, 20, 30, 50],     "label": "рџ”№ MTLRP"},
    "CNYRUBF":   {"lots": [1, 2, 5],                  "label": "рџ’± CNYRUBF (РІРµС‡РЅ)"},
    "CNY-12.26": {"lots": [1, 2, 5],                  "label": "рџ’± CNY-12.26 (РєРІР°СЂС‚)"},
}

OWNER_ID = 5135149
SPREAD_THRESHOLD = 3.0
POLL_SEC = 30
ALERT_COOLDOWN_SEC = 600

ISS_SECID = {"CNY-12.26": "CRZ6"}
user_states = {}

LAYOUT_MAP = {
    'Р°': 'a', 'Р±': 'b', 'РІ': 'v', 'Рі': 'g', 'Рґ': 'd', 'Рµ': 'e', 'С‘': 'e',
    'Р¶': 'zh', 'Р·': 'z', 'Рё': 'i', 'Р№': 'y', 'Рє': 'k', 'Р»': 'l', 'Рј': 'm',
    'РЅ': 'n', 'Рѕ': 'o', 'Рї': 'p', 'СЂ': 'r', 'СЃ': 's', 'С‚': 't', 'Сѓ': 'u',
    'С„': 'f', 'С…': 'h', 'С†': 'ts', 'С‡': 'ch', 'С€': 'sh', 'С‰': 'sch', 'СЉ': '',
    'С‹': 'y', 'СЊ': '', 'СЌ': 'e', 'СЋ': 'yu', 'СЏ': 'ya'
}

HELP_TEXT = (
    "РЇ РњРњР’Р‘ РђРіРµРЅС‚ вЂ” РїРѕРјРѕС‰РЅРёРє РґР»СЏ С‚РѕСЂРіРѕРІ РЅР° РњРѕСЃРєРѕРІСЃРєРѕР№ Р‘РёСЂР¶Рµ.\n\n"
    "РљРѕРјР°РЅРґС‹:\n"
    "/start вЂ” РіР»Р°РІРЅРѕРµ РјРµРЅСЋ\n"
    "/quote вЂ” РєРѕС‚РёСЂРѕРІРєР°\n"
    "/positions вЂ” РѕС‚РєСЂС‹С‚С‹Рµ РїРѕР·РёС†РёРё\n"
    "/balance вЂ” С„РёРЅСЂРµР· (РїРѕ Р›Рљ: last, РѕС‚ СЃСЂРµРґРЅРµР№)\n"
    "/arba вЂ” Р°СЂР±РёС‚СЂР°Р¶ + СЃРїСЂРµРґС‹ + С„Р°РЅРґРёРЅРі\n"
    "/funding вЂ” РјРѕР№ С„Р°РЅРґРёРЅРі (С‚РѕРї-10 + РїРѕР·РёС†РёРё)\n"
    "/funding_full вЂ” РІСЃРµ С„Р°РЅРґРёРЅРіРё (63 РёРЅСЃС‚СЂСѓРјРµРЅС‚Р°)\n"
    "/spoof вЂ” РјРёРіР°Р»РєРё (РґРЅРµРІРЅР°СЏ СЃС‚Р°С‚РёСЃС‚РёРєР°)\n"
    "/trade вЂ” С‚РѕСЂРіРѕРІР»СЏ (dry/live)\n"
    "/kill вЂ” рџ›‘ СЃРЅСЏС‚СЊ РІСЃРµ РјРѕРё Р·Р°СЏРІРєРё\n\n"
    "Р¤РѕРЅРѕРІС‹Рµ Р°Р»РµСЂС‚С‹:\n"
    "вЂў |MTLR - MTLRP| >= 3 СЂСѓР±\n"
    "вЂў watchdog РјРѕСЃС‚Р° (РјРѕР»С‡РёС‚ >60СЃ)\n"
    "вЂў Р°РІС‚Рѕ-РѕР±РЅРѕРІР»РµРЅРёРµ С„Р°РЅРґРёРЅРіР° (СЃС‚Р°СЂС‚ + РїРѕСЃР»Рµ РєР»РёСЂРёРЅРіР° 18:50)\n"
    "вЂў TW Watchdog (РЅР°РїРѕРјРёРЅР°РЅРёРµ РѕС‚РєСЂС‹С‚СЊ Р±СЂР°СѓР·РµСЂ, РµСЃР»Рё СЂРѕР±РѕС‚С‹ РЅРµ РїРёС€СѓС‚СЃСЏ)"
)

MAIN_MENU = [
    {"type": "inline_keyboard", "payload": {"buttons": [
        [{"type": "callback", "text": "рџ“Љ РљРѕС‚РёСЂРѕРІРєР°", "payload": "cmd_quote"},
         {"type": "callback", "text": "вљ–пёЏ РђСЂР±РёС‚СЂР°Р¶", "payload": "cmd_arba"}],
        [{"type": "callback", "text": "рџ“Њ РџРѕР·РёС†РёРё", "payload": "cmd_positions"},
         {"type": "callback", "text": "рџ’° Р‘Р°Р»Р°РЅСЃ", "payload": "cmd_balance"}],
        [{"type": "callback", "text": "рџ›’ РўРѕСЂРіРѕРІР»СЏ", "payload": "cmd_trade"},
         {"type": "callback", "text": "рџ•µпёЏ РњРёРіР°Р»РєРё", "payload": "cmd_spoof"}],
        [{"type": "callback", "text": "рџ›‘ РЎРЅСЏС‚СЊ РІСЃРµ Р·Р°СЏРІРєРё", "payload": "cmd_kill"},
         {"type": "callback", "text": "вќ“ РЎРїСЂР°РІРєР°", "payload": "cmd_help"}]
    ]}}
]

ARBA_MENU = [
    {"type": "inline_keyboard", "payload": {"buttons": [
        [{"type": "callback", "text": "рџ”№ MTLR / MTLRP", "payload": "cmd_arba_mtlr"},
         {"type": "callback", "text": "рџ’± CNYRUBF / РљРІР°СЂС‚.", "payload": "cmd_arba_cny"}],
        [{"type": "callback", "text": "вњЌпёЏ РЎРІРѕРё С‚РёРєРµСЂС‹", "payload": "cmd_arba_manual"},
         {"type": "callback", "text": "рџ’° РњРѕР№ С„Р°РЅРґРёРЅРі", "payload": "cmd_arba_funding"}],
        [{"type": "callback", "text": "рџ“‹ Р’СЃРµ С„Р°РЅРґРёРЅРіРё", "payload": "cmd_arba_funding_full"},
         {"type": "callback", "text": "в—ЂпёЏ РќР°Р·Р°Рґ", "payload": "cmd_back"}]
    ]}}
]

TAG_RU = {
    "FLASH": "СЃС‚Р°РІРёС‚ РєСЂСѓРїРЅСѓСЋ Р·Р°СЏРІРєСѓ Рё Р±С‹СЃС‚СЂРѕ СЃРЅРёРјР°РµС‚ (РєР»Р°СЃСЃРёС‡РµСЃРєРёР№ СЃРїСѓС„РёРЅРі)",
    "PULL": "РґРµСЂР¶РёС‚ РєСЂСѓРїРЅСѓСЋ Р·Р°СЏРІРєСѓ Рё РєСЂР°С‚РєРѕРІСЂРµРјРµРЅРЅРѕ СѓР±РёСЂР°РµС‚ РµС‘",
    "MID": "РґРµСЂР¶РёС‚ Р·Р°СЏРІРєСѓ РїСЂРёРјРµСЂРЅРѕ РїРѕР»РѕРІРёРЅСѓ РїРµСЂРёРѕРґР°",
}

def fix_layout(text: str) -> str:
    return "".join(LAYOUT_MAP.get(c, c) for c in text.lower()).upper().strip()

def human_sec(s):
    if s is None: return "?"
    return f"{int(s // 60)}Рј{int(s % 60)}СЃ" if s >= 60 else f"{s:.0f}СЃ"

def platform_of(sym):
    if sym in ("CNYRUB_TOM", "CNY000000TOD") or sym.endswith("_TOM") or sym.endswith("TOD"): return "Р’Р°Р»СЋС‚Р°"
    if sym == "CNYRUBF" or sym.startswith("CNY-"): return "Р¤СЊСЋС‡РµСЂСЃС‹"
    return "РђРєС†РёРё"

def board_of(sym):
    p = platform_of(sym)
    return "RFUD" if p == "Р¤СЊСЋС‡РµСЂСЃС‹" else ("CETS" if p == "Р’Р°Р»СЋС‚Р°" else "TQBR")

def iss_ticker(sym):
    return ISS_SECID.get(sym, sym)

def create_ssl_context():
    ctx = ssl.create_default_context()
    certs_dir = os.path.join(os.path.dirname(__file__), "certs")
    for name in ("russian_trusted_root_ca.pem", "russian_trusted_sub_ca.pem"):
        p = os.path.join(certs_dir, name)
        if os.path.exists(p):
            try: ctx.load_verify_locations(p)
            except Exception: pass
    return ctx

def read_bridge_state():
    p = DATA_DIR / "bridge_state.json"
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return None

def format_positions(state):
    if not state: return "вљ пёЏ РњРѕСЃС‚ РЅРµ РѕС‚РґР°С‘С‚ СЃРѕСЃС‚РѕСЏРЅРёРµ."
    syms = state.get("symbols", {})
    open_syms = {s: i for s, i in syms.items() if i.get("position", 0) != 0}
    age = (time.time() * 1000 - state.get("updated_ms", 0)) / 1000
    if not open_syms: return f"рџ“Њ РћС‚РєСЂС‹С‚С‹С… РїРѕР·РёС†РёР№ РЅРµС‚. (РѕР±РЅРѕРІР»РµРЅРѕ {age:.0f}СЃ)"

    def leg(s):
        i = open_syms[s]
        p = i["position"]
        side = "Р»РѕРЅРі" if p > 0 else "С€РѕСЂС‚"
        return f"   {s}: {side} {abs(p):g} @ {i.get('pos_price', 0):g}"

    def mid(s):
        i = syms.get(s, {})
        bb = i.get("best_bid", 0); ba = i.get("best_ask", 0)
        return (bb + ba) / 2 if bb > 0 and ba > 0 else None

    lines = [f"рџ“Њ **РћС‚РєСЂС‹С‚С‹Рµ РїРѕР·РёС†РёРё** (РѕР±РЅРѕРІР»РµРЅРѕ {age:.0f}СЃ)\n"]
    mech = [s for s in ("MTLR", "MTLRP") if s in open_syms]
    if mech:
        lines.append("рџ”№ **РњРµС‡РµР»**")
        lines += [leg(s) for s in mech]
        a, b = mid("MTLR"), mid("MTLRP")
        if a and b: lines.append(f"   СЃРїСЂРµРґ MTLRв€’MTLRP: {a - b:+.2f}")
        lines.append("")
    cny = [s for s in open_syms if s == "CNYRUBF" or s.startswith("CNY-")]
    if cny:
        lines.append("рџ’± **Р®Р°РЅСЊ**")
        lines += [leg(s) for s in sorted(cny)]
        perp = mid("CNYRUBF")
        q = [mid(s) for s in sorted(cny) if s.startswith("CNY-")]
        if perp and q and q[0]: lines.append(f"   СЃРїСЂРµРґ РєРІР°СЂС‚в€’РІРµС‡РЅ: {q[0] - perp:+.4f}")
        lines.append("")
    for s in sorted([s for s in open_syms if s not in mech and s not in cny]):
        lines.append(leg(s).strip())
    return "\n".join(lines).rstrip()

async def format_balance(session, state):
    """v3.34: РѕРґРЅР° РѕР±С‰Р°СЏ СЃС‚СЂРѕРєР° = СЃСѓРјРјР° РРўРћР“Рћ РїРѕ РїР»РѕС‰Р°РґРєР°Рј; cur = ISS LAST; 
    РґРѕР±Р°РІР»РµРЅ С„РѕР»Р±СЌРє-РјРЅРѕР¶РёС‚РµР»СЊ РґР»СЏ С„СЊСЋС‡РµСЂСЃРѕРІ, С‚.Рє. ISS РѕС‚РґР°С‘С‚ LOTSIZ=None."""
    if not state: return "вљ пёЏ РњРѕСЃС‚ РЅРµ РѕС‚РґР°С‘С‚ СЃРѕСЃС‚РѕСЏРЅРёРµ."
    age = (time.time() * 1000 - state.get("updated_ms", 0)) / 1000
    syms = state.get("symbols", {})
    fin = state.get("fin", {})
    lines = [f"рџ’° **Р¤РёРЅСЂРµР· РїРѕ РїРѕР·РёС†РёСЏРј (РѕС‚ СЃСЂРµРґРЅРµР№, РєР°Рє РІ Р›Рљ)** (РјРѕСЃС‚ {age:.0f}СЃ)\n"]
    plats = {}
    
    # Р¤РѕР»Р±СЌРє-РјРЅРѕР¶РёС‚РµР»Рё РґР»СЏ С„СЊСЋС‡РµСЂСЃРѕРІ, РµСЃР»Рё ISS РѕС‚РґР°С‘С‚ LOTSIZ=None
    futures_mult = {
        "CNYRUBF": 1000, "CNY-12.26": 1000, "CNY-03.25": 1000,
        "Si": 1000, "BR": 10, "RTS": 15, "SBERF": 10
    }

    for s, i in syms.items():
        pos = i.get("position", 0)
        realized = i.get("realized", 0.0) or 0.0
        avg = i.get("avg_entry") or i.get("pos_price") or 0
        bb, ba = i.get("best_bid", 0) or 0, i.get("best_ask", 0) or 0
        d, _ = await get_moex_data(session, iss_ticker(s), board_of(s))
        if not d: continue
        cur = d.get("last")
        if cur is None and bb and ba:
            cur = (bb + ba) / 2
        if cur is None or avg <= 0: continue
        if pos == 0 and abs(realized) < 0.005: continue
        
        minstep = d.get("minstep")
        lotsize = d.get("lotsize")
        
        # Р•СЃР»Рё lotsize None (С„СЊСЋС‡РµСЂСЃС‹), Р±РµСЂС‘Рј РёР· СЃР»РѕРІР°СЂСЏ, РёРЅР°С‡Рµ 1
        if lotsize is None:
            lotsize = futures_mult.get(s, 1)
            
        if not minstep:
            plats.setdefault(platform_of(s), []).append((s, pos, avg, cur, None, None, realized))
            continue
            
        sign = 1 if pos > 0 else -1
        pts = (cur - avg) / minstep * sign
        rub = realized + (cur - avg) * pos * lotsize
        plats.setdefault(platform_of(s), []).append((s, pos, avg, cur, pts, rub, realized))
        
    grand = 0.0
    for plat in ("РђРєС†РёРё", "Р¤СЊСЋС‡РµСЂСЃС‹", "Р’Р°Р»СЋС‚Р°"):
        rows = plats.get(plat)
        if not rows: continue
        lines.append(f"**{plat}**")
        sub = 0.0
        for s, pos, avg, cur, pts, rub, realized in sorted(rows):
            if rub is None:
                lines.append(f"   вљЄ {s}: РїРѕР· {pos:+g} @ {avg:g} | РЅРµС‚ С€Р°РіР° ISS")
                continue
            sub += rub
            e = "рџџў" if rub >= 0 else "рџ”ґ"
            lines.append(f"   {e} {s}: РїРѕР· {pos:+g} @ {avg:g}в†’{cur:g} | {pts:+.1f}Рї | **{rub:+,.2f} в‚Ѕ**")
        lines.append(f"   РРўРћР“Рћ {plat}: **{sub:+,.2f} в‚Ѕ**\n")
        grand += sub
        
    ge = "рџџў" if grand >= 0 else "рџ”ґ"
    lines.append(f"рџ’µ **РћР‘Р©РР™ РРўРћР“ РїРѕ РІСЃРµРј РїР»РѕС‰Р°РґРєР°Рј: {ge} {grand:+,.2f} в‚Ѕ**")
    if fin:
        lines.append("\n_Р”Р°РЅРЅС‹Рµ РїСЂРёРІРѕРґР° (РєРѕРјРёСЃСЃРёРё/Р°РєС‚РёРІС‹):_")
        ct = 0.0
        for slot, d in fin.items():
            c = d.get("Commission", 0.0); ct += c
            lines.append(f"   {slot}: РєРѕРјРёСЃСЃРёСЏ {c:,.2f} в‚Ѕ | Р°РєС‚РёРІРѕРІ {d.get('TotalAssets', 0):,.0f} в‚Ѕ | СЃРІРѕР±РѕРґРЅРѕ {d.get('FreeAssets', 0):,.0f} в‚Ѕ")
        lines.append(f"   РљРѕРјРёСЃСЃРёСЏ РІСЃРµРіРѕ: {ct:,.2f} в‚Ѕ")
    lines.append("\n_Р¤РёРЅСЂРµР· = СЂРµР°Р»РёР·РѕРІР°РЅРЅС‹Р№ + (РїРѕСЃР»РµРґРЅСЏСЏ С†РµРЅР° в€’ СЃСЂРµРґРЅСЏСЏ РІС…РѕРґР°) Г— РїРѕР·РёС†РёСЏ Г— СЂР°Р·РјРµСЂ РєРѕРЅС‚СЂР°РєС‚Р°. РЎРѕРІРїР°РґР°РµС‚ РїРѕ РјРµС‚РѕРґРѕР»РѕРіРёРё СЃ В«Р¤РёРЅ.СЂРµР·.В» РІ Р›Рљ._")
    return "\n".join(lines)

def format_spoof(data):
    lines = ["рџ•µпёЏ **РњРёРіР°Р»РєРё вЂ” РґРЅРµРІРЅР°СЏ СЃС‚Р°С‚РёСЃС‚РёРєР°**", ""]
    cands = data.get("candidates", [])
    if not cands:
        lines.append("РЎРµР№С‡Р°СЃ СЏРІРЅС‹С… СЂРѕР±РѕС‚РѕРІ-В«РјРёРіР°Р»РѕРєВ» РЅРµ РІРёРґРЅРѕ.")
        lines.append("")
    else:
        for c in cands[:4]:
            if c["side"] == "bids":
                head = f"рџџўв¬†пёЏ **{c['sym']}** вЂ” РџРћР”Р”Р•Р Р–РљРђ (РєСЂСѓРїРЅС‹Рµ РїРѕРєСѓРїРєРё) РїРѕ {c['price']}"
            else:
                head = f"рџ”ґв¬‡пёЏ **{c['sym']}** вЂ” РЎРћРџР РћРўРР’Р›Р•РќРР• (РєСЂСѓРїРЅС‹Рµ РїСЂРѕРґР°Р¶Рё) РїРѕ {c['price']}"
            lines.append(head)
            lines.append(f"   РџРѕРІС‚РѕСЂСЏРµС‚ РєР°Р¶РґС‹Рµ ~{human_sec(c['period_s'])}; Р·Р°РјРµС‡РµРЅРѕ С†РёРєР»РѕРІ: {c['n']}, СЂРµРіСѓР»СЏСЂРЅРѕСЃС‚СЊ {c['reg']:.0%}.")
            lines.append(f"   Р”РµСЂР¶РёС‚ Р·Р°СЏРІРєСѓ ~{human_sec(c['life_s'])}. {TAG_RU.get(c['tag'], c['tag'])}.")
            lines.append("")
    act = data.get("activity", {})
    if act:
        top = sorted(act.items(), key=lambda kv: -kv[1]["rate"])[:3]
        lines.append("рџ“€ РђРєС‚РёРІРЅРѕСЃС‚СЊ СЂС‹РЅРєР°: " + "; ".join(f"{s} {v['rate']}/СЃ" for s, v in top))
    lines.append("\n_рџџўв¬†пёЏ РїРѕРґРґРµСЂР¶РєР° = С†РµРЅР° СЃРєРѕСЂРµРµ РѕС‚СЃРєРѕС‡РёС‚ Р’Р’Р•Р РҐ; рџ”ґв¬‡пёЏ СЃРѕРїСЂРѕС‚РёРІР»РµРЅРёРµ = СЃРєРѕСЂРµРµ Р’РќРР—._")
    lines.append("_Р¤РѕРЅРѕРІС‹Рµ live-РјРёРіР°Р»РєРё РѕС‚РєР»СЋС‡РµРЅС‹._")
    return "\n".join(lines)

def _load_funding():
    today = datetime.now(MSK).date().isoformat()
    f = DATA_DIR / f"funding_{today}.json"
    if not f.exists():
        return None, f"вљ пёЏ РќРµС‚ С„Р°Р№Р»Р° С„Р°РЅРґРёРЅРіР° Р·Р° СЃРµРіРѕРґРЅСЏ.\n\nР‘РѕС‚ РѕР±РЅРѕРІРёС‚ РµРіРѕ СЃР°Рј РїРѕСЃР»Рµ РєР»РёСЂРёРЅРіР° (18:50 РњРЎРљ).\nРР»Рё РІСЂСѓС‡РЅСѓСЋ: `python tools/funding_scraper.py`"
    try:
        with open(f, encoding="utf-8") as fh:
            return json.load(fh), None
    except Exception as e:
        return None, f"вќЊ РћС€РёР±РєР° С‡С‚РµРЅРёСЏ С„Р°РЅРґРёРЅРіР°: {e}"

def format_funding():
    data, err = _load_funding()
    if err: return err
    today = datetime.now(MSK).date().isoformat()
    funding = data.get("funding", {})
    state = read_bridge_state()
    src = "live РёР· РјРѕСЃС‚Р°"
    live = {}
    if state:
        for s, i in (state.get("symbols") or {}).items():
            p = i.get("position", 0)
            if p:
                live[s] = p
    if not live:
        src = "РёР· С„Р°Р№Р»Р° (РјРѕСЃС‚ РЅРµРґРѕСЃС‚СѓРїРµРЅ)"
        live = {t: (mp.get("position") or 0) for t, mp in (data.get("my_positions") or {}).items()}
    lines = [f"рџ’° **РњРѕР№ С„Р°РЅРґРёРЅРі** ({today})", ""]
    rows = sorted(funding.items(),
                  key=lambda kv: (kv[1].get("settled_rub") is None, -(kv[1].get("settled_rub") or 0)))[:10]
    lines.append("**РўРѕРї-10 РёС‚РѕРіРѕРІС‹Р№ С„Р°РЅРґРёРЅРі (Р·Р° РєРѕРЅС‚СЂР°РєС‚):**")
    lines.append("```text")
    for t, v in rows:
        lot = v.get("lot") or 0
        s = v.get("settled_rub")
        pc = f"{s * lot:+.2f} в‚Ѕ" if (s is not None and lot) else "вЂ”"
        lines.append(f"{t:<10} {v.get('settled', 'вЂ”'):>12} Г— Р»РѕС‚ {lot:<4} = {pc}")
    lines.append("```")
    lines.append("")
    lines.append(f"**рџ“Љ РњРѕРё РїРѕР·РёС†РёРё** (РїРѕР·РёС†РёСЏ {src}; С€РѕСЂС‚ РїРѕР»СѓС‡Р°РµС‚ РїСЂРё +С„Р°РЅРґРёРЅРіРµ):")
    tot = 0.0
    shown = 0
    for t in sorted(live):
        pos = live[t]
        v = funding.get(t)
        if not v:
            continue
        lot = v.get("lot") or 0
        s = v.get("settled_rub")
        if s is None or not lot:
            continue
        money = -pos * lot * s
        tot += money
        shown += 1
        fpl_lot = s * lot
        e = "рџџў" if money >= 0 else "рџ”ґ"
        lines.append(f"   {e} {t}: РїРѕР· {pos:+g} | С„Р°РЅРґРёРЅРі/Р»РѕС‚ **{fpl_lot:+.4f} в‚Ѕ** в†’ **{money:+.2f} в‚Ѕ**")
    if shown:
        te = "рџџў" if tot >= 0 else "рџ”ґ"
        lines.append(f"\n   **РРўРћР“Рћ: {te} {tot:+.2f} в‚Ѕ**")
        lines.append("\n_Р”РµРЅСЊРіРё = РїСЂРѕРіРЅРѕР· РЅР° Р±Р»РёР¶Р°Р№С€РёР№ РєР»РёСЂРёРЅРі РїРѕ РїРѕСЃР»РµРґРЅРµР№ РёС‚РѕРіРѕРІРѕР№ СЃС‚Р°РІРєРµ Рё РўР•РљРЈР©Р•Р™ РїРѕР·РёС†РёРё._")
        lines.append("_Р¤Р°РєС‚ РЅР°С‡РёСЃР»РµРЅРёСЏ Р·Р° РїСЂРѕС€Р»С‹Р№ РєР»РёСЂРёРЅРі = СЃС‚Р°РІРєР° Г— РїРѕР·РёС†РёСЏ РЅР° 18:50 (СЃРЅР°РїС€РѕС‚).")
    else:
        lines.append("\n_РћС‚РєСЂС‹С‚С‹С… РїРѕР·РёС†РёР№ РїРѕ РІРµС‡РЅРёРєР°Рј РЅРµС‚._")
    lines.append("\n_РћР±РЅРѕРІРёС‚СЊ: Р±РѕС‚ СЃР°Рј РїРѕСЃР»Рµ РєР»РёСЂРёРЅРіР°. РџРѕР»РЅС‹Р№ СЃРїРёСЃРѕРє: рџ“‹ Р’СЃРµ С„Р°РЅРґРёРЅРіРё._")
    return "\n".join(lines)

def format_funding_full():
    data, err = _load_funding()
    if err: return err
    today = datetime.now(MSK).date().isoformat()
    funding = data.get("funding", {})
    rows = sorted(funding.items(),
                  key=lambda kv: (kv[1].get("settled_rub") is None, -(kv[1].get("settled_rub") or 0)))
    lines = [f"рџ“‹ **Р’РЎР• С„Р°РЅРґРёРЅРіРё РІРµС‡РЅС‹С… С„СЊСЋС‡РµСЂСЃРѕРІ** ({today}), РІСЃРµРіРѕ {len(rows)}", ""]
    lines.append("```text")
    lines.append(f"{'РўРРљР•Р ':<10} {'Р›РћРў':>5} {'РРўРћР“Г—Р›РћРў':>10}")
    lines.append("-" * 27)
    for t, v in rows:
        lot = v.get("lot") or 0
        s = v.get("settled_rub")
        pc = f"{s * lot:+.2f}" if (s is not None and lot) else "вЂ”"
        lines.append(f"{t:<10} {lot:>5} {pc:>10}")
    lines.append("```")
    lines.append("\n_Р—РЅР°С‡РµРЅРёСЏ РІ в‚Ѕ Р·Р° 1 РєРѕРЅС‚СЂР°РєС‚. РћР±РЅРѕРІР»РµРЅРёРµ: Р±РѕС‚ СЃР°Рј РїРѕСЃР»Рµ РєР»РёСЂРёРЅРіР° (18:50)._")
    return "\n".join(lines)

async def run_funding_scraper(session):
    print("[FUNDING] Р·Р°РїСѓСЃРєР°СЋ Р°РІС‚Рѕ-РѕР±РЅРѕРІР»РµРЅРёРµ С„Р°РЅРґРёРЅРіР°...")
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(BASE / "tools" / "funding_scraper.py"),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, cwd=str(BASE))
        out, _ = await proc.communicate()
        txt = out.decode("utf-8", "ignore")
        ok = "[OK]" in txt
        print(f"[FUNDING] СЃРєСЂР°РїРїРµСЂ Р·Р°РІРµСЂС€С‘РЅ, ok={ok}")
        return ok
    except Exception as e:
        print(f"[FUNDING] РѕС€РёР±РєР° СЃРєСЂР°РїРїРµСЂР°: {e}")
        return False

async def funding_updater(session):
    while True:
        try:
            now_dt = datetime.now(MSK)
            today = now_dt.date().isoformat()
            after_clearing = (now_dt.hour > FUNDING_CLEARING_HOUR) or (now_dt.hour == FUNDING_CLEARING_HOUR and now_dt.minute >= FUNDING_CLEARING_MIN)
            need = False
            fpath = DATA_DIR / f"funding_{today}.json"
            if not fpath.exists():
                need = True
            elif after_clearing and _funding_state.get("clearing_done_date") != today:
                need = True
            if need and time.time() >= _funding_state.get("next_retry_ts", 0):
                ok = await run_funding_scraper(session)
                if ok:
                    _funding_state["last_update_date"] = today
                    if after_clearing:
                        _funding_state["clearing_done_date"] = today
                    _funding_state["next_retry_ts"] = 0
                else:
                    _funding_state["next_retry_ts"] = time.time() + FUNDING_RETRY_SEC
        except Exception as e:
            print(f"[FUNDING] updater error: {e}")
        await asyncio.sleep(FUNDING_CHECK_SEC)

async def tw_watchdog(session):
    while True:
        try:
            now_dt = datetime.now(MSK)
            if 10 <= now_dt.hour < 19 or (now_dt.hour == 19 and now_dt.minute == 0):
                today = now_dt.date().isoformat()
                fname = f"tw_robots_{today}.jsonl"
                fpath = DATA_DIR / fname
                is_silent = False
                if not fpath.exists():
                    is_silent = True
                else:
                    age = time.time() - os.path.getmtime(fpath)
                    if age > TW_WATCHDOG_SILENT_SEC:
                        is_silent = True
                if is_silent and (time.time() - _tw_watchdog_state["last_alert_ts"]) > TW_WATCHDOG_COOLDOWN_SEC:
                    msg = (
                        "вљ пёЏ **Р’РЅРёРјР°РЅРёРµ: T-Widgets РЅРµ РїРёС€РµС‚ СЂРѕР±РѕС‚РѕРІ!**\n\n"
                        "РџСЂРѕРІРµСЂСЊС‚Рµ:\n"
                        "1. Р‘СЂР°СѓР·РµСЂ РѕС‚РєСЂС‹С‚ СЃ РІРєР»Р°РґРєРѕР№ С‚РµСЂРјРёРЅР°Р»Р°.\n"
                        "2. Р Р°СЃС€РёСЂРµРЅРёРµ 'Pribluda TW Intercept' РІРєР»СЋС‡РµРЅРѕ.\n"
                        "3. РќР°Р¶Р°С‚Р° РєРЅРѕРїРєР° 'Р Р°Р·СЂРµС€РёС‚СЊ' РїСЂРё Р·Р°РїСЂРѕСЃРµ РґРѕСЃС‚СѓРїР°.\n\n"
                        "Р‘РµР· СЌС‚РѕРіРѕ СЌС‚Р°Р»РѕРЅ РґР»СЏ РґРµС‚РµРєС‚РѕСЂР° РЅРµ СЃРѕР±РёСЂР°РµС‚СЃСЏ."
                    )
                    await send_message(session, msg, user_id=OWNER_ID)
                    _tw_watchdog_state["last_alert_ts"] = time.time()
        except Exception as e:
            print(f"[TW WATCHDOG ERROR] {e}")
        await asyncio.sleep(60)

async def api_get(session, path, params=None):
    async with session.get(BASE_URL + path, headers=HEADERS, params=params) as resp:
        try: return resp.status, await resp.json()
        except: return resp.status, {"raw": await resp.text()}

async def send_message(session, text, user_id=None, chat_id=None, attachments=None):
    params = {"user_id": int(user_id)} if user_id is not None else {"chat_id": int(chat_id)}
    payload = {"text": str(text), "format": "markdown"}
    if attachments: payload["attachments"] = attachments
    async with session.post(BASE_URL + "/messages", headers=HEADERS, params=params, json=payload) as resp:
        status = resp.status
        try: data = await resp.json()
        except: data = {"raw": await resp.text()}
        if status != 200 or data.get("success") is False:
            print(f"[SEND ERROR] status={status} resp={data}")
        return data

async def answer_callback(session, callback_id: str):
    async with session.post(BASE_URL + "/answers", headers=HEADERS, json={"callback_id": str(callback_id)}) as resp:
        return await resp.json()

def fmt_val(v):
    if v is None: return "Рќ/Р”"
    if v >= 1_000_000_000: return f"{v / 1_000_000_000:.2f} РјР»СЂРґ в‚Ѕ"
    if v >= 1_000_000: return f"{v / 1_000_000:.2f} РјР»РЅ в‚Ѕ"
    return f"{v:,.0f} в‚Ѕ"

async def get_moex_data(session_moex, ticker: str, board: str = "TQBR"):
    engine = "stock" if board in ["TQBR", "CETS"] else "futures"
    market = "shares" if board == "TQBR" else ("selt" if board == "CETS" else "forts")
    url = f"https://iss.moex.com/iss/engines/{engine}/markets/{market}/boards/{board}/securities/{ticker}.json"
    params = {
        "iss.only": "marketdata,securities",
        "marketdata.columns": "SECID,LAST,LOW,HIGH,VALTODAY,SWAPRATE,SWAPRATE_CURR,SETTLEPRICE",
        "securities.columns": "SECID,PREVWAPRICE,PREVPRICE,PREVSETTLE,LOTSIZE,MINSTEP"
    }
    try:
        async with session_moex.get(url, params=params, headers=MOEX_HEADERS) as resp:
            if resp.status != 200: return None, f"вќЊ РћС€РёР±РєР° Р±РёСЂР¶Рё ({resp.status})"
            data = await resp.json()
            md = data.get("marketdata", {}); md_rows = md.get("data", [])
            last = low = high = val = swap = swap_curr = settle = None
            if md_rows:
                q = dict(zip(md.get("columns", []), md_rows[0]))
                last = q.get("LAST"); low = q.get("LOW"); high = q.get("HIGH")
                val = q.get("VALTODAY"); swap = q.get("SWAPRATE"); swap_curr = q.get("SWAPRATE_CURR")
                settle = q.get("SETTLEPRICE")
            sec = data.get("securities", {}); sec_rows = sec.get("data", [])
            prev = prev_settle = lotsize = minstep = None
            if sec_rows:
                sq = dict(zip(sec.get("columns", []), sec_rows[0]))
                prev = sq.get("PREVWAPRICE") or sq.get("PREVPRICE")
                prev_settle = sq.get("PREVSETTLE")
                lotsize = sq.get("LOTSIZE")
                minstep = sq.get("MINSTEP")
            if last is not None:
                change_abs = last - prev if prev else 0
                change_pct = (change_abs / prev * 100) if prev else 0
                arrow = "рџџў" if change_abs >= 0 else "рџ”ґ"
                price_str = f"**{last}** в‚Ѕ"
                note = ""
            elif prev is not None:
                price_str = f"**{prev}** в‚Ѕ"
                note = "\n_(вљ пёЏ РЎРµСЃСЃРёСЏ Р·Р°РєСЂС‹С‚Р°)_"
                arrow = ""; change_pct = 0
            else:
                return None, f"вљ пёЏ РџРѕ **{ticker}** РЅРµС‚ РґР°РЅРЅС‹С…."
            text = (f"рџ“Љ **{ticker}** ({board})\n\n"
                    f"рџ’° Р¦РµРЅР°: {price_str}  {arrow} {change_pct:+.2f}%{note}\n"
                    f"рџ“‰ РњРёРЅ: {low if low is not None else 'Рќ/Р”'} в‚Ѕ  |  рџ“€ РњР°РєСЃ: {high if high is not None else 'Рќ/Р”'} в‚Ѕ\n"
                    f"рџ’µ РћР±РѕСЂРѕС‚: {fmt_val(val)}")
            return {"last": last, "prev": prev, "prev_settle": prev_settle, "swap": swap,
                    "swap_curr": swap_curr, "settle": settle, "lotsize": lotsize, "minstep": minstep}, text
    except Exception as e:
        print(f"[MOEX ERROR] {e}")
        return None, f"вќЊ РћС€РёР±РєР°: {e}"

async def get_price(session_moex, ticker, board="TQBR"):
    d, _ = await get_moex_data(session_moex, ticker, board)
    return (d["last"] or d["prev"]) if d else None

async def get_nearest_cny_futures(session_moex):
    url = "https://iss.moex.com/iss/engines/futures/markets/forts/boards/RFUD/securities.json?iss.only=securities&securities.columns=SECID,SECNAME,LASTTRADEDATE"
    try:
        async with session_moex.get(url, headers=MOEX_HEADERS) as resp:
            data = await resp.json()
            rows = data.get("securities", {}).get("data", [])
            cols = data.get("securities", {}).get("columns", [])
            active = []; today = datetime.now().date()
            for row in rows:
                d = dict(zip(cols, row))
                secid = str(d.get("SECID", ""))
                if secid.startswith("CR") and len(secid) <= 5 and secid not in ["CRCLF", "CRDOF", "CRWDF", "CRWVF"]:
                    try:
                        ltd = datetime.strptime(d.get("LASTTRADEDATE", "2100-01-01"), "%Y-%m-%d").date()
                        if ltd >= today: active.append((secid, ltd, d.get("SECNAME")))
                    except ValueError: continue
            if not active: return None, "РќРµ РЅР°Р№РґРµРЅРѕ РєРІР°СЂС‚Р°Р»СЊРЅС‹С… С„СЊСЋС‡РµСЂСЃРѕРІ РЅР° СЋР°РЅСЊ."
            active.sort(key=lambda x: x[1])
            n = active[0]
            return n[0], f"{n[0]} (СЌРєСЃРї: {n[1].strftime('%d.%m.%Y')})"
    except Exception as e:
        return None, f"РћС€РёР±РєР°: {e}"

async def spreads_text(session_moex):
    m1 = await get_price(session_moex, "MTLR")
    m2 = await get_price(session_moex, "MTLRP")
    cny = await get_price(session_moex, "CNYRUBF", "RFUD")
    qt, _ = await get_nearest_cny_futures(session_moex)
    q = await get_price(session_moex, qt, "RFUD") if qt else None
    lines = ["рџ“ђ **РЎРїСЂРµРґС‹ СЃРµР№С‡Р°СЃ:**"]
    if m1 is not None and m2 is not None: lines.append(f"рџ”№ РњРµС‡РµР» MTLRв€’MTLRP: **{m1 - m2:+.2f} в‚Ѕ**")
    if q is not None and cny is not None: lines.append(f"рџ’± Р®Р°РЅСЊ РєРІР°СЂС‚в€’РІРµС‡РЅ: **{q - cny:+.4f} в‚Ѕ**")
    return "\n".join(lines)

async def get_cny_arbitrage(session_moex):
    perp, pt = await get_moex_data(session_moex, "CNYRUBF", "RFUD")
    if perp is None: return f"вљ пёЏ РќРµ СѓРґР°Р»РѕСЃСЊ РїРѕР»СѓС‡РёС‚СЊ CNYRUBF.\n{pt}"
    qt, qn = await get_nearest_cny_futures(session_moex)
    if not qt: return f"вљ пёЏ {qn}"
    qd, qt2 = await get_moex_data(session_moex, qt, "RFUD")
    if qd is None: return f"вљ пёЏ РќРµ СѓРґР°Р»РѕСЃСЊ РїРѕР»СѓС‡РёС‚СЊ {qt}.\n{qt2}"
    p = perp["last"] or perp["settle"] or perp["prev"]
    q = qd["last"] or qd["settle"] or qd["prev"]
    lot = perp.get("lotsize", 1000) # Р¤РѕР»Р±СЌРє РґР»СЏ С„СЊСЋС‡РµСЂСЃРѕРІ
    spread = q - p if (q and p) else None
    spread_str = f"**{spread:.4f} в‚Ѕ**" if spread is not None else "Рќ/Р”"
    swap = perp.get("swap_curr") or perp.get("swap")
    funding = f"**{swap * lot:.2f} в‚Ѕ** (СЃС‚Р°РІРєР° {swap})" if swap is not None else "Рќ/Р”"
    return (f"рџ’± **Р®Р°РЅСЊ: РІРµС‡РЅС‹Р№ vs РєРІР°СЂС‚Р°Р»СЊРЅС‹Р№**\n\n"
            f"рџ”„ CNYRUBF (Р»РѕС‚={lot}): **{p}** в‚Ѕ\n   Р¤Р°РЅРґРёРЅРі/Р»РѕС‚: {funding}\n\n"
            f"рџ“… {qt} ({qn}): **{q}** в‚Ѕ\n\n"
            f"рџ“Џ РЎРїСЂРµРґ (РєРІР°СЂС‚в€’РІРµС‡РЅ): {spread_str}")

async def run_spoof(session, user_id):
    await send_message(session, "вЏі РЎРєР°РЅРёСЂСѓСЋ СЃС‚Р°РєР°РЅ (~5СЃ)...", user_id=user_id)
    date = datetime.now(MSK).strftime("%Y-%m-%d")
    proc = await asyncio.create_subprocess_exec(
        sys.executable, str(BASE / "research" / "orderbook_audit.py"), date,
        "--json", "--thr", "1000", "--min-n", "6", "--min-reg", "0.8",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, cwd=str(BASE))
    out, _ = await proc.communicate()
    txt = out.decode("utf-8", "ignore").strip()
    data = None
    for line in reversed(txt.splitlines()):
        if line.strip().startswith("{"):
            try: data = json.loads(line.strip())
            except: data = None
            break
    if data is None:
        await send_message(session, "вљ пёЏ РќРµ СѓРґР°Р»РѕСЃСЊ РїСЂРѕС‡РёС‚Р°С‚СЊ СЂРµР·СѓР»СЊС‚Р°С‚ Р°СѓРґРёС‚Р°.", user_id=user_id, attachments=MAIN_MENU)
        return
    await send_message(session, format_spoof(data), user_id=user_id, attachments=MAIN_MENU)

async def bridge_post(session, path, body, timeout=8):
    headers = {"Content-Type": "application/json"}
    try:
        async with session.post(BRIDGE_URL + path, json=body, headers=headers, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            return resp.status, await resp.json()
    except Exception as e:
        return 0, {"ok": False, "error": str(e)}

async def bridge_get_json(session, path, timeout=3):
    try:
        async with session.get(BRIDGE_URL + path, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status != 200: return None
            return await resp.json()
    except Exception:
        return None

def make_spoof_msg(level):
    sym = level["sym"]; side = level["side"]; price = level["price"]
    amt = level.get("amount", 0); hold = level.get("hold_s", 0); cycles = level.get("cycles", 1)
    last_kind = level.get("last_alert")
    if side == "bids": emoji = "рџџўв¬†пёЏ"; ru = "РџРћР”Р”Р•Р Р–РљРђ"
    else: emoji = "рџ”ґв¬‡пёЏ"; ru = "РЎРћРџР РћРўРР’Р›Р•РќРР•"
    hint = "С†РµРЅР° СЃРєРѕСЂРµРµ РѕС‚СЃРєРѕС‡РёС‚ Р’Р’Р•Р РҐ" if side == "bids" else "С†РµРЅР° СЃРєРѕСЂРµРµ РѕС‚СЃРєРѕС‡РёС‚ Р’РќРР—"
    if last_kind == "bot":
        return (f"{emoji} **{sym}: Р РћР‘РћРў {ru}**\n"
                f"Р¦РµРЅР°: **{price}**, РѕР±СЉС‘Рј: **{amt:g}** Р»РѕС‚РѕРІ\n"
                f"Р”РµСЂР¶РёС‚СЃСЏ: {human_sec(hold)}, С†РёРєР»РѕРІ: {cycles}\n"
                f"_{hint} РѕС‚ СЌС‚РѕР№ Р»РёРЅРёРё._")
    elif last_kind == "gone":
        return (f"рџ’Ё **{sym}: {ru} РЈРЁР›Рђ**\n"
                f"Р¦РµРЅР°: **{price}**, РѕР±СЉС‘Рј Р±С‹Р»: **{amt:g}** Р»РѕС‚РѕРІ\n"
                f"_РћРєРЅРѕ РґР»СЏ РІС…РѕРґР°: РєСЂСѓРїРЅРѕР№ СЃС‚РµРЅРєРё Р±РѕР»СЊС€Рµ РЅРµС‚._")
    else:
        return (f"{emoji} **{sym}: {ru}**\n"
                f"Р¦РµРЅР°: **{price}**, РѕР±СЉС‘Рј: **{amt:g}** Р»РѕС‚РѕРІ\n"
                f"Р”РµСЂР¶РёС‚СЃСЏ: {human_sec(hold)}, С†РёРєР»РѕРІ: {cycles}\n"
                f"_{hint} РѕС‚ СЌС‚РѕР№ Р»РёРЅРёРё._")

async def monitor_spoof(session):
    if not SPOOF_ENABLED: return
    seen = {}
    while True:
        try:
            data = await bridge_get_json(session, "/spoof_live")
            if data and isinstance(data, dict):
                levels = data.get("levels", []) or []
                now = time.time()
                for lvl in levels:
                    sym = lvl.get("sym"); side = lvl.get("side"); price = lvl.get("price")
                    kind = lvl.get("last_alert") or "wall"
                    if sym is None or side is None or price is None: continue
                    key = f"{sym}|{side}|{price}|{kind}"
                    prev = seen.get(key)
                    if prev is None or (now - prev[1]) > SPOOF_ALERT_COOLDOWN_SEC:
                        seen[key] = (kind, now)
                        await send_message(session, make_spoof_msg(lvl), user_id=OWNER_ID)
                for k, (knd, ts) in list(seen.items()):
                    if now - ts > SPOOF_ALERT_COOLDOWN_SEC * 2: del seen[k]
        except Exception as e:
            print(f"[SPOOF-MON ERROR] {e}")
        await asyncio.sleep(SPOOF_POLL_SEC)

def trade_pick_sym_menu():
    buttons = []
    for sym, cfg in TRADE_CONFIG.items():
        buttons.append([{"type": "callback", "text": cfg["label"], "payload": f"t:sym:{sym}"}])
    buttons.append([{"type": "callback", "text": "в—ЂпёЏ Р’ РіР»Р°РІРЅРѕРµ РјРµРЅСЋ", "payload": "cmd_back"}])
    return [{"type": "inline_keyboard", "payload": {"buttons": buttons}}]

def trade_pick_act_menu(sym):
    return [{"type": "inline_keyboard", "payload": {"buttons": [
        [{"type": "callback", "text": "рџџў РљСѓРїРёС‚СЊ", "payload": f"t:act:{sym}:buy"}],
        [{"type": "callback", "text": "рџ”ґ РџСЂРѕРґР°С‚СЊ", "payload": f"t:act:{sym}:sell"}],
        [{"type": "callback", "text": "рџ”„ Р—Р°РєСЂС‹С‚СЊ РїРѕР·РёС†РёСЋ", "payload": f"t:close:{sym}"}],
        [{"type": "callback", "text": "в—ЂпёЏ РРЅСЃС‚СЂСѓРјРµРЅС‚С‹", "payload": "t:pick"}]
    ]}}]

def trade_pick_lot_menu(sym, side):
    cfg = TRADE_CONFIG[sym]
    emoji = "рџџў" if side == "buy" else "рџ”ґ"
    buttons = []; row = []
    for q in cfg["lots"]:
        row.append({"type": "callback", "text": f"{emoji} {q}", "payload": f"t:lot:{sym}:{side}:{q}"})
        if len(row) == 3: buttons.append(row); row = []
    if row: buttons.append(row)
    buttons.append([{"type": "callback", "text": f"в—ЂпёЏ {cfg['label']}", "payload": f"t:sym:{sym}"}])
    return [{"type": "inline_keyboard", "payload": {"buttons": buttons}}]

def trade_preview_text(sym, side, qty, close=False):
    state = read_bridge_state()
    if not state: return "вљ пёЏ РњРѕСЃС‚ РЅРµ РѕС‚РґР°С‘С‚ СЃРѕСЃС‚РѕСЏРЅРёРµ."
    info = state.get("symbols", {}).get(sym)
    if not info: return f"вљ пёЏ РќРµС‚ РґР°РЅРЅС‹С… РїРѕ {sym}."
    if not info.get("ready"): return f"вљ пёЏ РЎР»РѕР№ {sym} РЅРµ РіРѕС‚РѕРІ (РЅРµС‚ СЃС‚Р°РєР°РЅР°)."
    bb = info.get("best_bid", 0); ba = info.get("best_ask", 0)
    price = ba if side == "buy" else bb
    if price <= 0: return f"вљ пёЏ РќРµС‚ С†РµРЅС‹ {'ask' if side == 'buy' else 'bid'} РїРѕ {sym}."
    side_ru = "РџРћРљРЈРџРљРђ" if side == "buy" else "РџР РћР”РђР–Рђ"
    emoji = "рџџў" if side == "buy" else "рџ”ґ"
    cur_pos = info.get("position", 0)
    header = "рџ”„ **Р—Р°РєСЂС‹С‚РёРµ РїРѕР·РёС†РёРё**" if close else f"{emoji} **Р—Р°СЏРІРєР°**"
    return (f"{header}\n\n"
            f"**{side_ru}: {sym} Г— {qty:g} Р»РѕС‚**\n"
            f"Р¦РµРЅР° (best {'ask' if side == 'buy' else 'bid'}): **{price:g} в‚Ѕ**\n"
            f"РЎСѓРјРјР°: **{price * qty:,.2f} в‚Ѕ**\n"
            f"РўРµРєСѓС‰Р°СЏ РїРѕР·РёС†РёСЏ: **{cur_pos:+g}**\n\n"
            f"рџ”ё **вњ… DRY** = С‚РѕР»СЊРєРѕ РІ Р»РѕРі, РЅР° Р±РёСЂР¶Сѓ РќР• РёРґС‘С‚.\n"
            f"рџ”ё **вљЎ LIVE** = СЂРµР°Р»СЊРЅР°СЏ Р·Р°СЏРІРєР° РЅР° СЃРµСЂРІРµСЂ!")

def confirm_menu(side, close=False):
    return [{"type": "inline_keyboard", "payload": {"buttons": [
        [{"type": "callback", "text": "вњ… DRY (РІ Р»РѕРі)", "payload": "t:ok"}],
        [{"type": "callback", "text": "вљЎ LIVE (РЅР° Р±РёСЂР¶Сѓ)", "payload": "t:live"}],
        [{"type": "callback", "text": "вќЊ РћС‚РјРµРЅР°", "payload": "cmd_back"}]
    ]}}]

def kill_menu():
    buttons = []
    for sym in TRADE_CONFIG:
        buttons.append([{"type": "callback", "text": f"рџ›‘ {sym}", "payload": f"k:sym:{sym}"}])
    buttons.append([{"type": "callback", "text": "рџ›‘ Р’РЎР• РЎР›РћР", "payload": "k:all"}])
    buttons.append([{"type": "callback", "text": "в—ЂпёЏ Р’ РіР»Р°РІРЅРѕРµ РјРµРЅСЋ", "payload": "cmd_back"}])
    return [{"type": "inline_keyboard", "payload": {"buttons": buttons}}]

def kill_confirm_menu(target):
    label = "Р’РЎР•" if target == "*" else target
    return [{"type": "inline_keyboard", "payload": {"buttons": [
        [{"type": "callback", "text": f"вњ… РЎРЅСЏС‚СЊ Р·Р°СЏРІРєРё {label}", "payload": f"k:go:{target}"}],
        [{"type": "callback", "text": "вќЊ РћС‚РјРµРЅР°", "payload": "cmd_back"}]
    ]}}]

async def do_trade_confirm(session, user_id, live):
    st = user_states.get(user_id, {})
    if st.get("step") != "TRADE_PREVIEW":
        await send_message(session, "вљ пёЏ РџСЂРµРІСЊСЋ РёСЃС‚РµРєР»Рѕ. РќР°С‡РЅРё Р·Р°РЅРѕРІРѕ.", user_id=user_id, attachments=MAIN_MENU); return
    sym = st.get("sym"); side = st.get("side"); qty = st.get("qty"); close = st.get("close", False)
    state = read_bridge_state()
    if not state:
        await send_message(session, "вљ пёЏ РњРѕСЃС‚ РЅРµ РѕС‚РґР°С‘С‚ СЃРѕСЃС‚РѕСЏРЅРёРµ.", user_id=user_id, attachments=MAIN_MENU); return
    info = state.get("symbols", {}).get(sym)
    if not info or not info.get("ready"):
        await send_message(session, f"вљ пёЏ РЎР»РѕР№ {sym} РЅРµ РіРѕС‚РѕРІ.", user_id=user_id, attachments=MAIN_MENU); return
    bb = info.get("best_bid", 0); ba = info.get("best_ask", 0)
    price = ba if side == "buy" else bb
    if price <= 0:
        await send_message(session, f"вљ пёЏ РќРµС‚ С†РµРЅС‹ РїРѕ {sym}.", user_id=user_id, attachments=MAIN_MENU); return
    body = {"token": BRIDGE_TOKEN, "id": f"bot-{uuid.uuid4().hex}", "symbol": sym, "side": side, "qty": qty, "type": "limit", "price": price}
    if close: body["close_position"] = True
    if live: body["live"] = True
    status, data = await bridge_post(session, "/order", body)
    if status != 200 or not data.get("ok"):
        err = data.get("error", "unknown") if isinstance(data, dict) else "unknown"
        await send_message(session, f"вќЊ РњРѕСЃС‚ РѕС‚РєР»РѕРЅРёР»: {err}", user_id=user_id, attachments=MAIN_MENU); return
    if data.get("duplicate"):
        await send_message(session, "вљ пёЏ РљРѕРјР°РЅРґР° СѓР¶Рµ Р±С‹Р»Р° РѕС‚РїСЂР°РІР»РµРЅР° (РґСѓР±Р»СЊ).", user_id=user_id, attachments=MAIN_MENU); return
    user_states[user_id] = {"step": "IDLE"}
    side_ru = "РџРћРљРЈРџРљРђ" if side == "buy" else "РџР РћР”РђР–Рђ"
    emoji = "рџџў" if side == "buy" else "рџ”ґ"
    if live:
        acc = data.get("accepted")
        head = "вљЎ **LIVE: Р·Р°СЏРІРєР° РѕС‚РїСЂР°РІР»РµРЅР° РЅР° СЃРµСЂРІРµСЂ**" if acc else "вљЎ **LIVE: СЃРµСЂРІРµСЂ РћРўРљР›РћРќРР› Р·Р°СЏРІРєСѓ**"
        note = data.get("note", "")
    else:
        head = f"{emoji} **DRY-RUN: РєРѕРјР°РЅРґР° Р·Р°РїРёСЃР°РЅР° РІ Р»РѕРі**"
        note = "Р—Р°СЏРІРєР° РќР• РѕС‚РїСЂР°РІР»РµРЅР° РЅР° Р±РёСЂР¶Сѓ."
    await send_message(session, f"{head}\n\n{side_ru}: {data.get('symbol')} Г— {data.get('qty')} @ {data.get('price')} в‚Ѕ\n\nрџ”ё {note}\nрџ”ё Р›РѕРі: `data/trade_commands.jsonl`.", user_id=user_id, attachments=MAIN_MENU)

async def do_kill(session, user_id, target):
    body = {"token": BRIDGE_TOKEN, "symbol": target}
    status, data = await bridge_post(session, "/cancel_all", body)
    if status != 200 or not data.get("ok"):
        err = data.get("error", "unknown") if isinstance(data, dict) else "unknown"
        await send_message(session, f"вќЊ РњРѕСЃС‚ РѕС‚РєР»РѕРЅРёР» cancel_all: {err}", user_id=user_id, attachments=MAIN_MENU); return
    n = data.get("cancelled", 0)
    details = ", ".join(data.get("details", [])) or "вЂ”"
    head = f"рџ›‘ **Р—Р°СЏРІРѕРє СЃРЅСЏС‚Рѕ: {n}**" if n > 0 else "рџ›‘ РЎРЅРёРјР°С‚СЊ РЅРµС‡РµРіРѕ (РЅРµС‚ Р°РєС‚РёРІРЅС‹С… Р·Р°СЏРІРѕРє)"
    label = "Р’РЎР• СЃР»РѕРё" if target == "*" else target
    await send_message(session, f"{head}\n\nРЎР»РѕС‘РІ РѕР±СЂР°Р±РѕС‚Р°РЅРѕ: {label}\nР”РµС‚Р°Р»Рё: {details}", user_id=user_id, attachments=MAIN_MENU)

async def monitor_mtlr_spread(session_moex):
    prev_mag = None; last_alert = 0.0
    while True:
        try:
            d1, _ = await get_moex_data(session_moex, "MTLR", "TQBR")
            d2, _ = await get_moex_data(session_moex, "MTLRP", "TQBR")
            if d1 and d2:
                p1 = d1["last"] or d1["prev"]; p2 = d2["last"] or d2["prev"]
                if p1 is not None and p2 is not None:
                    spread = p1 - p2; mag = abs(spread); now = time.time()
                    cross = prev_mag is None or prev_mag < SPREAD_THRESHOLD
                    if mag >= SPREAD_THRESHOLD and (cross or now - last_alert > ALERT_COOLDOWN_SEC):
                        direction = "MTLR РґРѕСЂРѕР¶Рµ MTLRP" if spread > 0 else "MTLRP РґРѕСЂРѕР¶Рµ MTLR"
                        msg = (f"рџљЁ **Р Р°Р·РґРІРёР¶РєР° РњРµС‡РµР» >= {SPREAD_THRESHOLD:.0f}в‚Ѕ**\n\n"
                               f"MTLR: **{p1}** в‚Ѕ\nMTLRP: **{p2}** в‚Ѕ\n"
                               f"РЎРїСЂРµРґ: **{spread:+.2f}** в‚Ѕ (|{mag:.2f}|)\n{direction}")
                        await send_message(session_moex, msg, user_id=OWNER_ID)
                        last_alert = now
                    prev_mag = mag
        except Exception as e:
            print(f"[MONITOR ERROR] {e}")
        await asyncio.sleep(POLL_SEC)

async def watchdog_bridge(session):
    last_alert = 0.0
    while True:
        try:
            st = read_bridge_state()
            if st:
                age = (time.time() * 1000 - st.get("updated_ms", 0)) / 1000
                if age > WATCHDOG_STALE_SEC:
                    now = time.time()
                    if now - last_alert > WATCHDOG_COOLDOWN_SEC:
                        await send_message(session, f"вљ пёЏ **РњРѕСЃС‚ РЅРµ РѕС‚РІРµС‡Р°РµС‚ {age:.0f}СЃ**\n\nbridge_state.json РЅРµ РѕР±РЅРѕРІР»СЏР»СЃСЏ РґРѕР»СЊС€Рµ {WATCHDOG_STALE_SEC}СЃ.\nР’РѕР·РјРѕР¶РЅРѕ, РЅРѕСѓС‚/РјРѕСЃС‚ СѓРїР°Р». РџСЂРѕРІРµСЂСЊ `PbSdkConsole`.", user_id=OWNER_ID)
                        last_alert = now
        except Exception as e:
            print(f"[WATCHDOG ERROR] {e}")
        await asyncio.sleep(WATCHDOG_POLL_SEC)

async def handle_update(session_max, session_moex, upd):
    try:
        ut = upd.get("update_type")
        if ut == "message_callback":
            cb = upd.get("callback", {}); callback_id = cb.get("callback_id"); payload = cb.get("payload", "")
            user_id = (cb.get("user") or {}).get("user_id")
            print(f"[IN] callback payload={payload!r}")
            await answer_callback(session_max, callback_id)
            if payload == "cmd_quote":
                user_states[user_id] = {"step": "AWAITING_TICKER"}
                await send_message(session_max, "вњЌпёЏ Р’РІРµРґРёС‚Рµ С‚РёРєРµСЂ (SBER, GAZP, MTLR...):", user_id=user_id)
            elif payload == "cmd_positions":
                await send_message(session_max, format_positions(read_bridge_state()), user_id=user_id, attachments=MAIN_MENU)
            elif payload == "cmd_balance":
                await send_message(session_max, await format_balance(session_moex, read_bridge_state()), user_id=user_id, attachments=MAIN_MENU)
            elif payload == "cmd_spoof":
                await run_spoof(session_max, user_id)
            elif payload == "cmd_kill":
                await send_message(session_max, "рџ›‘ **РЎРЅСЏС‚СЊ Р·Р°СЏРІРєРё**\n\nР’С‹Р±РµСЂРё СЃР»РѕР№ (РёР»Рё Р’РЎР•):", user_id=user_id, attachments=kill_menu())
            elif payload.startswith("k:sym:"):
                await send_message(session_max, f"РЎРЅСЏС‚СЊ РІСЃРµ Р·Р°СЏРІРєРё РїРѕ **{payload.split(':', 2)[2]}**?", user_id=user_id, attachments=kill_confirm_menu(payload.split(':', 2)[2]))
            elif payload == "k:all":
                await send_message(session_max, "РЎРЅСЏС‚СЊ Р·Р°СЏРІРєРё РїРѕ **Р’РЎР•Рњ** СЃР»РѕСЏРј?", user_id=user_id, attachments=kill_confirm_menu("*"))
            elif payload.startswith("k:go:"):
                await do_kill(session_max, user_id, payload.split(":", 2)[2])
            elif payload in ("cmd_trade", "t:pick"):
                user_states[user_id] = {"step": "TRADE_PICK_SYM"}
                await send_message(session_max, "рџ›’ **РўРѕСЂРіРѕРІР»СЏ**\n\nР’С‹Р±РµСЂРёС‚Рµ РёРЅСЃС‚СЂСѓРјРµРЅС‚:", user_id=user_id, attachments=trade_pick_sym_menu())
            elif payload.startswith("t:sym:"):
                sym = payload.split(":", 2)[2]
                if sym not in TRADE_CONFIG:
                    await send_message(session_max, "вљ пёЏ РќРµРёР·РІРµСЃС‚РЅС‹Р№ РёРЅСЃС‚СЂСѓРјРµРЅС‚.", user_id=user_id, attachments=MAIN_MENU); return
                user_states[user_id] = {"step": "td", "sym": sym}
                cfg = TRADE_CONFIG[sym]; state = read_bridge_state()
                pos = state.get("symbols", {}).get(sym, {}).get("position", 0) if state else 0
                side_ru = "Р»РѕРЅРі" if pos > 0 else ("С€РѕСЂС‚" if pos < 0 else "РЅРµС‚ РїРѕР·РёС†РёРё")
                await send_message(session_max, f"**{cfg['label']}**\nРўРµРєСѓС‰Р°СЏ РїРѕР·РёС†РёСЏ: **{pos:+g}** ({side_ru})\n\nР’С‹Р±РµСЂРёС‚Рµ РґРµР№СЃС‚РІРёРµ:", user_id=user_id, attachments=trade_pick_act_menu(sym))
            elif payload.startswith("t:act:"):
                parts = payload.split(":", 3); sym, side = parts[2], parts[3]
                if sym not in TRADE_CONFIG or side not in ("buy", "sell"):
                    await send_message(session_max, "вљ пёЏ РќРµРІРµСЂРЅС‹Рµ РїР°СЂР°РјРµС‚СЂС‹.", user_id=user_id, attachments=MAIN_MENU); return
                user_states[user_id] = {"step": "TRADE_PICK_LOT", "sym": sym, "side": side}
                await send_message(session_max, f"**{TRADE_CONFIG[sym]['label']}** вЂ” {'РєСѓРїРёС‚СЊ' if side == 'buy' else 'РїСЂРѕРґР°С‚СЊ'}\n\nР’С‹Р±РµСЂРёС‚Рµ РѕР±СЉС‘Рј (Р»РѕС‚С‹):", user_id=user_id, attachments=trade_pick_lot_menu(sym, side))
            elif payload.startswith("t:close:"):
                sym = payload.split(":", 2)[2]
                if sym not in TRADE_CONFIG:
                    await send_message(session_max, "вљ пёЏ РќРµРёР·РІРµСЃС‚РЅС‹Р№ РёРЅСЃС‚СЂСѓРјРµРЅС‚.", user_id=user_id, attachments=MAIN_MENU); return
                state = read_bridge_state()
                if not state:
                    await send_message(session_max, "вљ пёЏ РњРѕСЃС‚ РЅРµ РѕС‚РґР°С‘С‚ СЃРѕСЃС‚РѕСЏРЅРёРµ.", user_id=user_id, attachments=MAIN_MENU); return
                cur_pos = state.get("symbols", {}).get(sym, {}).get("position", 0)
                if cur_pos == 0:
                    await send_message(session_max, f"вљ пёЏ РџРѕ {sym} РЅРµС‚ РѕС‚РєСЂС‹С‚РѕР№ РїРѕР·РёС†РёРё вЂ” РЅРµС‡РµРіРѕ Р·Р°РєСЂС‹РІР°С‚СЊ.", user_id=user_id, attachments=trade_pick_act_menu(sym)); return
                user_states[user_id] = {"step": "TRADE_PREVIEW", "sym": sym, "side": "sell" if cur_pos > 0 else "buy", "qty": abs(cur_pos), "close": True}
                await send_message(session_max, trade_preview_text(sym, "sell" if cur_pos > 0 else "buy", abs(cur_pos), close=True), user_id=user_id, attachments=confirm_menu("sell" if cur_pos > 0 else "buy", close=True))
            elif payload.startswith("t:lot:"):
                parts = payload.split(":", 4); sym, side, qs = parts[2], parts[3], parts[4]
                try: qty = int(qs)
                except: qty = 0
                if sym not in TRADE_CONFIG or side not in ("buy", "sell") or qty <= 0:
                    await send_message(session_max, "вљ пёЏ РќРµРІРµСЂРЅС‹Рµ РїР°СЂР°РјРµС‚СЂС‹.", user_id=user_id, attachments=MAIN_MENU); return
                user_states[user_id] = {"step": "TRADE_PREVIEW", "sym": sym, "side": side, "qty": qty, "close": False}
                await send_message(session_max, trade_preview_text(sym, side, qty, close=False), user_id=user_id, attachments=confirm_menu(side, close=False))
            elif payload == "t:ok":
                await do_trade_confirm(session_max, user_id, live=False)
            elif payload == "t:live":
                await do_trade_confirm(session_max, user_id, live=True)
            elif payload == "cmd_arba":
                await send_message(session_max, (await spreads_text(session_moex)) + "\n\nвљ–пёЏ **Р’С‹Р±РµСЂРёС‚Рµ СЃРІСЏР·РєСѓ:**", user_id=user_id, attachments=ARBA_MENU)
            elif payload == "cmd_arba_mtlr":
                await send_message(session_max, "вЏі РЎС‡РёС‚Р°СЋ MTLR / MTLRP...", user_id=user_id)
                d1, t1 = await get_moex_data(session_moex, "MTLR", "TQBR")
                d2, t2 = await get_moex_data(session_moex, "MTLRP", "TQBR")
                sp = f"\n\nрџ“ђ **РЎРїСЂРµРґ MTLRв€’MTLRP: {d1['last'] - d2['last']:+.2f} в‚Ѕ**" if d1 and d2 and d1.get('last') and d2.get('last') else ""
                await send_message(session_max, f"вљ–пёЏ **MTLR / MTLRP**{sp}\n\n{t1}\n\n{t2}", user_id=user_id, attachments=MAIN_MENU)
            elif payload == "cmd_arba_cny":
                await send_message(session_max, "вЏі Р—Р°РіСЂСѓР¶Р°СЋ СЋР°РЅСЊ...", user_id=user_id)
                await send_message(session_max, await get_cny_arbitrage(session_moex), user_id=user_id, attachments=MAIN_MENU)
            elif payload == "cmd_arba_funding":
                await send_message(session_max, format_funding(), user_id=user_id, attachments=MAIN_MENU)
            elif payload == "cmd_arba_funding_full":
                await send_message(session_max, format_funding_full(), user_id=user_id, attachments=MAIN_MENU)
            elif payload == "cmd_arba_manual":
                user_states[user_id] = {"step": "AWAITING_ARBA_T1"}
                await send_message(session_max, "вњЌпёЏ Р’РІРµРґРёС‚Рµ **РїРµСЂРІС‹Р№** С‚РёРєРµСЂ:", user_id=user_id)
            elif payload == "cmd_help":
                await send_message(session_max, HELP_TEXT, user_id=user_id, attachments=MAIN_MENU)
            elif payload == "cmd_back":
                user_states[user_id] = {"step": "IDLE"}
                await send_message(session_max, "рџЏ  **Р“Р»Р°РІРЅРѕРµ РјРµРЅСЋ:**", user_id=user_id, attachments=MAIN_MENU)
            return
        if ut == "message_created":
            msg = upd.get("message") or {}; sender = msg.get("sender") or {}; recipient = msg.get("recipient") or {}
            if sender.get("is_bot"): return
            text = (msg.get("body") or {}).get("text") or ""
            user_id = sender.get("user_id"); chat_id = recipient.get("chat_id"); chat_type = recipient.get("chat_type")
            tu = user_id if chat_type == "dialog" else None; tc = chat_id if chat_type != "dialog" else None
            print(f"[IN] {chat_type} user={user_id} text={text!r}")
            t = text.strip(); tl = t.lower(); reply = None; att = None
            st = user_states.get(user_id)
            if st and st.get("step") == "AWAITING_TICKER":
                user_states[user_id] = {"step": "IDLE"}
                if tl in ["/help", "/start", "/arba", "/quote", "/positions", "/spoof", "/balance", "/trade", "/kill", "/funding", "/funding_full"]:
                    reply = "РћС‚РјРµРЅР° РІРІРѕРґР°."; att = MAIN_MENU
                else:
                    _, reply = await get_moex_data(session_moex, fix_layout(t)); att = MAIN_MENU
            elif st and st.get("step") == "AWAITING_ARBA_T1":
                user_states[user_id] = {"step": "AWAITING_ARBA_T2", "t1": fix_layout(t)}
                reply = f"РџСЂРёРЅСЏС‚Рѕ: **{fix_layout(t)}**. Р’С‚РѕСЂРѕР№ С‚РёРєРµСЂ:"
            elif st and st.get("step") == "AWAITING_ARBA_T2":
                t2 = fix_layout(t); t1 = st.get("t1", ""); user_states[user_id] = {"step": "IDLE"}
                d1, r1 = await get_moex_data(session_moex, t1); d2, r2 = await get_moex_data(session_moex, t2)
                sp = f"\n\nрџ“ђ **РЎРїСЂРµРґ {t1}в€’{t2}: {d1['last'] - d2['last']:+.4f} в‚Ѕ**" if d1 and d2 and d1.get('last') and d2.get('last') else ""
                reply = f"вљ–пёЏ **{t1} / {t2}**{sp}\n\n{r1}\n\n{r2}"; att = MAIN_MENU
            elif tl in ("/start", "/help"):
                reply = "рџЏ  **Р“Р»Р°РІРЅРѕРµ РјРµРЅСЋ:**"; att = MAIN_MENU
            elif tl == "/quote":
                user_states[user_id] = {"step": "AWAITING_TICKER"}; reply = "вњЌпёЏ Р’РІРµРґРёС‚Рµ С‚РёРєРµСЂ:"
            elif tl == "/positions":
                reply = format_positions(read_bridge_state()); att = MAIN_MENU
            elif tl == "/balance":
                reply = await format_balance(session_moex, read_bridge_state()); att = MAIN_MENU
            elif tl == "/trade":
                user_states[user_id] = {"step": "TRADE_PICK_SYM"}; reply = "рџ›’ **РўРѕСЂРіРѕРІР»СЏ**\n\nР’С‹Р±РµСЂРёС‚Рµ РёРЅСЃС‚СЂСѓРјРµРЅС‚:"; att = trade_pick_sym_menu()
            elif tl == "/kill":
                reply = "рџ›‘ **РЎРЅСЏС‚СЊ Р·Р°СЏРІРєРё**\n\nР’С‹Р±РµСЂРё СЃР»РѕР№ (РёР»Рё Р’РЎР•):"; att = kill_menu()
            elif tl == "/arba":
                reply = (await spreads_text(session_moex)) + "\n\nвљ–пёЏ **Р’С‹Р±РµСЂРёС‚Рµ СЃРІСЏР·РєСѓ:**"; att = ARBA_MENU
            elif tl == "/funding":
                reply = format_funding(); att = MAIN_MENU
            elif tl == "/funding_full":
                reply = format_funding_full(); att = MAIN_MENU
            elif tl == "/spoof":
                await run_spoof(session_max, user_id); return
            else:
                reply = "РќРµРёР·РІРµСЃС‚РЅР°СЏ РєРѕРјР°РЅРґР°. РњРµРЅСЋ:"; att = MAIN_MENU
            if reply:
                await send_message(session_max, reply, user_id=tu, chat_id=tc, attachments=att)
    except Exception as e:
        print(f"[ERROR] handle_update: {e}")
        import traceback; traceback.print_exc()

async def main():
    ssl_strict = create_ssl_context()
    connector_max = aiohttp.TCPConnector(ssl=ssl_strict)
    connector_moex = aiohttp.TCPConnector(ssl=False)
    async with aiohttp.ClientSession(connector=connector_max) as session_max:
        async with aiohttp.ClientSession(connector=connector_moex) as session_moex:
            status, me = await api_get(session_max, "/me")
            print(f"[AUTH] {status}: {'OK' if status == 200 else me}")
            if status != 200: return
            asyncio.create_task(monitor_mtlr_spread(session_moex))
            asyncio.create_task(watchdog_bridge(session_max))
            asyncio.create_task(funding_updater(session_max))
            asyncio.create_task(tw_watchdog(session_max))
            if SPOOF_ENABLED: asyncio.create_task(monitor_spoof(session_max))
            print(f"вњ… Р‘РѕС‚ Р·Р°РїСѓС‰РµРЅ v3.34 (PnL С„СЊСЋС‡РµСЂСЃРѕРІ РёСЃРїСЂР°РІР»РµРЅ С‡РµСЂРµР· С„РѕР»Р±СЌРє-РјРЅРѕР¶РёС‚РµР»СЊ).")
            marker = None
            while True:
                params = {"timeout": 30}
                if marker is not None: params["marker"] = marker
                try: status, data = await api_get(session_max, "/updates", params)
                except Exception as e: print(f"[NET] {e}"); await asyncio.sleep(2); continue
                if status == 401: print("FATAL: С‚РѕРєРµРЅ"); return
                if status != 200: print(f"[ERR] {status}: {data}"); await asyncio.sleep(2); continue
                nm = data.get("marker")
                if nm is not None: marker = nm
                for upd in data.get("updates", []):
                    await handle_update(session_max, session_moex, upd)

if __name__ == "__main__":
    asyncio.run(main())
