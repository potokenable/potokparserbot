import asyncio
import base64
import hashlib
import hmac
import gzip
import io
import json
import math
import os
import random
import re
import shutil
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from aiohttp import web

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("BLUB_DATA_DIR", str(BASE_DIR / "data"))).expanduser()
TOKEN_PATH = DATA_DIR / "token.txt"
DB_PATH = DATA_DIR / "blub_db.json"

WEBAPP_URL = os.getenv("WEBAPP_URL", "https://blubminiapp.bothost.tech").strip()
ROOT_ADMIN_ID = os.getenv("ROOT_ADMIN_ID", "7349265413").strip()

API_HOST = os.getenv("API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("API_PORT", "18080"))
# Единый секрет по умолчанию, чтобы app.js и bot.py не отклоняли запросы при пустом env
API_SECRET = os.getenv("API_SECRET", "blub_internal_secret_change_me").strip()

DB_LOCK = asyncio.Lock()
LIVE_FEED_MAX = 30
DAILY_CASE_COOLDOWN_SEC = 86400
WITHDRAWAL_CANCEL_WINDOW_SEC = 600
CASE_SERIES = [
    ("case_01", "Стартовый", 9, "cake"),
    ("case_02", "Базовый", 25, "cake"),
    ("case_03", "Неон", 39, "flamingo"),
    ("case_04", "Серебро", 55, "rose"),
    ("case_05", "Золото", 75, "diamond"),
    ("case_06", "Платина", 99, "diamond"),
    ("case_07", "Изумруд", 129, "flamingo"),
    ("case_08", "Рубин", 159, "rose"),
    ("case_09", "Сапфир", 199, "diamond"),
    ("case_10", "Королевский", 249, "carousel"),
    ("case_11", "Магнат", 299, "peach"),
    ("case_12", "Космос", 349, "ramen"),
    ("case_13", "Галактика", 399, "carousel"),
    ("case_14", "Орбита", 449, "peach"),
    ("case_15", "Лунный", 499, "peach"),
    ("case_16", "Солнечный", 549, "saber"),
    ("case_17", "Комета", 599, "saber"),
    ("case_18", "Сверхновая", 649, "helmet"),
    ("case_19", "Квантовый", 699, "helmet"),
    ("case_20", "Кибер", 749, "cap"),
    ("case_21", "Матрица", 799, "cap"),
    ("case_22", "Феникс", 849, "pepe"),
    ("case_23", "Дракон", 899, "pepe"),
    ("case_24", "Титан", 949, "helmet"),
    ("case_25", "Бессмертный", 999, "pepe"),
    ("case_26", "Император", 1099, "cap"),
    ("case_27", "Легенда", 1199, "pepe"),
    ("case_28", "Мифический", 1299, "pepe"),
    ("case_29", "Артефакт", 1399, "peach"),
    ("case_30", "Астрал", 1499, "peach"),
    ("case_31", "Вечность", 1599, "saber"),
    ("case_32", "Парадокс", 1699, "helmet"),
    ("case_33", "Омега", 1799, "cap"),
    ("case_34", "Абсолют", 1899, "pepe"),
    ("case_35", "Божественный", 1999, "pepe"),
    ("case_36", "Плюшевый", 2199, "pepe"),
    ("case_37", "Дуров", 2399, "cap"),
    ("case_38", "Genesis", 2599, "pepe"),
    ("case_39", "BLUB Elite", 2999, "pepe"),
    ("case_40", "Джейсон", 399, "helmet"),
    ("case_41", "Лусия", 499, "rose"),
    ("case_42", "VICE CITY", 799, "cap"),
]
CASE_DROP_POOLS = [
    [("teddy_15", 30), ("5167939598143193218", 25), ("cake", 20), ("flamingo", 12), ("rose", 10), ("diamond", 3)],
    [("5773725897517433693", 20), ("5782988952268964995", 20), ("5773668482394620318", 20), ("5870784783948186838", 20), ("5871002671934079382", 20)],
    [("5830340739074097859", 15), ("5782984811920491178", 15), ("5868595669182186720", 15), ("5775966332847654507", 15), ("5783075783622787539", 15), ("ramen", 12), ("carousel", 13)],
    [("5818708013426410448", 15), ("5868348541058942091", 15), ("5868503709637411929", 15), ("5886387158889005864", 15), ("5936013938331222567", 15), ("peach", 25)],
    [("5832497899283415733", 12), ("5868659926187901653", 12), ("5839094187366024301", 12), ("5776227780391864916", 12), ("5832279504491381684", 12), ("saber", 14), ("helmet", 14)],
    [("5870661333703197240", 15), ("5884080014126745057", 15), ("5868455043362980631", 15), ("5870720080265871962", 15), ("5895518353849582541", 15), ("cap", 25)],
    [("6001229799790478558", 15), ("5775955135867913556", 15), ("6046499901846586791", 15), ("6050827940390765935", 15), ("5834651202612102354", 15), ("pepe", 25)]
]
CASE_CATALOG = {
    "free_bear": {"name": "Бесплатный кейс", "price": 0, "daily": True, "drops": [
        {"giftId": "star_1", "chance": 99.009},
        {"giftId": "star_3", "chance": 0.5},
        {"giftId": "star_5", "chance": 0.49},
        {"giftId": "teddy_15", "chance": 0.001}]}
}
for case_index, (case_id, case_name, case_price, case_art) in enumerate(CASE_SERIES):
    pool = CASE_DROP_POOLS[min(6, case_index // 6)]
    CASE_CATALOG[case_id] = {
        "name": case_name,
        "price": case_price,
        "daily": False,
        "coverArt": case_art,
        "drops": [{"giftId": gift_id, "chance": chance} for gift_id, chance in pool],
    }

TELEGRAM_GIFT_VALUES = {}
GIFT_VALUES = {"star_1": 1, "star_3": 3, "star_5": 5, "star_10": 10, "teddy_15": 15,
    "rose": 73, "cake": 36, "diamond": 100, "flamingo": 300, "ramen": 388,
    "carousel": 449, "peach": 920, "saber": 1450, "helmet": 2600, "cap": 4200, "pepe": 422444}
GIFT_VALUES.update({
    "5167939598143193218": 25,
    "5773725897517433693": 150,
    "5782988952268964995": 150,
    "5773668482394620318": 200,
    "5870784783948186838": 200,
    "5871002671934079382": 250,
    "5830340739074097859": 300,
    "5782984811920491178": 350,
    "5868595669182186720": 400,
    "5775966332847654507": 500,
    "5783075783622787539": 500,
    "5818708013426410448": 500,
    "5868348541058942091": 1000,
    "5868503709637411929": 1000,
    "5886387158889005864": 1000,
    "5936013938331222567": 422444,
    "5832497899283415733": 2500,
    "5868659926187901653": 2500,
    "5839094187366024301": 2900,
    "5776227780391864916": 5000,
    "5832279504491381684": 5000,
    "5870661333703197240": 5000,
    "5884080014126745057": 5000,
    "5868455043362980631": 10000,
    "5870720080265871962": 10000,
    "5895518353849582541": 10000,
    "6001229799790478558": 10000,
    "5775955135867913556": 15000,
    "6046499901846586791": 20000,
    "6050827940390765935": 20000,
    "5834651202612102354": 30000
})
STAR_REWARDS = {"star_1", "star_3", "star_5", "star_10"}

# Published, player-independent case economy.
# Every regular paid case has five distinct prizes; the two cheapest starter
# cases have three. The daily free case has four weighted prizes; the supplied
# weights total exactly 100 after assigning the 0.009% remainder to the 1-Star prize.
# All paid-case prizes are capped at 2.5x the case price.
CASE_TARGET_RTP = 0.72
CASE_MAX_MULTIPLIER = 2.5


def _build_case_drops(case_price: int) -> tuple[list[dict], float, int]:
    if case_price <= 0:
        raise ValueError("Paid case price must be positive")
    prize_count = 3 if case_price <= 25 else 5
    base_probability = 0.20 if prize_count == 3 else 0.10
    target_bands = (0.15, 0.70, 2.00) if prize_count == 3 else (0.10, 0.25, 0.50, 0.90, 2.20)
    eligible = [
        (str(gift_id), int(value))
        for gift_id, value in GIFT_VALUES.items()
        if int(value) > 0 and int(value) <= case_price * CASE_MAX_MULTIPLIER
    ]
    eligible.sort(key=lambda item: (item[1], item[0]))
    if len(eligible) < prize_count:
        raise ValueError(
            f"Case price {case_price} has only {len(eligible)} eligible distinct prizes; "
            f"{prize_count} required"
        )

    selected: list[tuple[str, int]] = []
    for band in target_bands:
        target = case_price * band
        available = [item for item in eligible if item[0] not in {chosen[0] for chosen in selected}]
        selected.append(min(available, key=lambda item: (abs(item[1] - target), item[1], item[0])))

    low = selected[0]
    high = selected[-1]
    if high[1] <= low[1]:
        raise ValueError(f"Case price {case_price} does not have distinct prize values")

    remaining_probability = 1.0 - prize_count * base_probability
    base_value_total = sum(value for _, value in selected) * base_probability
    high_extra_probability = (
        CASE_TARGET_RTP * case_price
        - base_value_total
        - remaining_probability * low[1]
    ) / (high[1] - low[1])
    if not 0.0 <= high_extra_probability <= remaining_probability:
        raise ValueError(f"Cannot calibrate {prize_count}-prize case at price {case_price}")

    probabilities = [base_probability] * prize_count
    probabilities[0] += remaining_probability - high_extra_probability
    probabilities[-1] += high_extra_probability
    chances = [round(probability * 100, 4) for probability in probabilities]
    chances[0] = round(100.0 - sum(chances[1:]), 4)
    drops = [
        {"giftId": gift_id, "chance": chance}
        for (gift_id, _), chance in zip(selected, chances)
    ]
    actual_rtp = sum(
        GIFT_VALUES[item["giftId"]] * item["chance"] / 100.0 for item in drops
    ) / case_price
    max_prize = max(GIFT_VALUES[item["giftId"]] for item in drops)
    if max_prize > case_price * CASE_MAX_MULTIPLIER + 1e-9:
        raise ValueError("Case prize exceeds configured maximum multiplier")
    return drops, actual_rtp, max_prize


for _case_config in CASE_CATALOG.values():
    if _case_config.get("daily"):
        continue
    _drops, _actual_rtp, _max_prize = _build_case_drops(int(_case_config["price"]))
    _case_config["drops"] = _drops
    _case_config["rtp_percent"] = round(_actual_rtp * 100, 2)
    _case_config["house_edge_percent"] = round((1 - _actual_rtp) * 100, 2)
    _case_config["max_prize_stars"] = _max_prize
    _case_config["max_prize_multiplier"] = round(
        _max_prize / int(_case_config["price"]), 2
    )

API_BOT = None
API_BOT_TOKEN = ""
CRASH_ROUND = {
    "round_id": str(time.time_ns()),
    "phase": "betting",
    "betting_ends": time.time() + 10,
    "started_at": 0.0,
    "crash_point": 0.0,
    "players": 0,
    "participants": {},
    "checked_users": set(),
    "crashed_at": 0.0,
}


def load_bot_token(path: Path) -> str:
    env_tok = os.getenv("BOT_TOKEN", "").strip()
    if env_tok:
        return env_tok
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("", encoding="utf-8")
        return ""
    return path.read_text(encoding="utf-8").strip()


def _to_int_stars(val) -> int:
    try:
        return max(0, int(round(float(val))))
    except Exception:
        return 0


def _default_user(tg_id: str, first_name: str = "Игрок", username: str = "", photo_url: str = "") -> dict:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "tg_id": str(tg_id),
        "first_name": first_name or "Игрок",
        "username": username or "",
        "photo_url": photo_url or "",
        "balance_stars": 0,
        "turnover_stars": 0,
        "games_played": 0,
        "wins_count": 0,
        "best_win_stars": 0,
        "best_win_mult": 0,
        "best_win_game": "—",
        "cases_opened": 0,
        "last_free_case_ts": 0,
        "cashback_stars": 0,
        "rakeback_stars": 0,
        "staking_stars": 0,
        "ref_earnings_stars": 0,
        "invited_by": None,
        "referrals_count": 0,
        "used_promos": [],
        "read_notifications": [],
        "inventory": [],
        "withdrawals": [],
        "withdrawals_enabled": True,
        "pending_bets": [],
        "banned": False,
        "restricted_until": 0,
        "luck_offset": 0,
        "active_mode": "В сети",
        "last_seen_ts": int(time.time()),
        "created_at": now,
        "updated_at": now,
    }


def _default_db() -> dict:
    return {
        "admins": {ROOT_ADMIN_ID: True},
        "users": {
            ROOT_ADMIN_ID: _default_user(ROOT_ADMIN_ID, "Admin", "blub_admin", "")
        },
        "global_stats": {
            "total_deposits_stars": 0,
            "total_cases_opened": 0,
            "total_games_played": 0,
        },
        "live_feed": [],
        "notifications": [],
        "promos": {},
        "app_config": {"banner_title": "BLUB: Кейсы, Краш, Мины и Апгрейды", "banner_text": "Бесплатный кейс раз в сутки • Приз: Мишка 15 звёзд", "banner_color": "#18351f"},
    }


def save_db_sync(data: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = DB_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, DB_PATH)


def load_db_sync() -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DB_PATH.exists():
        data = _default_db()
        save_db_sync(data)
        return data

    try:
        raw = DB_PATH.read_text(encoding="utf-8").strip()
        if not raw:
            raise ValueError("database file is empty")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("database root must be a JSON object")
    except Exception as exc:
        # Never replace an unreadable database with a fresh one: that silently
        # resets every player's balance and inventory. Keep a recoverable copy.
        backup_path = DB_PATH.with_name(
            f"{DB_PATH.name}.corrupt-{int(time.time())}-{os.getpid()}.bak"
        )
        try:
            shutil.copy2(DB_PATH, backup_path)
            print(f"[db] ERROR: database unreadable ({exc}); backup saved to {backup_path}")
        except Exception as backup_exc:
            print(f"[db] ERROR: database unreadable ({exc}); backup failed ({backup_exc})")
        raise RuntimeError(
            f"Database {DB_PATH} is unreadable; refusing to initialize an empty database"
        ) from exc

    if not isinstance(data.get("admins"), dict):
        data["admins"] = {ROOT_ADMIN_ID: True}
    else:
        data["admins"][ROOT_ADMIN_ID] = True

    if not isinstance(data.get("users"), dict):
        data["users"] = {ROOT_ADMIN_ID: _default_user(ROOT_ADMIN_ID, "Admin", "blub_admin", "")}
    elif ROOT_ADMIN_ID not in data["users"]:
        data["users"][ROOT_ADMIN_ID] = _default_user(ROOT_ADMIN_ID, "Admin", "blub_admin", "")

    if not isinstance(data.get("global_stats"), dict):
        data["global_stats"] = {
            "total_deposits_stars": 0,
            "total_cases_opened": 0,
            "total_games_played": 0,
        }
    if not isinstance(data.get("live_feed"), list):
        data["live_feed"] = []
    if not isinstance(data.get("promos"), dict):
        data["promos"] = {}
    if not isinstance(data.get("app_config"), dict):
        data["app_config"] = {}
    defaults = {"banner_title": "BLUB: Кейсы, Краш, Мины и Апгрейды", "banner_text": "Бесплатный кейс раз в сутки • Приз: Мишка 15 звёзд", "banner_color": "#18351f"}
    for key, value in defaults.items():
        data["app_config"].setdefault(key, value)
    return data


def get_admins_list_sync(db: dict) -> list:
    admins_obj = db.get("admins") or {}
    ids = {ROOT_ADMIN_ID}
    if isinstance(admins_obj, dict):
        for k, v in admins_obj.items():
            if v:
                ids.add(str(k))
    return sorted(ids)


def is_user_admin_sync(db: dict, uid: str) -> bool:
    uid = str(uid)
    if uid == ROOT_ADMIN_ID:
        return True
    return bool((db.get("admins") or {}).get(uid))


def _public_user_view(user: dict) -> dict:
    now_ts = int(time.time())
    last_free = int(user.get("last_free_case_ts", 0) or 0)
    free_case_rem = max(0, DAILY_CASE_COOLDOWN_SEC - (now_ts - last_free))
    return {
        "tg_id": str(user.get("tg_id", "")),
        "first_name": user.get("first_name", "Игрок"),
        "username": user.get("username", ""),
        "photo_url": user.get("photo_url", ""),
        "balance_stars": _to_int_stars(user.get("balance_stars", 0)),
        "turnover_stars": _to_int_stars(user.get("turnover_stars", 0)),
        "games_played": _to_int_stars(user.get("games_played", 0)),
        "wins_count": _to_int_stars(user.get("wins_count", 0)),
        "best_win_stars": _to_int_stars(user.get("best_win_stars", 0)),
        "best_win_mult": _to_int_stars(user.get("best_win_mult", 0)),
        "best_win_game": user.get("best_win_game", "—"),
        "cases_opened": _to_int_stars(user.get("cases_opened", 0)),
        "last_free_case_ts": last_free,
        "free_case_cooldown_sec": free_case_rem,
        "cashback_stars": _to_int_stars(user.get("cashback_stars", 0)),
        "rakeback_stars": _to_int_stars(user.get("rakeback_stars", 0)),
        "staking_stars": _to_int_stars(user.get("staking_stars", 0)),
        "ref_earnings_stars": _to_int_stars(user.get("ref_earnings_stars", 0)),
        "used_promos": list(user.get("used_promos") or []),
        "read_notifications": list(user.get("read_notifications") or []),
        "inventory": list(user.get("inventory") or []),
        "withdrawals_enabled": bool(user.get("withdrawals_enabled", True)),
        "banned": bool(user.get("banned", False)),
        "restricted_until": int(user.get("restricted_until", 0) or 0),
        "luck_offset": int(user.get("luck_offset", 0) or 0),
        "active_mode": user.get("active_mode", "В сети"),
        "last_seen_ts": int(user.get("last_seen_ts", 0) or 0),
    }


def build_webapp_url_sync(db: dict, uid: str) -> str:
    uid = str(uid)
    users_obj = db.get("users") or {}
    admins = get_admins_list_sync(db)
    is_adm = uid in admins

    user = users_obj.get(uid)
    if not isinstance(user, dict):
        user = _default_user(uid)

    compact_users = {}
    for k, u in users_obj.items():
        if not isinstance(u, dict):
            continue
        compact_users[str(k)] = _public_user_view(u)

    bundle = {
        "uid": uid,
        "is_admin": is_adm,
        "admins": admins,
        "user": compact_users.get(uid, _public_user_view(user)),
        "players": compact_users if is_adm else {},
    }
    raw_json = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    b64_payload = urllib.parse.quote(base64.urlsafe_b64encode(raw_json).decode("ascii"))

    sep = "&" if "?" in WEBAPP_URL else "?"
    url = f"{WEBAPP_URL}{sep}balance={_to_int_stars(user.get('balance_stars', 0))}&uid={uid}&state={b64_payload}"
    if len(url) > 4000:
        url = f"{WEBAPP_URL}{sep}balance={_to_int_stars(user.get('balance_stars', 0))}&uid={uid}"
    return url


def build_webapp_inline_kb_sync(db: dict, uid: str) -> InlineKeyboardMarkup:
    url = build_webapp_url_sync(db, uid)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Открыть BLUB Mini App", web_app=WebAppInfo(url=url))],
        ]
    )


