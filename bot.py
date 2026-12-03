import asyncio
import base64
import json
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    WebAppInfo,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "users_db.json"
TOKEN_PATH = DATA_DIR / "token.txt"

WEBAPP_URL = "https://potokenable.github.io/blub-webapp/".strip()
ROOT_ADMIN_ID = "7349265413"

DB_LOCK = asyncio.Lock()


def load_bot_token(path: Path) -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("", encoding="utf-8")
        return ""
    return path.read_text(encoding="utf-8").strip()


def _initial_db() -> dict:
    return {
        "admins": [ROOT_ADMIN_ID],
        "users": {},
        "global_stats": {
            "total_deposits_stars": 0,
            "total_cases_opened": 0,
            "total_games_played": 0,
            "live_feed": [
                {"user": "eqfilly", "gift": "Eternal Rose", "stars": 73, "mode": "Кейс"},
                {"user": "TIHONNEDEBIL", "gift": "Berry Cake", "stars": 36, "mode": "Мины"},
                {"user": "potokvpotoke", "gift": "Astral Diamond", "stars": 145, "mode": "Краш"},
                {"user": "skwazzik", "gift": "Royal Carousel", "stars": 449, "mode": "Апгрейд"},
            ],
        },
    }


def _atomic_write_json(path: Path, data: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp_path.replace(path)


def _read_json_unlocked(path: Path) -> dict:
    if not path.exists():
        data = _initial_db()
        _atomic_write_json(path, data)
        return data
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if "admins" not in data or not isinstance(data["admins"], list):
        data["admins"] = [ROOT_ADMIN_ID]
    if ROOT_ADMIN_ID not in data["admins"]:
        data["admins"].append(ROOT_ADMIN_ID)
    return data


def _default_user(tg_id: int, first_name: str = "Игрок", username: str = "", photo_url: str = "") -> dict:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "tg_id": str(tg_id),
        "first_name": first_name or "Игрок",
        "username": username or "",
        "photo_url": photo_url or "",
        "balance_stars": 100,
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
        "inventory": [],
        "banned": False,
        "restricted_until": 0,
        "luck_offset": 0,
        "active_mode": "В сети",
        "last_seen_ts": int(time.time()),
        "created_at": now,
        "updated_at": now,
    }


def _to_int_stars(val) -> int:
    try:
        return max(0, int(round(float(val))))
    except Exception:
        return 0


def _is_admin(db: dict, uid: str) -> bool:
    return str(uid) == ROOT_ADMIN_ID or str(uid) in [str(x) for x in db.get("admins", [])]


def build_webapp_kb(db: dict, uid: str) -> InlineKeyboardMarkup:
    user = db["users"].get(str(uid)) or _default_user(int(uid))
    is_adm = _is_admin(db, str(uid))

    compact_users = {}
    for k, u in db.get("users", {}).items():
        compact_users[str(k)] = {
            "tg_id": str(u.get("tg_id", k)),
            "first_name": u.get("first_name", "Игрок"),
            "username": u.get("username", ""),
            "photo_url": u.get("photo_url", ""),
            "balance_stars": _to_int_stars(u.get("balance_stars", 0)),
            "turnover_stars": _to_int_stars(u.get("turnover_stars", 0)),
            "games_played": _to_int_stars(u.get("games_played", 0)),
            "wins_count": _to_int_stars(u.get("wins_count", 0)),
            "best_win_stars": _to_int_stars(u.get("best_win_stars", 0)),
            "best_win_mult": _to_int_stars(u.get("best_win_mult", 0)),
            "best_win_game": u.get("best_win_game", "—"),
            "cases_opened": _to_int_stars(u.get("cases_opened", 0)),
            "last_free_case_ts": int(u.get("last_free_case_ts", 0) or 0),
            "cashback_stars": _to_int_stars(u.get("cashback_stars", 0)),
            "rakeback_stars": _to_int_stars(u.get("rakeback_stars", 0)),
            "staking_stars": _to_int_stars(u.get("staking_stars", 0)),
            "ref_earnings_stars": _to_int_stars(u.get("ref_earnings_stars", 0)),
            "used_promos": list(u.get("used_promos") or []),
            "inventory": list(u.get("inventory") or []),
            "banned": bool(u.get("banned", False)),
            "restricted_until": int(u.get("restricted_until", 0) or 0),
            "luck_offset": int(u.get("luck_offset", 0) or 0),
            "active_mode": u.get("active_mode", "В сети"),
            "last_seen_ts": int(u.get("last_seen_ts", 0) or 0),
        }

    bundle = {
        "uid": str(uid),
        "is_admin": is_adm,
        "admins": [str(x) for x in db.get("admins", [ROOT_ADMIN_ID])],
        "user": compact_users.get(str(uid)),
        "players": compact_users if is_adm else {},
    }
    raw_json = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    b64_payload = urllib.parse.quote(base64.urlsafe_b64encode(raw_json).decode("ascii"))

    sep = "&" if "?" in WEBAPP_URL else "?"
    url = f"{WEBAPP_URL}{sep}balance={_to_int_stars(user.get('balance_stars', 0))}&uid={uid}&state={b64_payload}"
    if len(url) > 4000:
        url = f"{WEBAPP_URL}{sep}balance={_to_int_stars(user.get('balance_stars', 0))}&uid={uid}"

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🧪 Открыть BLUB Mini App", web_app=WebAppInfo(url=url))],
        ]
    )


