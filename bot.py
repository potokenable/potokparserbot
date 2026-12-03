import asyncio
import base64
import json
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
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
from google.auth.transport.requests import Request
from google.oauth2 import service_account

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
TOKEN_PATH = DATA_DIR / "token.txt"
SA_PATH = DATA_DIR / "firebase-service-account.json"

RTDB_URL = "https://blub-miniapp-default-rtdb.firebaseio.com"
WEBAPP_URL = "https://potokenable.github.io/blub-webapp/".strip()
ROOT_ADMIN_ID = "7349265413"

SCOPES = [
    "https://www.googleapis.com/auth/firebase.database",
    "https://www.googleapis.com/auth/userinfo.email",
]

DB_LOCK = asyncio.Lock()


def load_bot_token(path: Path) -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("", encoding="utf-8")
        return ""
    return path.read_text(encoding="utf-8").strip()


class FirebaseRTDB:
    def __init__(self, db_url: str, sa_path: Path):
        self.db_url = db_url.rstrip("/")
        self.sa_path = sa_path
        self._creds = None

    def _get_access_token(self) -> str:
        if not self.sa_path.exists():
            raise RuntimeError(f"Не найден файл ключа сервисного аккаунта: {self.sa_path}")
        if self._creds is None:
            self._creds = service_account.Credentials.from_service_account_file(
                str(self.sa_path), scopes=SCOPES
            )
        if not self._creds.valid:
            self._creds.refresh(Request())
        return self._creds.token

    async def get(self, path: str):
        token = await asyncio.to_thread(self._get_access_token)
        clean = path.strip("/")
        url = f"{self.db_url}/{clean}.json"
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params={"auth": token}, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def put(self, path: str, data):
        token = await asyncio.to_thread(self._get_access_token)
        clean = path.strip("/")
        url = f"{self.db_url}/{clean}.json"
        async with aiohttp.ClientSession() as session:
            async with session.put(url, params={"auth": token}, json=data, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def patch(self, path: str, data: dict):
        token = await asyncio.to_thread(self._get_access_token)
        clean = path.strip("/")
        url = f"{self.db_url}/{clean}.json"
        async with aiohttp.ClientSession() as session:
            async with session.patch(url, params={"auth": token}, json=data, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                resp.raise_for_status()
                return await resp.json()


rtdb = FirebaseRTDB(RTDB_URL, SA_PATH)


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


async def ensure_rtdb_initialized() -> None:
    root = await rtdb.get("/")
    if not isinstance(root, dict):
        root = {}
    if "admins" not in root or not isinstance(root["admins"], dict):
        await rtdb.patch("/admins", {ROOT_ADMIN_ID: True})
    else:
        if ROOT_ADMIN_ID not in root["admins"]:
            await rtdb.patch("/admins", {ROOT_ADMIN_ID: True})
    if "users" not in root or not isinstance(root["users"], dict):
        await rtdb.patch("/users", {
            ROOT_ADMIN_ID: _default_user(ROOT_ADMIN_ID, "Admin", "blub_admin", "")
        })
    if "global_stats" not in root or not isinstance(root["global_stats"], dict):
        await rtdb.patch("/global_stats", {
            "total_deposits_stars": 0,
            "total_cases_opened": 0,
            "total_games_played": 0,
        })


async def get_admins_list() -> list[str]:
    admins_obj = await rtdb.get("/admins")
    ids = {ROOT_ADMIN_ID}
    if isinstance(admins_obj, dict):
        for k, v in admins_obj.items():
            if v:
                ids.add(str(k))
    elif isinstance(admins_obj, list):
        for k in admins_obj:
            if k:
                ids.add(str(k))
    return sorted(ids)


async def is_user_admin(uid: str) -> bool:
    if str(uid) == ROOT_ADMIN_ID:
        return True
    val = await rtdb.get(f"/admins/{uid}")
    return bool(val)


async def build_webapp_kb(uid: str) -> InlineKeyboardMarkup:
    uid = str(uid)
    users_obj = await rtdb.get("/users")
    if not isinstance(users_obj, dict):
        users_obj = {}
    admins = await get_admins_list()
    is_adm = uid in admins

    user = users_obj.get(uid)
    if not isinstance(user, dict):
        user = _default_user(uid)

    compact_users = {}
    for k, u in users_obj.items():
        if not isinstance(u, dict):
            continue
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
        "uid": uid,
        "is_admin": is_adm,
        "admins": admins,
        "user": compact_users.get(uid, user),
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
    uid = str(tg_user.id)

    async with DB_LOCK:
        existing = await rtdb.get(f"/users/{uid}")
        if not isinstance(existing, dict):
            existing = _default_user(uid, tg_user.first_name or "Игрок", tg_user.username or "")
            if ref_param.startswith("ref_"):
                inviter_id = ref_param.replace("ref_", "", 1).strip()
                if inviter_id and inviter_id != uid:
                    inviter = await rtdb.get(f"/users/{inviter_id}")
                    if isinstance(inviter, dict):
                        existing["invited_by"] = inviter_id
                        await rtdb.patch(
                            f"/users/{inviter_id}",
                            {"referrals_count": _to_int_stars(inviter.get("referrals_count", 0)) + 1},
                        )
            await rtdb.put(f"/users/{uid}", existing)
        else:
            patch_data = {
                "first_name": tg_user.first_name or existing.get("first_name", "Игрок"),
                "username": tg_user.username or existing.get("username", ""),
                "balance_stars": _to_int_stars(existing.get("balance_stars", 0)),
                "last_seen_ts": int(time.time()),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            await rtdb.patch(f"/users/{uid}", patch_data)
            existing.update(patch_data)

        kb = await build_webapp_kb(uid)

    if existing.get("banned"):
        await message.answer("Вы заблокированы!")
        return

    await message.answer(
        "Приветствуем!\n\n"
        "Запускай BLUB: кейсы с NFT-подарками (в бесплатном кейсе - Мишка 15 ⭐️), множество крутых режимов. Испытай свою удачу!",
        reply_markup=kb,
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
        user = await rtdb.get(f"/users/{uid}")
        if not isinstance(user, dict):
            user = _default_user(uid, message.from_user.first_name or "Игрок", message.from_user.username or "")
        if user.get("banned"):
            await message.answer("Вы заблокированы!")
            return

        new_bal = _to_int_stars(user.get("balance_stars", 0)) + total_credit
        await rtdb.patch(
            f"/users/{uid}",
            {
                "balance_stars": new_bal,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )

        inviter_id = user.get("invited_by")
        if inviter_id:
            inviter = await rtdb.get(f"/users/{inviter_id}")
            if isinstance(inviter, dict):
                ref_bonus = int(paid_stars * 0.1)
                await rtdb.patch(
                    f"/users/{inviter_id}",
                    {
                        "ref_earnings_stars": _to_int_stars(inviter.get("ref_earnings_stars", 0)) + ref_bonus,
                        "balance_stars": _to_int_stars(inviter.get("balance_stars", 0)) + ref_bonus,
                    },
                )

        gstats = await rtdb.get("/global_stats")
        cur_dep = _to_int_stars((gstats or {}).get("total_deposits_stars", 0))
        await rtdb.patch("/global_stats", {"total_deposits_stars": cur_dep + paid_stars})
        kb = await build_webapp_kb(uid)

    await message.answer(
        f"✅ Оплата прошла! На ваш баланс зачислено <b>{total_credit} ⭐️</b>.",
        parse_mode="HTML",
        reply_markup=kb,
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
            user = await rtdb.get(f"/users/{uid}")
            if not isinstance(user, dict):
                user = _default_user(
                    uid,
                    incoming.get("first_name") or (message.from_user.first_name or "Игрок"),
                    incoming.get("username") or (message.from_user.username or ""),
                    incoming.get("photo_url") or "",
                )
                await rtdb.put(f"/users/{uid}", user)

            if user.get("banned"):
                await message.answer("Вы заблокированы!")
                return

            if int(user.get("restricted_until", 0) or 0) > now_ts:
                return

            patch = {
                "first_name": incoming.get("first_name") or user.get("first_name", "Игрок"),
                "username": incoming.get("username") if incoming.get("username") is not None else user.get("username", ""),
                "photo_url": incoming.get("photo_url") or user.get("photo_url", ""),
                "active_mode": str(incoming.get("active_mode") or user.get("active_mode") or "В сети"),
                "last_seen_ts": now_ts,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }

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
                    patch[field] = _to_int_stars(incoming[field])

            for key in ["best_win_game", "used_promos", "inventory"]:
                if key in incoming:
                    patch[key] = incoming[key]

            await rtdb.patch(f"/users/{uid}", patch)
        return

    if action == "admin_update_user":
        async with DB_LOCK:
            if not await is_user_admin(uid):
                return

            target_uid = str(payload.get("target_uid") or "")
            op = payload.get("op")
            target = await rtdb.get(f"/users/{target_uid}")
            if not isinstance(target, dict):
                return

            patch = {"updated_at": datetime.now(timezone.utc).isoformat()}
            if op == "give_stars":
                amt = _to_int_stars(payload.get("amount", 0))
                patch["balance_stars"] = _to_int_stars(target.get("balance_stars", 0)) + amt
            elif op == "take_stars":
                amt = _to_int_stars(payload.get("amount", 0))
                patch["balance_stars"] = max(0, _to_int_stars(target.get("balance_stars", 0)) - amt)
            elif op == "give_gift":
                gift_id = payload.get("gift_id")
                if gift_id:
                    inv = list(target.get("inventory") or [])
                    inv.append({"giftId": gift_id, "obtainedAt": datetime.now(timezone.utc).isoformat()})
                    patch["inventory"] = inv
            elif op == "take_gifts":
                patch["inventory"] = []
            elif op == "ban":
                patch["banned"] = True
            elif op == "unban":
                patch["banned"] = False
                patch["restricted_until"] = 0
            elif op == "restrict":
                hours = max(1, int(payload.get("hours", 1)))
                patch["restricted_until"] = now_ts + hours * 3600
            elif op == "set_luck_offset":
                offset = max(-100, min(100, int(payload.get("luck_offset", 0))))
                patch["luck_offset"] = offset
            elif op == "grant_admin":
                await rtdb.patch("/admins", {target_uid: True})
            elif op == "revoke_admin":
                if target_uid != ROOT_ADMIN_ID:
                    await rtdb.patch("/admins", {target_uid: False})

            await rtdb.patch(f"/users/{target_uid}", patch)


async def background_heartbeat_loop() -> None:
    while True:
        await asyncio.sleep(30)
        try:
            async with DB_LOCK:
                await ensure_rtdb_initialized()
        except Exception:
            pass


async def main() -> None:
    bot_token = load_bot_token(TOKEN_PATH)
    if not bot_token:
        raise RuntimeError(f"Впишите токен бота в файл {TOKEN_PATH}")
    await ensure_rtdb_initialized()
    asyncio.create_task(background_heartbeat_loop())
    bot = Bot(token=bot_token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