def build_webapp_reply_kb_sync(db: dict, uid: str) -> ReplyKeyboardMarkup:
    url = build_webapp_url_sync(db, uid)
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Запустить BLUB Mini App", web_app=WebAppInfo(url=url))],
        ],
        resize_keyboard=True,
    )


async def send_stars_invoice(bot: Bot, chat_id: int, user_id: int, stars: int) -> None:
    stars = max(1, min(100000, int(stars)))
    payload = json.dumps({"type": "stars_deposit", "user_id": user_id, "stars": stars})
    await bot.send_invoice(
        chat_id=chat_id,
        title=f"Пополнение баланса BLUB ({stars} звёзд)",
        description=f"Зачисление {stars} Telegram Stars в баланс BLUB по курсу 1:1",
        payload=payload,
        currency="XTR",
        prices=[LabeledPrice(label=f"{stars} Telegram Stars", amount=stars)],
    )


def _verify_internal_signature(body_bytes: bytes, signature: str) -> bool:
    if not API_SECRET:
        return False
    expected = hmac.new(API_SECRET.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def _crash_multiplier(started_at: float, now: float | None = None) -> float:
    elapsed = max(0.0, (now or time.time()) - started_at)
    return min(100.0, max(1.0, math.exp(elapsed * 0.12)))


async def crash_round_loop() -> None:
    rng = random.SystemRandom()
    while True:
        now = time.time()
        if CRASH_ROUND["phase"] == "betting" and now >= float(CRASH_ROUND["betting_ends"]):
            roll = rng.random()
            crash_point = 1.0 if roll < 0.03 else min(100.0, 0.97 / max(0.0001, 1.0 - roll))
            CRASH_ROUND.update({
                "phase": "running", "started_at": now,
                "crash_point": max(1.0, round(crash_point, 2))
            })
        elif CRASH_ROUND["phase"] == "running":
            multiplier = _crash_multiplier(float(CRASH_ROUND["started_at"]), now)
            crashed = multiplier >= float(CRASH_ROUND["crash_point"])
            participants = CRASH_ROUND.get("participants") or {}
            due = [
                (uid, participant) for uid, participant in list(participants.items())
                if crashed or (
                    float(participant.get("auto_cashout", 0) or 0) >= 1.1
                    and multiplier >= float(participant.get("auto_cashout", 0))
                    and float(participant.get("auto_cashout", 0)) < float(CRASH_ROUND["crash_point"])
                )
            ]
            if due:
                async with DB_LOCK:
                    db = await asyncio.to_thread(load_db_sync)
                    users = db.get("users") or {}
                    settled_count = 0
                    for uid, participant in due:
                        player = users.get(str(uid))
                        if not isinstance(player, dict):
                            participants.pop(uid, None)
                            continue
                        active = player.get("active_crash")
                        if not isinstance(active, dict) or active.get("round_id") != CRASH_ROUND["round_id"]:
                            participants.pop(uid, None)
                            continue
                        bet = _to_int_stars(active.get("bet", 0))
                        auto = float(active.get("auto_cashout", 0) or 0)
                        if not crashed and auto >= 1.1 and auto < float(CRASH_ROUND["crash_point"]):
                            payout = int(bet * auto)
                            player["balance_stars"] = _to_int_stars(player.get("balance_stars", 0)) + payout
                            if payout > bet:
                                player["wins_count"] = _to_int_stars(player.get("wins_count", 0)) + 1
                            if payout > _to_int_stars(player.get("best_win_stars", 0)):
                                player["best_win_stars"] = payout
                                player["best_win_mult"] = int(round(auto))
                                player["best_win_game"] = "Краш"
                        player["games_played"] = _to_int_stars(player.get("games_played", 0)) + 1
                        player.pop("active_crash", None)
                        participants.pop(uid, None)
                        settled_count += 1
                    if settled_count:
                        db["global_stats"]["total_games_played"] = _to_int_stars(db["global_stats"].get("total_games_played", 0)) + settled_count
                        await asyncio.to_thread(save_db_sync, db)
            if crashed:
                CRASH_ROUND["phase"] = "crashed"
                CRASH_ROUND["crashed_at"] = now
        elif CRASH_ROUND["phase"] == "crashed" and now - float(CRASH_ROUND["crashed_at"]) >= 4:
            CRASH_ROUND.update({
                "round_id": str(time.time_ns()),
                "phase": "betting",
                "betting_ends": now + 10,
                "started_at": 0.0,
                "crash_point": 0.0,
                "players": 0,
                "participants": {},
                "crashed_at": 0.0,
            })
        await asyncio.sleep(0.1)


def _mines_multiplier(mines_count: int, safe_revealed: int) -> float:
    if safe_revealed <= 0:
        return 1.0
    multiplier = 0.97
    for step in range(safe_revealed):
        multiplier *= (25 - step) / (25 - mines_count - step)
    return round(multiplier, 4)


def _append_live_feed(db: dict, entry: dict) -> None:
    feed = db.setdefault("live_feed", [])
    feed.insert(0, entry)
    del feed[LIVE_FEED_MAX:]


def _roll_case_drop(drops: list, luck_offset: int = 0) -> dict:
    # Every player's odds come from the same published case table.
    # Per-user luck_offset is intentionally ignored. SystemRandom uses the OS RNG.
    valid = [d for d in drops if float(d.get("chance", 0)) > 0]
    total = sum(float(d.get("chance", 0)) for d in valid)
    if not valid or total <= 0:
        return {}
    roll = random.SystemRandom().random() * total
    cumulative = 0.0
    for d in valid:
        cumulative += float(d.get("chance", 0))
        if roll < cumulative:
            return dict(d)
    return dict(valid[-1])


def _get_or_create_user(db: dict, uid: str) -> dict:
    users = db.setdefault("users", {})
    user = users.get(uid)
    if not isinstance(user, dict):
        user = _default_user(uid)
        users[uid] = user
    return user


def _verified_telegram_user(request: web.Request):
    if not API_BOT_TOKEN:
        return None
    init_data = request.headers.get("X-Telegram-Init-Data", "")
    if not init_data:
        return None
    try:
        pairs = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash", "")
        if not received_hash:
            return None
        check_string = "\n".join(f"{key}={value}" for key, value in sorted(pairs.items()))
        secret_key = hmac.new(b"WebAppData", API_BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()
        expected_hash = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_hash, received_hash):
            return None
        auth_date = int(pairs.get("auth_date", "0"))
        now = int(time.time())
        if auth_date > now + 60 or now - auth_date > 86400:
            return None
        user_data = json.loads(pairs.get("user", "{}"))
        return user_data if isinstance(user_data, dict) and user_data.get("id") else None
    except Exception:
        return None


def _expire_withdrawal_holds(user: dict, now_ts: int) -> list:
    """Finalize withdrawal holds that have passed their 10-minute cancellation window."""
    inventory = list(user.get("inventory") or [])
    withdrawals = list(user.get("withdrawals") or [])
    requests_by_id = {
        str(item.get("request_id")): item
        for item in withdrawals
        if isinstance(item, dict) and item.get("request_id")
    }
    remaining_inventory = []
    expired_requests = []

    for item in inventory:
        if not isinstance(item, dict):
            remaining_inventory.append(item)
            continue
        hold = item.get("withdrawal_hold")
        if not isinstance(hold, dict):
            remaining_inventory.append(item)
            continue
        expires_at = int(hold.get("expires_at", 0) or 0)
        if expires_at > now_ts:
            remaining_inventory.append(item)
            continue

        request_id = str(hold.get("request_id") or "")
        gift_snapshot = dict(item)
        gift_snapshot.pop("withdrawal_hold", None)
        withdrawal = requests_by_id.get(request_id)
        if withdrawal is None:
            withdrawal = {
                "request_id": request_id,
                "created_at": int(hold.get("created_at", now_ts) or now_ts),
            }
            withdrawals.append(withdrawal)
            requests_by_id[request_id] = withdrawal
        withdrawal.update({
            "gift": gift_snapshot,
            "gift_id": str(item.get("giftId", "")),
            "status": "ready",
            "confirmed_at": now_ts,
        })
        expired_requests.append(withdrawal)

    if expired_requests:
        user["inventory"] = remaining_inventory
        user["withdrawals"] = withdrawals[-100:]
    return expired_requests


async def api_state(request: web.Request) -> web.Response:
    uid = request.query.get("uid", "").strip()
    verified_user = _verified_telegram_user(request)
    if not uid or not verified_user or str(verified_user.get("id")) != uid:
        return web.json_response({"error": "unauthorized Telegram session"}, status=401)
    if not uid:
        return web.json_response({"error": "uid required"}, status=400)

    async with DB_LOCK:
        db = await asyncio.to_thread(load_db_sync)
        user = _get_or_create_user(db, uid)
        now = int(time.time())
        _expire_withdrawal_holds(user, now)
        pending = list(user.get("pending_bets") or [])
        active = []
        refunded = 0
        for item in pending:
            if now - int(item.get("created_at", 0) or 0) > 900:
                refunded += _to_int_stars(item.get("bet", 0))
            else:
                active.append(item)
        if refunded:
            user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + refunded
        user["pending_bets"] = active
        active_mines = user.get("active_mines")
        if isinstance(active_mines, dict) and now - int(active_mines.get("created_at", 0) or 0) > 900:
            user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + _to_int_stars(active_mines.get("bet", 0))
            user.pop("active_mines", None)
        active_mines_public = None
        if isinstance(user.get("active_mines"), dict):
            game = user["active_mines"]
            active_mines_public = {
                "game_id": game.get("game_id"),
                "bet": _to_int_stars(game.get("bet", 0)),
                "mines_count": int(game.get("mines_count", 5)),
                "revealed": list(game.get("revealed") or []),
            }
        active_blackjack_public = None
        if isinstance(user.get("active_blackjack"), dict):
            game = user["active_blackjack"]
            if now - int(game.get("created_at", 0) or 0) > 900:
                user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + _to_int_stars(game.get("bet", 0))
                user.pop("active_blackjack", None)
            else:
                active_blackjack_public = _blackjack_public(game)
        user["last_seen_ts"] = now
        user["updated_at"] = datetime.now(timezone.utc).isoformat()
        db.setdefault("notifications", [])
        user.setdefault("read_notifications", [])
        await asyncio.to_thread(save_db_sync, db)
        is_adm = is_user_admin_sync(db, uid)
        players_map = {k: _public_user_view(v) for k, v in (db.get("users") or {}).items() if isinstance(v, dict)} if is_adm else {}
        online_count = sum(
            1 for player in (db.get("users") or {}).values()
            if isinstance(player, dict)
            and now - int(player.get("last_seen_ts", 0) or 0) <= 60
        )
        return web.json_response({
            "user": _public_user_view(user),
            "online_count": online_count,
            "active_mines": active_mines_public,
            "active_blackjack": active_blackjack_public,
            "case_catalog": {
                case_id: {
                    "name": cfg.get("name", case_id),
                    "price": int(cfg.get("price", 0)),
                    "daily": bool(cfg.get("daily")),
                    "drops": list(cfg.get("drops") or []),
                    "rtp_percent": cfg.get("rtp_percent", 100.0 if cfg.get("daily") else None),
                    "house_edge_percent": cfg.get("house_edge_percent", 0.0 if cfg.get("daily") else None),
                    "max_prize_stars": cfg.get("max_prize_stars", GIFT_VALUES.get("teddy_15", 0) if cfg.get("daily") else None),
                    "max_prize_multiplier": cfg.get("max_prize_multiplier", None),
                }
                for case_id, cfg in CASE_CATALOG.items()
            },
            "live_feed": db.get("live_feed", []),
            "notifications": [n for n in db.get("notifications", []) if not n.get("target_uid") or str(n.get("target_uid")) == uid],
            "app_config": db.get("app_config", {}),
            "promos": db.get("promos", {}) if is_adm else {},
            "is_admin": is_adm,
            "admins": get_admins_list_sync(db) if is_adm else [],
            "players": players_map,
        })




def _blackjack_card_value(card: str) -> int:
    rank = str(card)[:-1]
    if rank in ("J", "Q", "K"):
        return 10
    if rank == "A":
        return 11
    return int(rank)


def _blackjack_hand_value(hand: list[str]) -> tuple[int, bool]:
    total = sum(_blackjack_card_value(card) for card in hand)
    aces = sum(1 for card in hand if str(card)[:-1] == "A")
    while total > 21 and aces:
        total -= 10
        aces -= 1
    soft = any(str(card)[:-1] == "A" for card in hand) and total <= 21 and sum(_blackjack_card_value(card) for card in hand) == total + 10 * aces
    return total, soft


def _blackjack_new_shoe() -> list[str]:
    deck = [rank + suit for suit in ("S", "H", "D", "C") for rank in ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")]
    random.SystemRandom().shuffle(deck)
    return deck


def _blackjack_public(game: dict, reveal_dealer: bool = False) -> dict:
    dealer = list(game.get("dealer") or [])
    if not reveal_dealer and len(dealer) > 1:
        dealer = [dealer[0], "??"]
    player = list(game.get("player") or [])
    player_total, _ = _blackjack_hand_value(player)
    dealer_total = _blackjack_hand_value(list(game.get("dealer") or []))[0] if reveal_dealer else None
    return {"bet": int(game.get("bet", 0)), "player": player, "dealer": dealer, "player_total": player_total, "dealer_total": dealer_total, "status": game.get("status", "playing"), "result": game.get("result")}


async def api_action(request: web.Request) -> web.Response:
    raw = await request.read()
    sig = request.headers.get("X-Signature", "")
    if not _verify_internal_signature(raw, sig):
        return web.json_response({"error": "bad signature"}, status=403)

    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        return web.json_response({"error": "bad json"}, status=400)

    uid = str(data.get("uid", "")).strip()
    verified_user = _verified_telegram_user(request)
    if not verified_user or str(verified_user.get("id")) != uid:
        return web.json_response({"error": "unauthorized Telegram session"}, status=401)
    action = data.get("action", "")
    if not uid or not action:
        return web.json_response({"error": "uid+action required"}, status=400)

    now_ts = int(time.time())

    async with DB_LOCK:
        db = await asyncio.to_thread(load_db_sync)
        user = _get_or_create_user(db, uid)
        if action != "admin_update_user":
            if user.get("banned"):
                return web.json_response({"error": "banned"}, status=403)
            if int(user.get("restricted_until", 0) or 0) > now_ts:
                return web.json_response({"error": "restricted"}, status=403)

        _expire_withdrawal_holds(user, now_ts)
        result = {"ok": True}

        if action == "sync_profile":
            p = data.get("payload") or {}
            for f in ("first_name", "username", "photo_url", "active_mode"):
                if f in p and isinstance(p[f], str):
                    user[f] = p[f]
            user["last_seen_ts"] = now_ts

        elif action == "case_open":
            p = data.get("payload") or {}
            case_id = str(p.get("case_id", ""))
            case_cfg = CASE_CATALOG.get(case_id)
            if not case_cfg:
                return web.json_response({"error": "unknown case"}, status=400)
            price = int(case_cfg["price"])
            is_daily = bool(case_cfg["daily"])
            if is_daily:
                last = int(user.get("last_free_case_ts", 0) or 0)
                if now_ts - last < DAILY_CASE_COOLDOWN_SEC:
                    rem = DAILY_CASE_COOLDOWN_SEC - (now_ts - last)
                    return web.json_response({"error": f"daily cooldown: {rem}s left"}, status=400)
                user["last_free_case_ts"] = now_ts
            else:
                if _to_int_stars(user.get("balance_stars", 0)) < price:
                    return web.json_response({"error": "Недостаточно средств."}, status=400)
                user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) - price
                user["turnover_stars"] = _to_int_stars(user.get("turnover_stars", 0)) + price
                user["rakeback_stars"] = _to_int_stars(user.get("rakeback_stars", 0)) + price // 200
                user["staking_stars"] = _to_int_stars(user.get("staking_stars", 0)) + price // 40
            drop = _roll_case_drop(case_cfg["drops"], int(user.get("luck_offset", 0) or 0))
            gift_id = str(drop.get("giftId", ""))
            if gift_id in STAR_REWARDS:
                reward = GIFT_VALUES[gift_id]
                user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + reward
                result["credited"] = reward
            elif gift_id in GIFT_VALUES:
                inv = list(user.get("inventory") or [])
                inv.append({"giftId": gift_id, "obtainedAt": datetime.now(timezone.utc).isoformat()})
                user["inventory"] = inv
                result["gift_added"] = True
            user["cases_opened"] = _to_int_stars(user.get("cases_opened", 0)) + 1
            db["global_stats"]["total_cases_opened"] = _to_int_stars(db["global_stats"].get("total_cases_opened", 0)) + 1
            user["last_seen_ts"] = now_ts
            result["drop"] = {"giftId": gift_id}
            result["case_id"] = case_id
            result["case_economy"] = {
                "rtp_percent": case_cfg.get("rtp_percent", 100.0 if is_daily else None),
                "house_edge_percent": case_cfg.get("house_edge_percent", 0.0 if is_daily else None),
                "max_prize_stars": case_cfg.get("max_prize_stars"),
                "max_prize_multiplier": case_cfg.get("max_prize_multiplier"),
                "drops": list(case_cfg.get("drops") or []),
            }
            if gift_id and gift_id not in STAR_REWARDS:
                gift_names = {
                    "teddy_15": "Мишка", "rose": "Eternal Rose", "cake": "Berry Cake",
                    "diamond": "Gem", "flamingo": "Pool Float",
                    "ramen": "Spicy Ramen", "carousel": "Royal Carousel",
                    "peach": "Precious Peach", "saber": "Plasma Saber",
                    "helmet": "Heroic Helmet", "cap": "Durov's Cap", "pepe": "Plush Pepe"
                }
                _append_live_feed(db, {
                    "user": user.get("username") or user.get("first_name") or "Игрок",
                    "gift": gift_names.get(gift_id, gift_id),
                    "gift_id": gift_id,
                    "mode": "Кейс",
                    "ts": now_ts,
                })

        elif action == "sell_gift":
            p = data.get("payload") or {}
            idx = int(p.get("index", -1))
            inv = list(user.get("inventory") or [])
            if 0 <= idx < len(inv):
                if isinstance(inv[idx], dict) and isinstance(inv[idx].get("withdrawal_hold"), dict):
                    return web.json_response({"error": "Подарок зарезервирован для вывода. Сначала отмените вывод."}, status=400)
                sold = inv.pop(idx)
                user["inventory"] = inv
                gift_id = str(sold.get("giftId", ""))
                price = GIFT_VALUES.get(gift_id, TELEGRAM_GIFT_VALUES.get(gift_id))
                if price is None:
                    return web.json_response({"error": "unknown gift value"}, status=400)
                user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + price
                result["sold"] = sold
                result["credited"] = price
            else:
                return web.json_response({"error": "bad index"}, status=400)

        elif action == "withdraw_gift":
            p = data.get("payload") or {}
            idx = int(p.get("index", -1))
            inventory = list(user.get("inventory") or [])
            if not 0 <= idx < len(inventory):
                return web.json_response({"error": "Подарок не найден в инвентаре."}, status=400)
            if not bool(user.get("withdrawals_enabled", True)):
                return web.json_response({"error": "Пополните аккаунт на 150 ★ для вывода."}, status=403)
            gift = inventory[idx]
            if isinstance(gift.get("withdrawal_hold"), dict):
                return web.json_response({"error": "Вывод этого подарка уже оформлен."}, status=400)
            gift_id = str(gift.get("giftId", ""))
            gift_value = GIFT_VALUES.get(gift_id, TELEGRAM_GIFT_VALUES.get(gift_id))
            if gift_value is None or int(gift_value) < 150:
                return web.json_response({"error": "Для вывода доступен подарок стоимостью от 150 ★."}, status=400)
            request_id = str(time.time_ns())
            expires_at = now_ts + WITHDRAWAL_CANCEL_WINDOW_SEC
            gift = dict(gift)
            gift["withdrawal_hold"] = {
                "request_id": request_id,
                "created_at": now_ts,
                "expires_at": expires_at,
            }
            inventory[idx] = gift
            user["inventory"] = inventory
            gift_snapshot = dict(gift)
            gift_snapshot.pop("withdrawal_hold", None)
            request_item = {
                "request_id": request_id,
                "gift": gift_snapshot,
                "gift_id": gift_id,
                "status": "cancel_window",
                "created_at": now_ts,
                "cancel_until": expires_at,
            }
            withdrawals = list(user.get("withdrawals") or [])
            withdrawals.append(request_item)
            user["withdrawals"] = withdrawals[-100:]
            result["withdrawal"] = request_item
            if API_BOT is not None:
                try:
                    await API_BOT.send_message(
                        chat_id=int(ROOT_ADMIN_ID),
                        text=(
                            "Новая заявка на вывод подарка BLUB\n"
                            f"Игрок: {user.get('first_name') or 'Игрок'} (@{user.get('username') or '—'})\n"
                            f"Telegram ID: {uid}\n"
                            f"Подарок: {request_item['gift_id']}\n"
                            f"Заявка: {request_id}\n"
                            "Отмена игроком доступна 10 минут. Не обрабатывать до окончания таймера."
                        )
                    )
                except Exception as exc:
                    print(f"[withdraw] admin notification failed: {exc}")

        elif action == "cancel_withdrawal":
            p = data.get("payload") or {}
            request_id = str(p.get("request_id") or "")
            inventory = list(user.get("inventory") or [])
            cancelled_item = None
            for item in inventory:
                if not isinstance(item, dict):
                    continue
                hold = item.get("withdrawal_hold")
                if isinstance(hold, dict) and str(hold.get("request_id") or "") == request_id:
                    if int(hold.get("expires_at", 0) or 0) <= now_ts:
                        return web.json_response({"error": "Время отмены вывода уже закончилось."}, status=400)
                    item.pop("withdrawal_hold", None)
                    cancelled_item = item
                    break
            if cancelled_item is None:
                return web.json_response({"error": "Активная заявка на вывод не найдена."}, status=404)
            user["inventory"] = inventory
            withdrawals = list(user.get("withdrawals") or [])
            for withdrawal in withdrawals:
                if isinstance(withdrawal, dict) and str(withdrawal.get("request_id")) == request_id:
                    withdrawal["status"] = "cancelled"
                    withdrawal["cancelled_at"] = now_ts
                    break
            user["withdrawals"] = withdrawals[-100:]
            result["cancelled_withdrawal"] = {"request_id": request_id, "gift_id": str(cancelled_item.get("giftId", ""))}
            if API_BOT is not None:
                try:
                    await API_BOT.send_message(
                        chat_id=int(ROOT_ADMIN_ID),
                        text=(
                            "Игрок отменил заявку на вывод BLUB\n"
                            f"Telegram ID: {uid}\n"
                            f"Подарок: {cancelled_item.get('giftId', '')}\n"
                            f"Заявка: {request_id}\n"
                            "Подарок остаётся в инвентаре игрока."
                        )
                    )
                except Exception as exc:
                    print(f"[withdraw] cancellation notification failed: {exc}")

        elif action == "promo":
            p = data.get("payload") or {}
            code = str(p.get("code", "")).strip().upper()
            promos = db.setdefault("promos", {})
            promo = promos.get(code)
            used = list(user.get("used_promos") or [])
            if not code or code in used or not isinstance(promo, dict):
                return web.json_response({"error": "Промокод недействителен или уже использован."}, status=400)
            used.append(code)
            user["used_promos"] = used
            if promo.get("type") == "deposit_percent":
                user["pending_deposit_bonus_percent"] = max(int(user.get("pending_deposit_bonus_percent", 0) or 0), min(200, int(promo.get("value", 0) or 0)))
                result["credited"] = 0
                result["deposit_bonus_percent"] = user["pending_deposit_bonus_percent"]
            else:
                credited = _to_int_stars(promo.get("value", 0))
                user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + credited
                result["credited"] = credited
            promo["uses"] = int(promo.get("uses", 0) or 0) + 1

        elif action == "claim_bonus":
            p = data.get("payload") or {}
            field = {"rakeback": "rakeback_stars", "cashback": "cashback_stars", "staking": "staking_stars"}.get(p.get("type", ""))
            if not field:
                return web.json_response({"error": "bad bonus"}, status=400)
            amount = _to_int_stars(user.get(field, 0))
            user[field] = 0
            user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + amount
            result["credited"] = amount

        elif action == "crash_join":
            p = data.get("payload") or {}
            bet = _to_int_stars(p.get("bet", 0))
            auto = float(p.get("auto_cashout", 0) or 0)
            if bet < 1 or (auto and (auto < 1.1 or auto > 100)):
                return web.json_response({"error": "Некорректная ставка или авто-вывод."}, status=400)
            if isinstance(user.get("active_blackjack"), dict):
                return web.json_response({"error": "Сначала завершите Blackjack."}, status=409)
            if CRASH_ROUND["phase"] != "betting" or now_ts >= float(CRASH_ROUND["betting_ends"]):
                return web.json_response({"error": "Приём ставок на этот раунд закрыт."}, status=409)
            if isinstance(user.get("active_crash"), dict):
                return web.json_response({"error": "У вас уже есть ставка в раунде."}, status=409)
            if _to_int_stars(user.get("balance_stars", 0)) < bet:
                return web.json_response({"error": "no money"}, status=400)
            user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) - bet
            user["turnover_stars"] = _to_int_stars(user.get("turnover_stars", 0)) + bet
            user["active_crash"] = {
                "round_id": CRASH_ROUND["round_id"], "bet": bet,
                "auto_cashout": auto, "created_at": now_ts
            }
            CRASH_ROUND["players"] = int(CRASH_ROUND.get("players", 0)) + 1
            CRASH_ROUND.setdefault("participants", {})[uid] = {"auto_cashout": auto, "bet": bet}
            CRASH_ROUND.setdefault("checked_users", set()).add(uid)
            result["crash"] = {"joined": True, "round_id": CRASH_ROUND["round_id"], "bet": bet}

        elif action == "crash_cashout":
            active = user.get("active_crash")
            if not isinstance(active, dict) or active.get("round_id") != CRASH_ROUND["round_id"]:
                return web.json_response({"error": "У вас нет активной ставки в этом раунде."}, status=409)
            if CRASH_ROUND["phase"] != "running":
                return web.json_response({"error": "Раунд ещё не начался или уже завершён."}, status=409)
            multiplier = _crash_multiplier(float(CRASH_ROUND["started_at"]), time.time())
            if multiplier >= float(CRASH_ROUND["crash_point"]):
                return web.json_response({"error": "Слишком поздно: раунд уже завершился."}, status=409)
            auto = float(active.get("auto_cashout", 0) or 0)
            if auto >= 1.1:
                multiplier = min(multiplier, auto)
            bet = _to_int_stars(active.get("bet", 0))
            win = int(bet * multiplier)
            user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + win
            user["games_played"] = _to_int_stars(user.get("games_played", 0)) + 1
            db["global_stats"]["total_games_played"] = _to_int_stars(db["global_stats"].get("total_games_played", 0)) + 1
            if win > bet:
                user["wins_count"] = _to_int_stars(user.get("wins_count", 0)) + 1
            if win > _to_int_stars(user.get("best_win_stars", 0)):
                user["best_win_stars"] = win
                user["best_win_mult"] = int(round(multiplier))
                user["best_win_game"] = "Краш"
            user.pop("active_crash", None)
            (CRASH_ROUND.get("participants") or {}).pop(uid, None)
            result["crash"] = {"cashed_out": True, "win": win, "multiplier": multiplier}

        elif action == "upgrade_gift":
            p = data.get("payload") or {}
            inventory = list(user.get("inventory") or [])
            inventory_index = int(p.get("inventory_index", -1))
            target_gift_id = str(p.get("target_gift_id", ""))
            if not 0 <= inventory_index < len(inventory):
                return web.json_response({"error": "Выберите подарок из инвентаря."}, status=400)
            if (target_gift_id not in GIFT_VALUES and target_gift_id not in TELEGRAM_GIFT_VALUES) or target_gift_id in STAR_REWARDS:
                return web.json_response({"error": "Выбранная цель недоступна для апгрейда."}, status=400)
            source_item = inventory[inventory_index]
            if isinstance(source_item.get("withdrawal_hold"), dict):
                return web.json_response({"error": "Подарок зарезервирован для вывода. Сначала отмените вывод."}, status=400)
            source_gift_id = str(source_item.get("giftId", ""))
            source_value = GIFT_VALUES.get(source_gift_id, TELEGRAM_GIFT_VALUES.get(source_gift_id))
            target_value = GIFT_VALUES.get(target_gift_id, TELEGRAM_GIFT_VALUES.get(target_gift_id))
            if source_value is None or target_value is None or source_gift_id in STAR_REWARDS:
                return web.json_response({"error": "Исходный предмет нельзя улучшить."}, status=400)
            if target_value <= source_value:
                return web.json_response({"error": "Целевой подарок должен быть дороже исходного."}, status=400)
            chance = min(95.0, max(1.0, round((source_value / target_value) * 90.0, 2)))
            roll = random.SystemRandom().random() * 100.0
            won = roll < chance
            inventory.pop(inventory_index)
            if won:
                inventory.append({
                    "giftId": target_gift_id,
                    "obtainedAt": datetime.now(timezone.utc).isoformat(),
                    "upgraded_from": source_gift_id,
                })
            user["inventory"] = inventory
            user["games_played"] = _to_int_stars(user.get("games_played", 0)) + 1
            db["global_stats"]["total_games_played"] = _to_int_stars(db["global_stats"].get("total_games_played", 0)) + 1
            if won:
                user["wins_count"] = _to_int_stars(user.get("wins_count", 0)) + 1
            result["upgrade"] = {
                "won": won, "chance": chance, "roll": round(roll, 3),
                "source_gift_id": source_gift_id,
                "target_gift_id": target_gift_id,
            }

        elif action == "mines_start":
            p = data.get("payload") or {}
            bet = _to_int_stars(p.get("bet", 0))
            try:
                mines_count = int(p.get("mines_count", 5))
            except (TypeError, ValueError):
                return web.json_response({"error": "Введите от 1 до 24 мин."}, status=400)
            if bet < 1 or not 1 <= mines_count <= 24:
                return web.json_response({"error": "Ставка должна быть от 1, количество мин — от 1 до 24."}, status=400)
            if isinstance(user.get("active_blackjack"), dict):
                return web.json_response({"error": "Сначала завершите Blackjack."}, status=409)
            if isinstance(user.get("active_mines"), dict):
                active = user["active_mines"]
                return web.json_response({
                    "ok": True,
                    "mines": {"game_id": active.get("game_id"), "bet": _to_int_stars(active.get("bet", 0)), "mines_count": int(active.get("mines_count", 5)), "revealed": list(active.get("revealed") or [])},
                    "resumed": True,
                    "user": _public_user_view(user)
                })
            if _to_int_stars(user.get("balance_stars", 0)) < bet:
                return web.json_response({"error": "no money"}, status=400)
            user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) - bet
            user["turnover_stars"] = _to_int_stars(user.get("turnover_stars", 0)) + bet
            user["rakeback_stars"] = _to_int_stars(user.get("rakeback_stars", 0)) + bet // 200
            user["staking_stars"] = _to_int_stars(user.get("staking_stars", 0)) + bet // 40
            mine_positions = random.SystemRandom().sample(range(25), mines_count)
            game_id = str(time.time_ns())
            user["active_mines"] = {
                "game_id": game_id, "bet": bet, "mines_count": mines_count,
                "mine_positions": mine_positions, "revealed": [],
                "created_at": now_ts
            }
            result["mines"] = {"game_id": game_id, "bet": bet, "mines_count": mines_count, "revealed": []}

        elif action == "mines_reveal":
            p = data.get("payload") or {}
            game = user.get("active_mines")
            if not isinstance(game, dict) or str(p.get("game_id")) != str(game.get("game_id")):
                return web.json_response({"error": "Раунд Mines не найден."}, status=409)
            index = int(p.get("index", -1))
            if not 0 <= index < 25:
                return web.json_response({"error": "Некорректная клетка."}, status=400)
            revealed = list(game.get("revealed") or [])
            if index in revealed:
                return web.json_response({"error": "Эта клетка уже открыта."}, status=409)
            if index in [int(v) for v in game.get("mine_positions", [])]:
                user.pop("active_mines", None)
                user["games_played"] = _to_int_stars(user.get("games_played", 0)) + 1
                db["global_stats"]["total_games_played"] = _to_int_stars(db["global_stats"].get("total_games_played", 0)) + 1
                result["mines"] = {"hit": True, "mine_positions": game.get("mine_positions", []), "revealed": revealed + [index], "win": 0}
            else:
                revealed.append(index)
                game["revealed"] = revealed
                multiplier = _mines_multiplier(int(game["mines_count"]), len(revealed))
                result["mines"] = {
                    "hit": False, "revealed": revealed, "multiplier": multiplier,
                    "win_preview": int(int(game["bet"]) * multiplier)
                }

        elif action == "mines_cashout":
            p = data.get("payload") or {}
            game = user.get("active_mines")
            if not isinstance(game, dict) or str(p.get("game_id")) != str(game.get("game_id")):
                return web.json_response({"error": "Раунд Mines не найден."}, status=409)
            safe_count = len(game.get("revealed") or [])
            if safe_count < 1:
                return web.json_response({"error": "Сначала откройте безопасную клетку."}, status=400)
            multiplier = _mines_multiplier(int(game["mines_count"]), safe_count)
            win = int(int(game["bet"]) * multiplier)
            user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + win
            user["games_played"] = _to_int_stars(user.get("games_played", 0)) + 1
            db["global_stats"]["total_games_played"] = _to_int_stars(db["global_stats"].get("total_games_played", 0)) + 1
            if win > int(game["bet"]):
                user["wins_count"] = _to_int_stars(user.get("wins_count", 0)) + 1
            if win > _to_int_stars(user.get("best_win_stars", 0)):
                user["best_win_stars"] = win
                user["best_win_mult"] = int(round(multiplier))
                user["best_win_game"] = "Мины"
            result["mines"] = {"hit": False, "cashed_out": True, "win": win, "multiplier": multiplier, "revealed": game.get("revealed", [])}
            user.pop("active_mines", None)


        elif action == "blackjack_start":
            p = data.get("payload") or {}
            bet = _to_int_stars(p.get("bet", 0))
            if bet < 1:
                return web.json_response({"error": "Минимальная ставка — 1 ★."}, status=400)
            if isinstance(user.get("active_blackjack"), dict):
                return web.json_response({"error": "У вас уже есть активная раздача. Завершите её."}, status=409)
            if isinstance(user.get("active_mines"), dict) or isinstance(user.get("active_crash"), dict):
                return web.json_response({"error": "Сначала завершите текущую игру."}, status=409)
            if _to_int_stars(user.get("balance_stars", 0)) < bet:
                return web.json_response({"error": "no money"}, status=400)
            shoe = _blackjack_new_shoe()
            player = [shoe.pop(), shoe.pop()]
            dealer = [shoe.pop(), shoe.pop()]
            user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) - bet
            user["turnover_stars"] = _to_int_stars(user.get("turnover_stars", 0)) + bet
            user["rakeback_stars"] = _to_int_stars(user.get("rakeback_stars", 0)) + bet // 200
            user["staking_stars"] = _to_int_stars(user.get("staking_stars", 0)) + bet // 40
            user["active_blackjack"] = {"bet": bet, "shoe": shoe, "player": player, "dealer": dealer, "created_at": now_ts, "status": "playing"}
            result["blackjack"] = _blackjack_public(user["active_blackjack"])

        elif action == "blackjack_hit":
            game = user.get("active_blackjack")
            if not isinstance(game, dict) or game.get("status") != "playing":
                return web.json_response({"error": "Активная раздача не найдена."}, status=409)
            if _blackjack_hand_value(game.get("player") or [])[0] >= 21:
                return web.json_response({"error": "При 21 очке нужно остановиться."}, status=409)
            shoe = list(game.get("shoe") or [])
            if not shoe:
                shoe = _blackjack_new_shoe()
            game.setdefault("player", []).append(shoe.pop())
            game["shoe"] = shoe
            total = _blackjack_hand_value(game["player"])[0]
            if total > 21:
                game["status"] = "finished"
                game["result"] = "bust"
                user["games_played"] = _to_int_stars(user.get("games_played", 0)) + 1
                db["global_stats"]["total_games_played"] = _to_int_stars(db["global_stats"].get("total_games_played", 0)) + 1
                user.pop("active_blackjack", None)
                result["blackjack"] = {**_blackjack_public(game, True), "status": "finished", "result": "bust", "payout": 0}
            else:
                result["blackjack"] = _blackjack_public(game)

        elif action == "blackjack_stand":
            game = user.get("active_blackjack")
            if not isinstance(game, dict) or game.get("status") != "playing":
                return web.json_response({"error": "Активная раздача не найдена."}, status=409)
            player_total = _blackjack_hand_value(game.get("player") or [])[0]
            dealer = list(game.get("dealer") or [])
            shoe = list(game.get("shoe") or [])
            while _blackjack_hand_value(dealer)[0] < 17:
                if not shoe:
                    shoe = _blackjack_new_shoe()
                dealer.append(shoe.pop())
            dealer_total = _blackjack_hand_value(dealer)[0]
            player_natural = player_total == 21 and len(game.get("player") or []) == 2
            dealer_natural = dealer_total == 21 and len(dealer) == 2
            bet = _to_int_stars(game.get("bet", 0))
            if player_total > 21:
                outcome, payout = "bust", 0
            elif player_natural and dealer_natural:
                outcome, payout = "push", bet
            elif dealer_natural:
                outcome, payout = "lose", 0
            elif player_natural:
                outcome, payout = "blackjack", bet + (bet * 3 // 2)
            elif dealer_total > 21 or player_total > dealer_total:
                outcome, payout = "win", bet * 2
            elif player_total == dealer_total:
                outcome, payout = "push", bet
            else:
                outcome, payout = "lose", 0
            user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + payout
            user["games_played"] = _to_int_stars(user.get("games_played", 0)) + 1
            db["global_stats"]["total_games_played"] = _to_int_stars(db["global_stats"].get("total_games_played", 0)) + 1
            if payout > bet:
                user["wins_count"] = _to_int_stars(user.get("wins_count", 0)) + 1
            net_win = payout - bet
            if net_win > _to_int_stars(user.get("best_win_stars", 0)):
                user["best_win_stars"] = net_win
                user["best_win_mult"] = 2 if outcome == "win" else 2.5 if outcome == "blackjack" else 1
                user["best_win_game"] = "Blackjack"
            game["dealer"] = dealer
            game["status"] = "finished"
            game["result"] = outcome
            result["blackjack"] = {**_blackjack_public(game, True), "status": "finished", "result": outcome, "payout": payout, "net": net_win}
            user.pop("active_blackjack", None)

        elif action == "notification_mark_read":
            p = data.get("payload") or {}
            read_ids = list(user.get("read_notifications") or [])
            if p.get("all"):
                visible_ids = [
                    str(n.get("id")) for n in db.get("notifications", [])
                    if not n.get("target_uid") or str(n.get("target_uid")) == uid
                ]
                read_ids = list(dict.fromkeys(read_ids + visible_ids))[-500:]
            else:
                notification_id = str(p.get("notification_id") or "")
                if notification_id:
                    read_ids = list(dict.fromkeys(read_ids + [notification_id]))[-500:]
            user["read_notifications"] = read_ids
            result["user"] = _public_user_view(user)
            result["notifications"] = [
                n for n in db.get("notifications", [])
                if not n.get("target_uid") or str(n.get("target_uid")) == uid
            ]

        elif action == "admin_create_notification":
            if not is_user_admin_sync(db, uid):
                return web.json_response({"error": "forbidden"}, status=403)
            p = data.get("payload") or {}
            title = str(p.get("title") or "").strip()
            body = str(p.get("body") or "").strip()
            target_uid = str(p.get("target_uid") or "").strip()
            if not title or len(title) > 70 or not body or len(body) > 320:
                return web.json_response({"error": "Заголовок и текст обязательны; лимиты 70 и 320 символов."}, status=400)
            if target_uid and target_uid not in db.get("users", {}):
                return web.json_response({"error": "Игрок с таким Telegram ID не найден."}, status=404)
            notification = {
                "id": str(time.time_ns()),
                "title": title,
                "body": body,
                "target_uid": target_uid or None,
                "created_at": now_ts,
            }
            notifications = db.setdefault("notifications", [])
            notifications.insert(0, notification)
            del notifications[200:]
            result["notification"] = notification

        elif action == "admin_create_promo":
            if not is_user_admin_sync(db, uid):
                return web.json_response({"error": "forbidden"}, status=403)
            p = data.get("payload") or {}
            code = str(p.get("code", "")).strip().upper()
            promo_type = str(p.get("type", "balance"))
            value = _to_int_stars(p.get("value", 0))
            if not re.fullmatch(r"[A-Z0-9_-]{3,24}", code):
                return web.json_response({"error": "Код: 3–24 символа A-Z, 0-9, _ или -."}, status=400)
            if value < 1 or (promo_type == "deposit_percent" and value > 200) or promo_type not in ("balance", "deposit_percent"):
                return web.json_response({"error": "Некорректное значение промокода."}, status=400)
            promos = db.setdefault("promos", {})
            if code in promos:
                return web.json_response({"error": "Такой промокод уже существует."}, status=409)
            promos[code] = {"type": promo_type, "value": value, "created_at": now_ts, "uses": 0}
            notifications = db.setdefault("notifications", [])
            notifications.insert(0, {"id": str(time.time_ns()), "title": "Новый промокод", "body": f"Доступен промокод {code}. Открой раздел «Бонусы», чтобы активировать его.", "target_uid": None, "created_at": now_ts})
            del notifications[200:]
            result["promos"] = promos
            result["created_code"] = code

        elif action == "admin_delete_promo":
            if not is_user_admin_sync(db, uid):
                return web.json_response({"error": "forbidden"}, status=403)
            p = data.get("payload") or {}
            code = str(p.get("code", "")).strip().upper()
            db.setdefault("promos", {}).pop(code, None)
            result["promos"] = db.get("promos", {})

        elif action == "admin_update_config":
            if not is_user_admin_sync(db, uid):
                return web.json_response({"error": "forbidden"}, status=403)
            p = data.get("payload") or {}
            config = db.setdefault("app_config", {})
            title = str(p.get("banner_title", config.get("banner_title", ""))).strip()
            body = str(p.get("banner_text", config.get("banner_text", ""))).strip()
            color = str(p.get("banner_color", config.get("banner_color", "#18351f"))).strip()
            if not title or len(title) > 90 or len(body) > 180:
                return web.json_response({"error": "Текст заголовка или описания слишком длинный."}, status=400)
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                return web.json_response({"error": "Цвет должен быть в формате #RRGGBB."}, status=400)
            config.update({"banner_title": title, "banner_text": body, "banner_color": color})
            result["app_config"] = config

        elif action == "admin_update_user":
            if not is_user_admin_sync(db, uid):
                return web.json_response({"error": "forbidden"}, status=403)
            p = data.get("payload") or {}
            target_uid = str(p.get("target_uid") or "")
            op = p.get("op")
            target = db.get("users", {}).get(target_uid)
            if not isinstance(target, dict):
                return web.json_response({"error": "target not found"}, status=404)

            target["updated_at"] = datetime.now(timezone.utc).isoformat()
            if op == "give_stars":
                amt = _to_int_stars(p.get("amount", 0))
                target["balance_stars"] = _to_int_stars(target.get("balance_stars", 0)) + amt
            elif op == "take_stars":
                amt = _to_int_stars(p.get("amount", 0))
                target["balance_stars"] = max(0, _to_int_stars(target.get("balance_stars", 0)) - amt)
            elif op == "give_gift":
                gift_id = p.get("gift_id")
                if gift_id:
                    inv = list(target.get("inventory") or [])
                    inv.append({"giftId": gift_id, "obtainedAt": datetime.now(timezone.utc).isoformat()})
                    target["inventory"] = inv
            elif op == "take_gifts":
                target["inventory"] = []
            elif op == "allow_withdrawals":
                target["withdrawals_enabled"] = True
            elif op == "deny_withdrawals":
                target["withdrawals_enabled"] = False
            elif op == "ban":
                target["banned"] = True
            elif op == "unban":
                target["banned"] = False
                target["restricted_until"] = 0
            elif op == "restrict":
                hours = max(1, int(p.get("hours", 1)))
                target["restricted_until"] = now_ts + hours * 3600
            elif op == "set_luck_offset":
                # Individualized odds are disabled; case probabilities are
                # identical for every player and cannot be changed by admins.
                target["luck_offset"] = 0
                result["notice"] = "Personalized case odds are disabled."
            elif op == "grant_admin":
                db["admins"][target_uid] = True
            elif op == "revoke_admin":
                if target_uid != ROOT_ADMIN_ID:
                    db["admins"][target_uid] = False
            else:
                return web.json_response({"error": "unknown admin op"}, status=400)
            result["target_user"] = _public_user_view(target)

        else:
            return web.json_response({"error": f"unknown action: {action}"}, status=400)

        user["updated_at"] = datetime.now(timezone.utc).isoformat()
        await asyncio.to_thread(save_db_sync, db)
        result["user"] = _public_user_view(user)
        result["live_feed"] = db.get("live_feed", [])
        if is_user_admin_sync(db, uid):
            result["players"] = {k: _public_user_view(v) for k, v in (db.get("users") or {}).items() if isinstance(v, dict)}

    return web.json_response(result)


async def api_create_invoice(request: web.Request) -> web.Response:
    verified_user = _verified_telegram_user(request)
    if not verified_user:
        return web.json_response({"error": "unauthorized Telegram session"}, status=401)
    if API_BOT is None:
        return web.json_response({"error": "Telegram bot is not configured"}, status=503)
    try:
        body = await request.json()
        stars = int(body.get("stars", 0))
    except Exception:
        return web.json_response({"error": "invalid request"}, status=400)
    if stars < 1 or stars > 100000:
        return web.json_response({"error": "Сумма пополнения должна быть от 1 до 100000 звёзд."}, status=400)
    user_id = int(verified_user["id"])
    invoice_payload = json.dumps({
        "type": "stars_deposit", "user_id": user_id, "stars": stars,
        "request_id": str(time.time_ns())
    })
    try:
        invoice_url = await API_BOT.create_invoice_link(
            title="Пополнение BLUB",
            description=f"{stars} Telegram Stars зачисляются на игровой баланс 1:1.",
            payload=invoice_payload,
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label=f"{stars} Telegram Stars", amount=stars)],
        )
        return web.json_response({"invoice_url": invoice_url, "stars": stars})
    except Exception as exc:
        print(f"[invoice] create_invoice_link failed: {exc}")
        return web.json_response({"error": "Не удалось создать счёт Telegram Stars"}, status=502)