async def send_stars_invoice(bot: Bot, chat_id: int, user_id: int, stars: int) -> None:
    stars = max(1, min(100000, int(stars)))
    payload = json.dumps({"type": "stars_deposit", "user_id": user_id, "stars": stars})
    await bot.send_invoice(
        chat_id=chat_id,
        title=f"Пополнение баланса BLUB ({stars} ⭐️)",
        description=f"Зачисление {stars} Telegram Stars (+5% бонус на счет) в BLUB",
        payload=payload,
        currency="XTR",
        prices=[LabeledPrice(label=f"{stars} Telegram Stars", amount=stars)],
    )


dp = Dispatcher()


@dp.message(CommandStart())
async def cmd_start(message: Message) -> None:
    tg_user = message.from_user
    if not tg_user:
        return

    args = (message.text or "").split(maxsplit=1)
    ref_param = args[1].strip() if len(args) > 1 else ""

    async with DB_LOCK:
        db = _read_json_unlocked(DB_PATH)
        uid = str(tg_user.id)
        if uid not in db["users"]:
            db["users"][uid] = _default_user(tg_user.id, tg_user.first_name or "Игрок", tg_user.username or "")
            if ref_param.startswith("ref_"):
                inviter_id = ref_param.replace("ref_", "", 1).strip()
                if inviter_id and inviter_id != uid and inviter_id in db["users"]:
                    db["users"][uid]["invited_by"] = inviter_id
                    db["users"][inviter_id]["referrals_count"] = int(db["users"][inviter_id].get("referrals_count", 0)) + 1
        else:
            db["users"][uid]["first_name"] = tg_user.first_name or db["users"][uid]["first_name"]
            db["users"][uid]["username"] = tg_user.username or db["users"][uid]["username"]
            db["users"][uid]["balance_stars"] = _to_int_stars(db["users"][uid].get("balance_stars", 0))
            db["users"][uid]["last_seen_ts"] = int(time.time())
            db["users"][uid]["updated_at"] = datetime.now(timezone.utc).isoformat()

        user = db["users"][uid]
        _atomic_write_json(DB_PATH, db)

    if user.get("banned"):
        await message.answer("Вы заблокированы!")
        return

    await message.answer(
        "Приветствуем!\n\n"
        "Запускай BLUB: кейсы с NFT-подарками (в бесплатном кейсе - Мишка 15 ⭐️), множество крутых режимов. Испытай свою удачу!",
        reply_markup=build_webapp_kb(db, uid),
    )


@dp.pre_checkout_query()
async def on_pre_checkout(pre_checkout_query: PreCheckoutQuery) -> None:
    await pre_checkout_query.answer(ok=True)


