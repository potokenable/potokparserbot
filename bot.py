import asyncio
import json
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

DB_LOCK = asyncio.Lock()


def load_bot_token(path: Path) -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("", encoding="utf-8")
        return ""
    return path.read_text(encoding="utf-8").strip()


def _initial_db() -> dict:
    return {
        "users": {},
        "global_stats": {
            "total_deposits_stars": 0,
            "total_cases_opened": 0,
            "total_games_played": 0,
            "live_feed": [
                {"user": "Alexey", "gift": "Eternal Rose", "stars": 73, "mode": "Кейс"},
                {"user": "Игрок", "gift": "Berry Cake", "stars": 36, "mode": "Мины"},
                {"user": "Max", "gift": "Astral Diamond", "stars": 145, "mode": "Краш"},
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
        return json.load(f)


def _default_user(tg_id: int, first_name: str = "Игрок", username: str = "") -> dict:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "tg_id": str(tg_id),
        "first_name": first_name or "Игрок",
        "username": username or "",
        "balance_stars": 100,
        "turnover_stars": 0,
        "games_played": 0,
        "wins_count": 0,
        "best_win_stars": 0,
        "best_win_mult": 0,
        "best_win_game": "—",
        "cases_opened": 0,
        "cashback_stars": 0,
        "rakeback_stars": 0,
        "staking_stars": 0,
        "ref_earnings_stars": 0,
        "invited_by": None,
        "referrals_count": 0,
        "used_promos": [],
        "inventory": [],
        "created_at": now,
        "updated_at": now,
    }


def build_webapp_kb(balance_stars: float) -> InlineKeyboardMarkup:
    sep = "&" if "?" in WEBAPP_URL else "?"
    url = f"{WEBAPP_URL}{sep}balance={balance_stars}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 Открыть RubUP Mini App", web_app=WebAppInfo(url=url))],
            [
                InlineKeyboardButton(text="⭐ Пополнить 50", callback_data="stars_50"),
                InlineKeyboardButton(text="⭐ Пополнить 150", callback_data="stars_150"),
            ],
        ]
    )


async def send_stars_invoice(bot: Bot, chat_id: int, user_id: int, stars: int) -> None:
    stars = max(1, min(100000, int(stars)))
    payload = json.dumps({"type": "stars_deposit", "user_id": user_id, "stars": stars})
    await bot.send_invoice(
        chat_id=chat_id,
        title=f"Пополнение баланса RubUP ({stars} ⭐)",
        description=f"Зачисление {stars} Telegram Stars (+5% бонус на счет) в RubUP",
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
            db["users"][uid]["updated_at"] = datetime.now(timezone.utc).isoformat()

        user = db["users"][uid]
        _atomic_write_json(DB_PATH, db)

    await message.answer(
        f"👋 Привет, <b>{user['first_name']}</b>!\n"
        f"🆔 Telegram ID: <code>{user['tg_id']}</code>\n"
        f"⭐ Баланс: <b>{user['balance_stars']}</b>\n\n"
        f"Запускай <b>RubUP</b>: кейсы с NFT-подарками (в бесплатном кейсе — Мишка 15 ⭐ с шансом 0.001%), "
        f"режимы <b>Краш</b>, <b>Мины</b> и <b>Апгрейды</b>.",
        parse_mode="HTML",
        reply_markup=build_webapp_kb(user["balance_stars"]),
    )


@dp.callback_query(F.data.startswith("stars_"))
async def cb_buy_stars(callback, bot: Bot) -> None:
    amount = int(callback.data.split("_", 1)[1])
    await callback.answer()
    await send_stars_invoice(bot, callback.message.chat.id, callback.from_user.id, amount)


@dp.pre_checkout_query()
async def on_pre_checkout(pre_checkout_query: PreCheckoutQuery) -> None:
    await pre_checkout_query.answer(ok=True)


@dp.message(F.successful_payment)
async def on_successful_payment(message: Message) -> None:
    sp = message.successful_payment
    paid_stars = int(sp.total_amount)
    bonus_stars = int(paid_stars * 0.05)
    total_credit = paid_stars + bonus_stars

    uid = str(message.from_user.id)
    async with DB_LOCK:
        db = _read_json_unlocked(DB_PATH)
        if uid not in db["users"]:
            db["users"][uid] = _default_user(message.from_user.id, message.from_user.first_name or "Игрок", message.from_user.username or "")
        user = db["users"][uid]
        user["balance_stars"] = round(float(user.get("balance_stars", 0)) + total_credit, 2)
        user["updated_at"] = datetime.now(timezone.utc).isoformat()

        inviter = user.get("invited_by")
        if inviter and inviter in db["users"]:
            ref_bonus = round(paid_stars * 0.1, 2)
            db["users"][inviter]["ref_earnings_stars"] = round(float(db["users"][inviter].get("ref_earnings_stars", 0)) + ref_bonus, 2)
            db["users"][inviter]["balance_stars"] = round(float(db["users"][inviter].get("balance_stars", 0)) + ref_bonus, 2)

        db["global_stats"]["total_deposits_stars"] = round(float(db["global_stats"].get("total_deposits_stars", 0)) + paid_stars, 2)
        _atomic_write_json(DB_PATH, db)

    await message.answer(
        f"✅ Оплата прошла! На ваш баланс зачислено <b>{total_credit} ⭐</b> (включая бонус +5%).",
        parse_mode="HTML",
        reply_markup=build_webapp_kb(user["balance_stars"]),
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

    if action == "buy_stars":
        stars = int(payload.get("stars", 50))
        await send_stars_invoice(bot, message.chat.id, message.from_user.id, stars)
        return

    if action == "sync_state":
        incoming = payload.get("user") or {}
        async with DB_LOCK:
            db = _read_json_unlocked(DB_PATH)
            if uid not in db["users"]:
                db["users"][uid] = _default_user(message.from_user.id, message.from_user.first_name or "Игрок", message.from_user.username or "")
            user = db["users"][uid]
            allowed = [
                "balance_stars",
                "turnover_stars",
                "games_played",
                "wins_count",
                "best_win_stars",
                "best_win_mult",
                "best_win_game",
                "cases_opened",
                "cashback_stars",
                "rakeback_stars",
                "staking_stars",
                "ref_earnings_stars",
                "used_promos",
                "inventory",
            ]
            for key in allowed:
                if key in incoming:
                    user[key] = incoming[key]
            user["updated_at"] = datetime.now(timezone.utc).isoformat()
            _atomic_write_json(DB_PATH, db)

        await message.answer(
            f"💾 Данные сохранены в <code>data/users_db.json</code> для ID <code>{uid}</code>.\n"
            f"⭐ Баланс: <b>{user['balance_stars']}</b> | Игр: <b>{user['games_played']}</b>",
            parse_mode="HTML",
        )


async def main() -> None:
    bot_token = load_bot_token(TOKEN_PATH)
    if not bot_token:
        raise RuntimeError(f"Впишите токен бота в файл {TOKEN_PATH}")
    _read_json_unlocked(DB_PATH)
    bot = Bot(token=bot_token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
