"""Telegram bot (aiogram 3): buyruqlar, taklif havolalari, xabarnomalar, admin buyruqlari."""
import asyncio
import html
import logging

from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BotCommand, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
                           MenuButtonWebApp, Message, WebAppInfo)
from sqlalchemy import select

from . import api, db
from .config import settings
from .i18n import tr
from .service import ServiceError, svc

log = logging.getLogger("bot")
router = Router()
bot: Bot | None = None
dp = Dispatcher()
dp.include_router(router)


def create_bot() -> Bot | None:
    global bot
    if settings.bot_token and not settings.disable_bot:
        bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    return bot


def app_url(game_id: int | None = None, extra: str = "") -> str:
    url = settings.webapp_url or "https://example.com"
    params = []
    if game_id:
        params.append(f"game={game_id}")
    if extra:
        params.append(extra)
    return url + ("/?" + "&".join(params) if params else "/")


def open_button(text: str, url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text, web_app=WebAppInfo(url=url))]])


async def user_of(message: Message) -> db.User | None:
    """Foydalanuvchini yozadi. Bloklangan bo'lsa, None."""
    fu = message.from_user
    if fu is None:
        return None
    user = await db.upsert_user({"id": fu.id, "first_name": fu.first_name, "username": fu.username,
                                 "language_code": fu.language_code})
    if user.banned:
        await message.answer(tr(user.lang, "banned"))
        return None
    return user


# ---------- oddiy buyruqlar ----------
@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject):
    if message.chat.type != "private":
        return
    user = await user_of(message)
    if user is None:
        return
    arg = (command.args or "").strip()
    if arg.startswith("join_"):
        try:
            live = await svc.join_invite(user.id, arg[5:])
        except ServiceError as e:
            if e.code == "own_game":
                await message.answer(tr(user.lang, "own_game"),
                                     reply_markup=open_button(tr(user.lang, "btn_open_game"), app_url(e.extra["game_id"])))
            else:
                await message.answer(tr(user.lang, e.code if e.code in (
                    "invite_not_found", "invite_used", "too_many_games") else "invite_not_found"))
            return
        await message.answer(tr(user.lang, "joined"),
                             reply_markup=open_button(tr(user.lang, "btn_open_game"), app_url(live.id)))
        return
    await message.answer(tr(user.lang, "welcome", name=html.escape(user.first_name or "")),
                         reply_markup=open_button(tr(user.lang, "btn_play"), app_url()))


@router.message(Command("play"))
async def cmd_play(message: Message):
    user = await user_of(message)
    if user and message.chat.type == "private":
        await message.answer("♟", reply_markup=open_button(tr(user.lang, "btn_play"), app_url()))


@router.message(Command("help"))
async def cmd_help(message: Message):
    user = await user_of(message)
    if user:
        await message.answer(tr(user.lang, "help"))


@router.message(Command("top"))
async def cmd_top(message: Message):
    user = await user_of(message)
    if user is None:
        return
    top = await db.top_users(10)
    if not top:
        await message.answer(tr(user.lang, "top_empty"))
        return
    medals = ["🥇", "🥈", "🥉"]
    lines = [f"{medals[i] if i < 3 else str(i + 1) + '.'} {html.escape(u.first_name or u.username or str(u.id))} — <b>{u.rating}</b>"
             for i, u in enumerate(top)]
    await message.answer(tr(user.lang, "top_title") + "\n".join(lines))


@router.message(Command("me"))
async def cmd_me(message: Message):
    user = await user_of(message)
    if user:
        await message.answer(tr(user.lang, "me", name=html.escape(user.first_name or ""), rating=user.rating,
                                games=user.games, wins=user.wins, draws=user.draws, losses=user.losses))


@router.message(Command("lang"))
async def cmd_lang(message: Message):
    user = await user_of(message)
    if user is None:
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="lang:uz"),
        InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang:ru")]])
    await message.answer(tr(user.lang, "lang_pick"), reply_markup=kb)


@router.callback_query(lambda c: (c.data or "").startswith("lang:"))
async def cb_lang(call: CallbackQuery):
    lang = (call.data or "")[5:]
    if lang not in ("uz", "ru"):
        await call.answer()
        return
    async with db.session() as s:
        u = await s.get(db.User, call.from_user.id)
        if u is not None:
            u.lang = lang
            await s.commit()
    await call.answer(tr(lang, "lang_set"))
    if call.message:
        try:
            await call.message.edit_text(tr(lang, "lang_set"))
        except TelegramAPIError:
            pass


# ---------- admin ----------
def _is_admin(message: Message) -> bool:
    return message.from_user is not None and message.from_user.id in settings.admin_ids


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if not _is_admin(message):
        return
    st = await api.collect_stats()
    await message.answer(tr("uz", "stats", **st))


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, command: CommandObject):
    if not _is_admin(message):
        return
    text = (command.args or "").strip()
    if not text:
        await message.answer(tr("uz", "broadcast_usage"))
        return
    await message.answer(tr("uz", "broadcast_start"))
    svc._spawn(_broadcast(message.chat.id, text))