@dp.message(F.successful_payment)
async def on_successful_payment(message: Message) -> None:
    sp = message.successful_payment
    paid_stars = int(sp.total_amount)
    bonus_stars = int(paid_stars * 0.05)
    total_credit = int(paid_stars + bonus_stars)

    uid = str(message.from_user.id)
    async with DB_LOCK:
        db = _read_json_unlocked(DB_PATH)
        if uid not in db["users"]:
            db["users"][uid] = _default_user(message.from_user.id, message.from_user.first_name or "Игрок", message.from_user.username or "")
        user = db["users"][uid]
        if user.get("banned"):
            await message.answer("Вы заблокированы!")
            return

        user["balance_stars"] = _to_int_stars(user.get("balance_stars", 0)) + total_credit
        user["updated_at"] = datetime.now(timezone.utc).isoformat()

        inviter = user.get("invited_by")
        if inviter and inviter in db["users"]:
            ref_bonus = int(paid_stars * 0.1)
            db["users"][inviter]["ref_earnings_stars"] = _to_int_stars(db["users"][inviter].get("ref_earnings_stars", 0)) + ref_bonus
            db["users"][inviter]["balance_stars"] = _to_int_stars(db["users"][inviter].get("balance_stars", 0)) + ref_bonus

        db["global_stats"]["total_deposits_stars"] = _to_int_stars(db["global_stats"].get("total_deposits_stars", 0)) + paid_stars
        _atomic_write_json(DB_PATH, db)

    await message.answer(
        f"✅ Оплата прошла! На ваш баланс зачислено <b>{total_credit} ⭐️</b>.",
        parse_mode="HTML",
        reply_markup=build_webapp_kb(db, uid),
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

    if action == "sync_state":
        incoming = payload.get("user") or {}
        async with DB_LOCK:
            db = _read_json_unlocked(DB_PATH)
            if uid not in db["users"]:
                db["users"][uid] = _default_user(
                    message.from_user.id,
                    incoming.get("first_name") or (message.from_user.first_name or "Игрок"),
                    incoming.get("username") or (message.from_user.username or ""),
                    incoming.get("photo_url") or "",
                )
            user = db["users"][uid]

            if user.get("banned"):
                await message.answer("Вы заблокированы!")
                return

            if int(user.get("restricted_until", 0) or 0) > now_ts:
                return

            if incoming.get("first_name"):
                user["first_name"] = incoming["first_name"]
            if incoming.get("username") is not None:
                user["username"] = incoming["username"]
            if incoming.get("photo_url"):
                user["photo_url"] = incoming["photo_url"]
            if incoming.get("active_mode"):
                user["active_mode"] = str(incoming["active_mode"])

            int_fields = [
                "balance_stars",
                "turnover_stars",
                "games_played",
                "wins_count",
                "best_win_stars",
                "best_win_mult",
                "cases_opened",
                "last_free_case_ts",
                "cashback_stars",
                "rakeback_stars",
                "staking_stars",
                "ref_earnings_stars",
            ]
            for field in int_fields:
                if field in incoming:
                    user[field] = _to_int_stars(incoming[field])

            for key in ["best_win_game", "used_promos", "inventory"]:
                if key in incoming:
                    user[key] = incoming[key]

            user["last_seen_ts"] = now_ts
            user["updated_at"] = datetime.now(timezone.utc).isoformat()
            _atomic_write_json(DB_PATH, db)
        return

    if action == "admin_update_user":
        async with DB_LOCK:
            db = _read_json_unlocked(DB_PATH)
            if not _is_admin(db, uid):
                return

            target_uid = str(payload.get("target_uid") or "")
            op = payload.get("op")
            if target_uid not in db["users"]:
                return

            target = db["users"][target_uid]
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
                offset = max(-100, min(100, int(payload.get("luck_offset", 0))))
                target["luck_offset"] = offset
            elif op == "grant_admin":
                admins = [str(x) for x in db.get("admins", [ROOT_ADMIN_ID])]
                if target_uid not in admins:
                    admins.append(target_uid)
                db["admins"] = admins
            elif op == "revoke_admin":
                if target_uid != ROOT_ADMIN_ID:
                    db["admins"] = [str(x) for x in db.get("admins", []) if str(x) != target_uid]

            target["updated_at"] = datetime.now(timezone.utc).isoformat()
            _atomic_write_json(DB_PATH, db)


async def main() -> None:
    bot_token = load_bot_token(TOKEN_PATH)
    if not bot_token:
        raise RuntimeError(f"Впишите токен бота в файл {TOKEN_PATH}")
    _read_json_unlocked(DB_PATH)
    bot = Bot(token=bot_token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