async def api_gifts(request: web.Request) -> web.Response:
    if API_BOT is None:
        return web.json_response({"error": "Telegram bot is not configured"}, status=503)
    try:
        available = await API_BOT.get_available_gifts()
        gifts = []
        for gift in available.gifts:
            sticker = gift.sticker
            thumbnail = (
                getattr(sticker, "thumbnail", None)
                or getattr(sticker, "thumb", None)
            )
            image_file_id = thumbnail.file_id if thumbnail else sticker.file_id
            image_kind = (
                "image" if thumbnail
                else "video" if getattr(sticker, "is_video", False)
                else "tgs" if getattr(sticker, "is_animated", False)
                else "image"
            )
            gift_id = str(gift.id)
            star_price = int(gift.star_count)
            TELEGRAM_GIFT_VALUES[gift_id] = star_price
            # Unknown Telegram gifts are not injected into paid case pools.
            # Add new prizes only through the curated, price-checked catalog.
            gifts.append({
                "id": gift_id,
                "star_count": int(gift.star_count),
                "emoji": getattr(sticker, "emoji", "") or "",
                "image_file_id": image_file_id,
                "image_kind": image_kind,
            })
        return web.json_response({"gifts": gifts})
    except Exception as exc:
        print(f"[gifts] get_available_gifts failed: {exc}")
        return web.json_response({"error": "Unable to load Telegram gifts"}, status=502)


