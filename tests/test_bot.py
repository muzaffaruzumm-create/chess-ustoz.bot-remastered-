import datetime as dt
import os

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import SendMessage
from aiogram.types import Chat, Message, Update, User as TgUser
from fastapi.testclient import TestClient

from app import bot as botmod, db, ratelimit
from app.config import settings
from app.service import svc


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.sent: list = []

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        self.sent.append(method)
        if isinstance(method, SendMessage):
            return Message(message_id=len(self.sent), date=dt.datetime.now(),
                           chat=Chat(id=method.chat_id, type="private"), text=method.text)
        return True

    async def stream_content(self, *a, **k):
        yield b""


def update(uid, text, uid_name="Ali", chat_type="private", n=[0]):
    n[0] += 1
    u = TgUser(id=uid, is_bot=False, first_name=uid_name, language_code="uz")
    return Update(update_id=n[0], message=Message(
        message_id=n[0], date=dt.datetime.now(), chat=Chat(id=uid, type=chat_type), from_user=u, text=text,
        entities=[{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}] if text.startswith("/") else None))


@pytest.fixture()
async def env(tmp_path, monkeypatch):
    db.init_engine(f"sqlite+aiosqlite:///{tmp_path}/b.db")
    await db.create_tables()
    svc.live.clear()
    session = FakeSession()
    b = Bot("123456:TEST_TOKEN_FOR_TESTS", session=session)
    monkeypatch.setattr(botmod, "bot", b)
    monkeypatch.setattr(settings, "webapp_url", "https://app.example.com")
    monkeypatch.setattr(settings, "admin_ids", [900])
    svc.notifier = botmod.notifier
    yield b, session
    svc.notifier = None
    await svc.shutdown()
    await db.dispose()


def texts(session):
    return [m.text for m in session.sent if isinstance(m, SendMessage)]


async def test_start_welcome_has_webapp_button(env):
    b, s = env
    await botmod.dp.feed_update(b, update(1, "/start"))
    m = s.sent[-1]
    assert "Shaxmat ustoz" in m.text and "Ali" in m.text
    btn = m.reply_markup.inline_keyboard[0][0]
    assert btn.web_app.url == "https://app.example.com/"


async def test_invite_deeplink_joins_and_notifies_creator(env):
    b, s = env
    await db.upsert_user({"id": 2, "first_name": "Vali"})
    creator = await svc.create_friend_game(2, "w", 300)
    await botmod.dp.feed_update(b, update(1, f"/start join_{creator.code}"))
    import asyncio
    await asyncio.sleep(0.2)
    sent = [(m.chat_id, m.text) for m in s.sent if isinstance(m, SendMessage)]
    assert any(c == 1 and "qo'shildingiz" in t for c, t in sent)          # qo'shilgan kishiga
    assert any(c == 2 and "Ali" in t and "qo'shildi" in t for c, t in sent)  # yaratuvchiga
    btn = [m for m in s.sent if m.chat_id == 1][-1].reply_markup.inline_keyboard[0][0]
    assert btn.web_app.url == f"https://app.example.com/?game={creator.id}"
    assert creator.state.status == "active"


async def test_bad_invite_message(env):
    b, s = env
    await botmod.dp.feed_update(b, update(1, "/start join_zzzzzzzz"))
    assert "topilmadi" in s.sent[-1].text


async def test_top_and_me_and_lang(env):
    b, s = env
    await botmod.dp.feed_update(b, update(1, "/top"))
    assert "Hozircha" in s.sent[-1].text
    await botmod.dp.feed_update(b, update(1, "/me"))
    assert "1200" in s.sent[-1].text
    await botmod.dp.feed_update(b, update(1, "/lang"))
    assert len(s.sent[-1].reply_markup.inline_keyboard[0]) == 2


async def test_admin_commands_restricted(env):
    b, s = env
    await botmod.dp.feed_update(b, update(1, "/stats"))
    assert not s.sent                                                     # oddiy foydalanuvchiga javob yo'q
    await botmod.dp.feed_update(b, update(900, "/stats", "Admin"))
    assert "Statistika" in s.sent[-1].text
    await botmod.dp.feed_update(b, update(1, "/start"))
    n = len(s.sent)
    await botmod.dp.feed_update(b, update(900, "/ban 1", "Admin"))
    await botmod.dp.feed_update(b, update(1, "/start"))
    assert "bloklangan" in s.sent[-1].text
    await botmod.dp.feed_update(b, update(900, "/unban 1", "Admin"))
    await botmod.dp.feed_update(b, update(1, "/start"))
    assert "Shaxmat ustoz" in s.sent[-1].text


async def test_broadcast_reaches_everyone(env):
    b, s = env
    for uid in (11, 12, 13):
        await db.upsert_user({"id": uid, "first_name": f"U{uid}"})
    await botmod.dp.feed_update(b, update(900, "/broadcast Salom hammaga", "Admin"))
    import asyncio
    await asyncio.sleep(0.6)
    got = {m.chat_id for m in s.sent if isinstance(m, SendMessage) and m.text == "Salom hammaga"}
    assert {11, 12, 13} <= got
    assert any("Yuborildi" in (m.text or "") for m in s.sent if isinstance(m, SendMessage))


async def test_group_chat_start_ignored(env):
    b, s = env
    await botmod.dp.feed_update(b, update(1, "/start", chat_type="group"))
    assert not s.sent


async def test_game_finished_notifications(env):
    b, s = env
    for uid, name in ((1, "A"), (2, "B")):
        await db.upsert_user({"id": uid, "first_name": name})
    async with db.session() as ss:
        row = db.Game(mode="random", white_id=1, black_id=2, status="active")
        ss.add(row)
        await ss.commit()
    for who, uci in [(1, "f2f3"), (2, "e7e5"), (1, "g2g4"), (2, "d8h4")]:
        await svc.act(row.id, who, "move", uci)
    import asyncio
    await asyncio.sleep(0.3)
    sent = {m.chat_id: m.text for m in s.sent if isinstance(m, SendMessage)}
    assert "yutqazdingiz" in sent[1] and "-20" in sent[1]
    assert "g'alaba" in sent[2] and "+20" in sent[2]


def test_webhook_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{tmp_path}/w.db")
    monkeypatch.setattr(settings, "webapp_url", "https://app.example.com")
    ratelimit.reset()
    session = FakeSession()
    b = Bot("123456:TEST_TOKEN_FOR_TESTS", session=session)
    from app.main import app
    with TestClient(app) as c:
        monkeypatch.setattr(botmod, "bot", b)
        body = update(5, "/start").model_dump(mode="json", exclude_none=True)
        assert c.post("/webhook/testsecret", json=body).status_code == 403            # sarlavha yo'q
        h = {"X-Telegram-Bot-Api-Secret-Token": "wrong"}
        assert c.post("/webhook/testsecret", json=body, headers=h).status_code == 403
        h = {"X-Telegram-Bot-Api-Secret-Token": "testsecret"}
        assert c.post("/webhook/wrongpath", json=body, headers=h).status_code == 403
        assert c.post("/webhook/testsecret", json=body, headers=h).status_code == 200
    assert any("Shaxmat ustoz" in (m.text or "") for m in session.sent if isinstance(m, SendMessage))
