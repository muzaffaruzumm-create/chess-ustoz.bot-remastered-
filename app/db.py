"""Ma'lumotlar bazasi: foydalanuvchilar, o'yinlar, taklif havolalari, dars progressi."""
import datetime as dt

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, Boolean, UniqueConstraint, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .config import settings

START_RATING = 1200


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)  # Telegram ID
    first_name: Mapped[str] = mapped_column(String(128), default="")
    username: Mapped[str] = mapped_column(String(64), default="")
    lang: Mapped[str] = mapped_column(String(4), default="uz")
    rating: Mapped[int] = mapped_column(Integer, default=START_RATING)
    games: Mapped[int] = mapped_column(Integer, default=0)       # reytingli (odamga qarshi) o'yinlar
    wins: Mapped[int] = mapped_column(Integer, default=0)
    losses: Mapped[int] = mapped_column(Integer, default=0)
    draws: Mapped[int] = mapped_column(Integer, default=0)
    banned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    last_seen: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class Game(Base):
    __tablename__ = "games"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mode: Mapped[str] = mapped_column(String(8))                 # bot | friend | random
    white_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    black_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    level: Mapped[int] = mapped_column(Integer, default=0)       # bot darajasi 1..3 (bot o'yinida)
    base_seconds: Mapped[int] = mapped_column(Integer, default=0)  # 0 = vaqtsiz
    white_ms: Mapped[int] = mapped_column(Integer, default=0)    # qolgan vaqt
    black_ms: Mapped[int] = mapped_column(Integer, default=0)
    moves: Mapped[str] = mapped_column(Text, default="")         # UCI yurishlar, bo'sh joy bilan
    status: Mapped[str] = mapped_column(String(10), default="waiting")  # waiting | active | finished
    result: Mapped[str] = mapped_column(String(8), default="")   # 1-0 | 0-1 | 1/2-1/2
    reason: Mapped[str] = mapped_column(String(16), default="")  # mate | resign | timeout | draw | ...
    draw_offer: Mapped[str] = mapped_column(String(1), default="")  # durang taklif qilgan tomon (w | b)
    white_delta: Mapped[int] = mapped_column(Integer, default=0)  # reyting o'zgarishi
    black_delta: Mapped[int] = mapped_column(Integer, default=0)
    last_move_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class Invite(Base):
    __tablename__ = "invites"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    game_id: Mapped[int] = mapped_column(Integer, ForeignKey("games.id"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class LessonProgress(Base):
    __tablename__ = "lesson_progress"
    __table_args__ = (UniqueConstraint("user_id", "lesson_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    lesson_id: Mapped[str] = mapped_column(String(48))
    completed_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


_engine = None
_session_factory = None


def init_engine(url: str | None = None):
    global _engine, _session_factory
    url = url or settings.database_url
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs = {}
    _engine = create_async_engine(url, **kwargs)
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def session() -> AsyncSession:
    if _session_factory is None:
        init_engine()
    return _session_factory()


async def create_tables():
    if _engine is None:
        init_engine()
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def dispose():
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


async def upsert_user(tg: dict) -> User:
    """Telegram foydalanuvchisini topadi yoki yaratadi. Bazaga faqat o'zgarish bo'lsa yozadi."""
    async with session() as s:
        user = await s.get(User, tg["id"])
        lang = "ru" if str(tg.get("language_code", "")).startswith("ru") else "uz"
        name = (tg.get("first_name") or "")[:128]
        uname = (tg.get("username") or "")[:64]
        if user is None:
            user = User(id=tg["id"], first_name=name, username=uname, lang=lang)
            s.add(user)
            await s.commit()
            return user
        changed = False
        if name and user.first_name != name:
            user.first_name, changed = name, True
        if user.username != uname:
            user.username, changed = uname, True
        if (utcnow() - user.last_seen).total_seconds() > 300:
            user.last_seen, changed = utcnow(), True
        if changed:
            await s.commit()
        return user


async def get_user(user_id: int) -> User | None:
    async with session() as s:
        return await s.get(User, user_id)


async def top_users(limit: int = 20) -> list[User]:
    async with session() as s:
        res = await s.execute(select(User).where(User.games > 0, User.banned.is_(False))
                              .order_by(User.rating.desc()).limit(limit))
        return list(res.scalars())