async def api_gift_image(request: web.Request) -> web.Response:
    if API_BOT is None:
        return web.json_response({"error": "Telegram bot is not configured"}, status=503)
    file_id = request.query.get("file_id", "").strip()
    if not file_id or len(file_id) > 1024:
        return web.json_response({"error": "file_id required"}, status=400)
    try:
        telegram_file = await API_BOT.get_file(file_id)
        if not telegram_file.file_path:
            return web.json_response({"error": "gift image not found"}, status=404)
        suffix = Path(telegram_file.file_path).suffix.lower()
        output = io.BytesIO()
        await API_BOT.download_file(telegram_file.file_path, destination=output)
        file_bytes = output.getvalue()

        if suffix == ".tgs" or (file_bytes[:2] == b"\x1f\x8b"):
            try:
                file_bytes = gzip.decompress(file_bytes)
                return web.Response(
                    body=file_bytes,
                    content_type="application/json",
                    headers={"Cache-Control": "public, max-age=86400"},
                )
            except (OSError, EOFError):
                return web.json_response({"error": "gift animation could not be decoded"}, status=415)

        content_types = {
            ".webp": "image/webp",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webm": "video/webm",
        }
        content_type = content_types.get(suffix)
        if not content_type:
            return web.json_response({"error": "unsupported gift thumbnail format"}, status=415)
        return web.Response(
            body=file_bytes,
            content_type=content_type,
            headers={"Cache-Control": "public, max-age=86400"},
        )
    except Exception as exc:
        print(f"[gifts] image download failed: {exc}")
        return web.json_response({"error": "Unable to download gift image"}, status=502)