async def _broadcast(admin_chat: int, text: str):
    ok = fail = 0
    async with db.session() as s:
        ids = list((await s.execute(select(db.User.id).where(db.User.banned.is_(False)))).scalars())
    for uid in ids:
        try:
            await bot.send_message(uid, text, parse_mode=None)
            ok += 1
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
            try:
                await bot.send_message(uid, text, parse_mode=None)
                ok += 1
            except Exception:
                fail += 1
        except (TelegramForbiddenError, TelegramAPIError):
            fail += 1
        await asyncio.sleep(0.05)          # Telegram chegarasi: sekundiga ~30 xabar
    try:
        await bot.send_message(admin_chat, tr("uz", "broadcast_done", ok=ok, fail=fail))
    except TelegramAPIError:
        pass


async def _set_ban(message: Message, command: CommandObject, banned: bool):
    if not _is_admin(message):
        return
    arg = (command.args or "").strip()
    if not arg.lstrip("-").isdigit():
        await message.answer(tr("uz", "ban_usage"))
        return
    async with db.session() as s:
        u = await s.get(db.User, int(arg))
        if u is None:
            await message.answer(tr("uz", "ban_nf"))
            return
        u.banned = banned
        await s.commit()
    await message.answer(tr("uz", "ban_done"))


@router.message(Command("ban"))
async def cmd_ban(message: Message, command: CommandObject):
    await _set_ban(message, command, True)


@router.message(Command("unban"))
async def cmd_unban(message: Message, command: CommandObject):
    await _set_ban(message, command, False)


# ---------- xabarnomalar (o'yin xizmatidan) ----------
async def _lang_of(user_id: int) -> str:
    u = await db.get_user(user_id)
    return u.lang if u else "uz"


async def notifier(event: str, **d):
    if bot is None:
        return
    if event == "game_joined":
        lang = await _lang_of(d["creator_id"])
        await _safe_send(d["creator_id"], tr(lang, "friend_joined", name=html.escape(d["joiner_name"])),
                         open_button(tr(lang, "btn_open_game"), app_url(d["game_id"])))
    elif event == "game_finished":
        if d["mode"] == "bot" or d["reason"] == "aborted":
            return
        for color, uid in (("w", d["white_id"]), ("b", d["black_id"])):
            if not uid:
                continue
            lang = await _lang_of(uid)
            res = d["result"]
            head = tr(lang, "draw") if res == "1/2-1/2" else tr(lang, "win" if (res == "1-0") == (color == "w") else "loss")
            delta = d["deltas"][color]
            dtxt = f"\nReyting: {'+' if delta > 0 else ''}{delta}" if lang == "uz" else f"\nРейтинг: {'+' if delta > 0 else ''}{delta}"
            reason = tr(lang, "reason").get(d["reason"], d["reason"])
            await _safe_send(uid, tr(lang, "finished", head=head, reason=reason, delta=dtxt),
                             open_button(tr(lang, "btn_review"), app_url(d["game_id"], "review=1")))


async def _safe_send(chat_id: int, text: str, markup=None):
    try:
        await bot.send_message(chat_id, text, reply_markup=markup)
    except TelegramForbiddenError:
        pass                                  # foydalanuvchi botni bloklagan
    except TelegramAPIError:
        log.warning("Xabar yuborilmadi: %s", chat_id)


# ---------- ishga tushirish ----------
async def setup_bot():
    """Webhook, buyruqlar menyusi va Mini App tugmasini sozlaydi."""
    if bot is None:
        return
    svc.notifier = notifier
    try:
        await bot.set_my_commands([
            BotCommand(command="play", description="O'ynash"), BotCommand(command="top", description="Eng kuchlilar"),
            BotCommand(command="me", description="Natijalarim"), BotCommand(command="lang", description="Til"),
            BotCommand(command="help", description="Yordam")])
        await bot.set_my_commands([
            BotCommand(command="play", description="Играть"), BotCommand(command="top", description="Лучшие"),
            BotCommand(command="me", description="Мои результаты"), BotCommand(command="lang", description="Язык"),
            BotCommand(command="help", description="Помощь")], language_code="ru")
        if settings.webapp_url:
            await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="♟", web_app=WebAppInfo(url=app_url())))
    except TelegramAPIError:
        log.exception("Bot menyusini sozlab bo'lmadi")
    if settings.use_polling:
        await bot.delete_webhook()
        svc._spawn(dp.start_polling(bot, handle_signals=False))
        log.info("Bot polling rejimida ishlamoqda")
    else:
        url = f"{settings.webapp_url}/webhook/{settings.webhook_secret}"
        await bot.set_webhook(url, secret_token=settings.webhook_secret,
                              allowed_updates=["message", "callback_query"])
        log.info("Webhook o'rnatildi: %s/webhook/***", settings.webapp_url)


async def shutdown_bot():
    if bot is not None:
        await bot.session.close()