async def api_crash_state(request: web.Request) -> web.Response:
    uid = request.query.get("uid", "").strip()
    verified_user = _verified_telegram_user(request)
    if not uid or not verified_user or str(verified_user.get("id")) != uid:
        return web.json_response({"error": "unauthorized Telegram session"}, status=401)
    checked = CRASH_ROUND.setdefault("checked_users", set())
    if uid not in checked:
        async with DB_LOCK:
            db = await asyncio.to_thread(load_db_sync)
            user = _get_or_create_user(db, uid)
            active = user.get("active_crash")
            if isinstance(active, dict) and active.get("round_id") != CRASH_ROUND["round_id"]:
                user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + _to_int_stars(active.get("bet", 0))
                user.pop("active_crash", None)
                await asyncio.to_thread(save_db_sync, db)
            checked.add(uid)
    now = time.time()
    multiplier = _crash_multiplier(float(CRASH_ROUND["started_at"]), now) if CRASH_ROUND["phase"] == "running" else 1.0
    active_bet = (CRASH_ROUND.get("participants") or {}).get(uid)
    if active_bet:
        active_bet = {**active_bet, "round_id": CRASH_ROUND["round_id"]}
    return web.json_response({
        "round_id": CRASH_ROUND["round_id"],
        "phase": CRASH_ROUND["phase"],
        "betting_seconds": max(0, round(float(CRASH_ROUND["betting_ends"]) - now, 1)) if CRASH_ROUND["phase"] == "betting" else 0,
        "multiplier": multiplier,
        "crash_point": CRASH_ROUND["crash_point"] if CRASH_ROUND["phase"] == "crashed" else None,
        "players": int(CRASH_ROUND.get("players", 0)),
        "active_bet": active_bet,
    })


def create_api_app() -> web.Application:
    app = web.Application()
    app.router.add_get("/api/state", api_state)
    app.router.add_get("/api/crash-state", api_crash_state)
    app.router.add_get("/api/gifts", api_gifts)
    app.router.add_post("/api/create-invoice", api_create_invoice)
    app.router.add_get("/api/gift-image", api_gift_image)
    app.router.add_post("/api/action", api_action)
    return app


async def run_api_server() -> None:
    app = create_api_app()
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, API_HOST, API_PORT)
    await site.start()
    print(f"[api] listening on {API_HOST}:{API_PORT}")


dp = Dispatcher()


@dp.message(CommandStart())
async def cmd_start(message: Message) -> None:
    tg_user = message.from_user
    if not tg_user:
        return

    args = (message.text or "").split(maxsplit=1)
    ref_param = args[1].strip() if len(args) > 1 else ""
    uid = str(tg_user.id)

    async with DB_LOCK:
        db = await asyncio.to_thread(load_db_sync)
        users_obj = db["users"]
        existing = users_obj.get(uid)

        if not isinstance(existing, dict):
            existing = _default_user(uid, tg_user.first_name or "Игрок", tg_user.username or "")
            if ref_param.startswith("ref_"):
                inviter_id = ref_param.replace("ref_", "", 1).strip()
                if inviter_id and inviter_id != uid and isinstance(users_obj.get(inviter_id), dict):
                    inviter = users_obj[inviter_id]
                    existing["invited_by"] = inviter_id
                    inviter["referrals_count"] = _to_int_stars(inviter.get("referrals_count", 0)) + 1
            users_obj[uid] = existing
        else:
            existing["first_name"] = tg_user.first_name or existing.get("first_name", "Игрок")
            existing["username"] = tg_user.username or existing.get("username", "")
            existing["balance_stars"] = _to_int_stars(existing.get("balance_stars", 0))
            existing["last_seen_ts"] = int(time.time())
            existing["updated_at"] = datetime.now(timezone.utc).isoformat()

        await asyncio.to_thread(save_db_sync, db)
        reply_kb = build_webapp_reply_kb_sync(db, uid)
        inline_kb = build_webapp_inline_kb_sync(db, uid)

    if existing.get("banned"):
        await message.answer("Вы заблокированы!")
        return

    await message.answer(
        "Приветствуем!\n\n"
        "Запускай BLUB: кейсы с NFT-подарками (в бесплатном кейсе - Мишка 15 звёзд), множество крутых режимов. Испытай свою удачу!",
        reply_markup=reply_kb,
    )
    await message.answer("Быстрый запуск из сообщения:", reply_markup=inline_kb)


@dp.pre_checkout_query()
async def on_pre_checkout(pre_checkout_query: PreCheckoutQuery) -> None:
    try:
        payload = json.loads(pre_checkout_query.invoice_payload or "{}")
        valid = (
            payload.get("type") == "stars_deposit"
            and str(payload.get("user_id")) == str(pre_checkout_query.from_user.id)
            and int(payload.get("stars", 0)) == int(pre_checkout_query.total_amount)
            and pre_checkout_query.currency == "XTR"
            and int(pre_checkout_query.total_amount) > 0
        )
    except Exception:
        valid = False
    if not valid:
        await pre_checkout_query.answer(ok=False, error_message="Некорректный счёт пополнения.")
        return
    await pre_checkout_query.answer(ok=True)


@dp.message(F.successful_payment)
async def on_successful_payment(message: Message) -> None:
    sp = message.successful_payment
    paid_stars = int(sp.total_amount)
    if sp.currency != "XTR" or paid_stars < 1:
        await message.answer("Не удалось подтвердить платёж Telegram Stars.")
        return
    total_credit = paid_stars
    payment_id = str(sp.telegram_payment_charge_id or "")
    uid = str(message.from_user.id)

    async with DB_LOCK:
        db = await asyncio.to_thread(load_db_sync)
        users_obj = db["users"]
        user = users_obj.get(uid)
        if not isinstance(user, dict):
            user = _default_user(uid, message.from_user.first_name or "Игрок", message.from_user.username or "")
            users_obj[uid] = user

        if user.get("banned"):
            await message.answer("Вы заблокированы!")
            return

        processed = list(user.get("processed_payment_ids") or [])
        if payment_id and payment_id in processed:
            await message.answer("Этот платёж уже был зачислен ранее.")
            return
        bonus_percent = max(0, min(200, int(user.get("pending_deposit_bonus_percent", 0) or 0)))
        bonus_credit = int(paid_stars * bonus_percent / 100)
        total_credit += bonus_credit
        user["pending_deposit_bonus_percent"] = 0
        user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + total_credit
        if payment_id:
            processed.append(payment_id)
            user["processed_payment_ids"] = processed[-200:]
        user["updated_at"] = datetime.now(timezone.utc).isoformat()

        inviter_id = user.get("invited_by")
        if inviter_id and isinstance(users_obj.get(inviter_id), dict):
            inviter = users_obj[inviter_id]
            ref_bonus = int(paid_stars * 0.1)
            inviter["ref_earnings_stars"] = _to_int_stars(inviter.get("ref_earnings_stars", 0)) + ref_bonus
            inviter["balance_stars"] = _to_int_stars(inviter.get("balance_stars", 0)) + ref_bonus

        gstats = db["global_stats"]
        gstats["total_deposits_stars"] = _to_int_stars(gstats.get("total_deposits_stars", 0)) + paid_stars

        await asyncio.to_thread(save_db_sync, db)
        inline_kb = build_webapp_inline_kb_sync(db, uid)

    await message.answer(
        f"Оплата прошла. На ваш баланс зачислено <b>{total_credit} звёзд</b>.",
        parse_mode="HTML",
        reply_markup=inline_kb,
    )


@dp.message(F.web_app_data)
async def on_webapp_data(message: Message, bot: Bot) -> None:
    raw = message.web_app_data.data
    try:
        payload = json.loads(raw)
    except Exception:
        return

    action = payload.get("action")
    uid = str(message.from_user.id)
    now_ts = int(time.time())

    if action == "buy_stars":
        stars = max(1, int(payload.get("stars", 50)))
        await send_stars_invoice(bot, message.chat.id, message.from_user.id, stars)
        return

    if action == "admin_update_user":
        async with DB_LOCK:
            db = await asyncio.to_thread(load_db_sync)
            if not is_user_admin_sync(db, uid):
                return

            target_uid = str(payload.get("target_uid") or "")
            op = payload.get("op")
            target = db.get("users", {}).get(target_uid)
            if not isinstance(target, dict):
                return

            target["updated_at"] = datetime.now(timezone.utc).isoformat()
            if op == "give_stars":
                amt = _to_int_stars(payload.get("amount", 0))
                target["balance_stars"] = _to_int_stars(target.get("balance_stars", 0)) + amt
            elif op == "take_stars":
                amt = _to_int_stars(payload.get("amount", 0))
                target["balance_stars"] = max(0, _to_int_stars(target.get("balance_stars", 0)) - amt)
            elif op == "give_gift":
                gift_id = payload.get("gift_id")
                if gift_id:
                    inv = list(target.get("inventory") or [])
                    inv.append({"giftId": gift_id, "obtainedAt": datetime.now(timezone.utc).isoformat()})
                    target["inventory"] = inv
            elif op == "take_gifts":
                target["inventory"] = []
            elif op == "ban":
                target["banned"] = True
            elif op == "unban":
                target["banned"] = False
                target["restricted_until"] = 0
            elif op == "restrict":
                hours = max(1, int(payload.get("hours", 1)))
                target["restricted_until"] = now_ts + hours * 3600
            elif op == "set_luck_offset":
                # Individualized odds are disabled; case probabilities are
                # identical for every player and cannot be changed by admins.
                target["luck_offset"] = 0
            elif op == "grant_admin":
                db["admins"][target_uid] = True
            elif op == "revoke_admin":
                if target_uid != ROOT_ADMIN_ID:
                    db["admins"][target_uid] = False

            await asyncio.to_thread(save_db_sync, db)


DEMO_BOT_PREFIXES = [
    "Neon", "Lunar", "Pixel", "Crypto", "Silent", "Golden", "Arctic", "Turbo",
    "Lucky", "Shadow", "Cyber", "Velvet", "Solar", "Nova", "Frost"
]
DEMO_BOT_SUFFIXES = [
    "Fox", "Wolf", "Bear", "Raven", "Tiger", "Otter", "Comet", "Ghost",
    "Falcon", "Dragon"
]
DEMO_BOT_NAMES = [
    f"{DEMO_BOT_PREFIXES[i // len(DEMO_BOT_SUFFIXES)]}{DEMO_BOT_SUFFIXES[i % len(DEMO_BOT_SUFFIXES)]}{i + 1:03d}"
    for i in range(150)
]


async def demo_live_activity_loop() -> None:
    """Synthetic BOT activity for the public activity feed; not real player sessions."""
    rng = random.SystemRandom()
    paid_case_ids = [case_id for case_id, cfg in CASE_CATALOG.items() if not cfg.get("daily")]
    bot_queue = list(DEMO_BOT_NAMES)
    rng.shuffle(bot_queue)
    while True:
        await asyncio.sleep(rng.randint(4, 12))
        try:
            if not bot_queue:
                bot_queue = list(DEMO_BOT_NAMES)
                rng.shuffle(bot_queue)
            bot_name = bot_queue.pop()
            case_id = rng.choice(paid_case_ids)
            drop = _roll_case_drop(CASE_CATALOG[case_id]["drops"], 0)
            gift_id = str(drop.get("giftId", ""))
            if not gift_id or gift_id in STAR_REWARDS:
                continue
            async with DB_LOCK:
                db = await asyncio.to_thread(load_db_sync)
                _append_live_feed(db, {
                    "user": bot_name,
                    "gift": gift_id,
                    "gift_id": gift_id,
                    "mode": "Кейс",
                    "is_bot": True,
                    "ts": int(time.time()),
                })
                await asyncio.to_thread(save_db_sync, db)
        except Exception as exc:
            print(f"[live-bot] update failed: {exc}")


async def background_heartbeat_loop() -> None:
    while True:
        await asyncio.sleep(30)
        try:
            async with DB_LOCK:
                db = await asyncio.to_thread(load_db_sync)
                await asyncio.to_thread(save_db_sync, db)
        except Exception:
            pass


async def main() -> None:
    # Start the Mini App API independently of Telegram bot credentials.
    await run_api_server()

    bot_token = load_bot_token(TOKEN_PATH)
    if not bot_token:
        print(f"[boot] BOT_TOKEN missing. Mini App API stays online; configure BOT_TOKEN or {TOKEN_PATH}.")
        asyncio.create_task(background_heartbeat_loop())
        asyncio.create_task(demo_live_activity_loop())
        await asyncio.Event().wait()

    bot = Bot(token=bot_token)
    global API_BOT, API_BOT_TOKEN
    API_BOT = bot
    API_BOT_TOKEN = bot_token

    try:
        await bot.delete_webhook(drop_pending_updates=False)
    except Exception as e:
        print(f"[warn] delete_webhook failed: {e}")

    async with DB_LOCK:
        db = await asyncio.to_thread(load_db_sync)
        db.setdefault("live_feed", [])
        await asyncio.to_thread(save_db_sync, db)

    asyncio.create_task(background_heartbeat_loop())
    asyncio.create_task(demo_live_activity_loop())
    asyncio.create_task(crash_round_loop())

    # Do not let a temporary Telegram outage (or an invalid token during setup)
    # terminate this process: the internal API serves the Mini App in parallel.
    while True:
        try:
            me = await bot.get_me()
            print(f"[boot] Bot @{me.username} (id={me.id}) — polling started")
            await dp.start_polling(bot)
            print("[polling] polling stopped; restarting in 5 seconds")
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[polling] Telegram connection/polling failed: {e}; retrying in 10 seconds")
            await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(main())
