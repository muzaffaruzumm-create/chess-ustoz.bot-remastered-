"""HTTP API va WebSocket (Mini App uchun)."""
import asyncio
import logging
import time
from typing import Literal

from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import db, ratelimit
from .auth import AuthError, validate_init_data
from .config import settings
from .service import TIME_PRESETS, ServiceError, svc

log = logging.getLogger("api")
router = APIRouter(prefix="/api")


# ---------- kirish ----------
async def authenticate(init_data: str, dev_header: str | None = None) -> tuple[db.User, str]:
    """Foydalanuvchini tekshiradi. Qaytaradi: (user, start_param)."""
    if settings.dev_mode and dev_header:
        uid, _, name = dev_header.partition(":")
        if not uid.strip().lstrip("-").isdigit():
            raise ServiceError("unauthorized", 401)
        tg = {"id": int(uid), "first_name": name or f"Dev{uid}", "start_param": ""}
    else:
        try:
            tg = validate_init_data(init_data, settings.bot_token, settings.init_data_max_age)
        except AuthError as e:
            raise ServiceError("unauthorized", 401, detail=str(e))
    user = await db.upsert_user(tg)
    if user.banned:
        raise ServiceError("banned", 403)
    return user, tg.get("start_param", "")


async def current_user(request: Request) -> db.User:
    h = request.headers.get("authorization", "")
    init_data = h[4:] if h.lower().startswith("tma ") else ""
    user, _ = await authenticate(init_data, request.headers.get("x-dev-user"))
    request.state.start_param = _
    return user


def limit(user: db.User, action: str, n: int, per: float):
    if not ratelimit.allowed(user.id, action, n, per):
        raise ServiceError("rate_limited", 429)


def public_user(u: db.User) -> dict:
    return {"id": u.id, "name": u.first_name or u.username or str(u.id), "lang": u.lang,
            "rating": u.rating, "games": u.games, "wins": u.wins, "losses": u.losses,
            "draws": u.draws, "is_admin": u.id in settings.admin_ids}


def invite_link(code: str) -> str:
    return f"https://t.me/{settings.bot_username}?start=join_{code}"


# ---------- so'rov shakllari ----------
class BotGameIn(BaseModel):
    level: int = Field(2, ge=1, le=3)
    color: Literal["w", "b", "random"] = "random"
    seconds: int = 0


class FriendGameIn(BaseModel):
    color: Literal["w", "b", "random"] = "random"
    seconds: int = 0


class JoinIn(BaseModel):
    code: str = Field(min_length=3, max_length=32)


class LangIn(BaseModel):
    lang: Literal["uz", "ru"]


class RandomIn(BaseModel):
    seconds: int = 0


class BanIn(BaseModel):
    user_id: int
    banned: bool = True


# ---------- profil ----------
@router.get("/config")
async def get_config():
    return {"time_presets": list(TIME_PRESETS), "bot_username": settings.bot_username}


@router.post("/auth")
async def auth(request: Request, user: db.User = Depends(current_user)):
    return {"user": public_user(user), "start_param": getattr(request.state, "start_param", ""),
            "games": await svc.my_games(user.id)}


@router.post("/lang")
async def set_lang(body: LangIn, user: db.User = Depends(current_user)):
    async with db.session() as s:
        u = await s.get(db.User, user.id)
        u.lang = body.lang
        await s.commit()
    return {"ok": True}


@router.get("/top")
async def top(user: db.User = Depends(current_user)):
    return await svc.leaderboard(user.id)


@router.get("/history")
async def history(user: db.User = Depends(current_user)):
    return {"games": await svc.history(user.id)}


# ---------- o'yinlar ----------
@router.post("/game/bot")
async def new_bot_game(body: BotGameIn, user: db.User = Depends(current_user)):
    limit(user, "new_game", 10, 60)
    live = await svc.create_bot_game(user.id, body.level, body.color, body.seconds)
    return {"game_id": live.id}


@router.post("/game/friend")
async def new_friend_game(body: FriendGameIn, user: db.User = Depends(current_user)):
    limit(user, "new_game", 10, 60)
    live = await svc.create_friend_game(user.id, body.color, body.seconds)
    return {"game_id": live.id, "code": live.code, "link": invite_link(live.code)}


@router.post("/game/join")
async def join(body: JoinIn, user: db.User = Depends(current_user)):
    limit(user, "join", 20, 60)
    live = await svc.join_invite(user.id, body.code)
    return {"game_id": live.id}


@router.post("/random")
async def random_find(body: RandomIn, user: db.User = Depends(current_user)):
    limit(user, "random", 20, 60)
    return await svc.find_random(user.id, body.seconds)


@router.get("/random/status")
async def random_status(user: db.User = Depends(current_user)):
    return await svc.random_status(user.id)


@router.delete("/random")
async def random_cancel(user: db.User = Depends(current_user)):
    await svc.cancel_random(user.id)
    return {"ok": True}


@router.get("/game/{game_id}")
async def get_game(game_id: int, user: db.User = Depends(current_user)):
    live = await svc.get_live(game_id)
    if live.color_of(user.id) is None:
        raise ServiceError("not_player", 403)
    return live.snapshot(user.id)


@router.post("/game/{game_id}/cancel")
async def cancel_game(game_id: int, user: db.User = Depends(current_user)):
    await svc.cancel_waiting(game_id, user.id)
    return {"ok": True}


@router.post("/game/{game_id}/hint")
async def hint(game_id: int, user: db.User = Depends(current_user)):
    limit(user, "hint", 10, 30)
    return await svc.hint(game_id, user.id)


@router.post("/game/{game_id}/analyze")
async def analyze(game_id: int, user: db.User = Depends(current_user)):
    limit(user, "analyze", 5, 60)
    return await svc.analysis(game_id, user.id)


# ---------- admin ----------
def admin_only(user: db.User = Depends(current_user)) -> db.User:
    if user.id not in settings.admin_ids:
        raise ServiceError("forbidden", 403)
    return user


async def collect_stats() -> dict:
    import datetime as dt
    now = db.utcnow()
    async with db.session() as s:
        async def count(model, *where):
            return (await s.execute(select(func.count()).select_from(model).where(*where))).scalar_one()
        return {
            "users": await count(db.User),
            "users_24h": await count(db.User, db.User.last_seen > now - dt.timedelta(days=1)),
            "new_users_24h": await count(db.User, db.User.created_at > now - dt.timedelta(days=1)),
            "games": await count(db.Game),
            "games_24h": await count(db.Game, db.Game.created_at > now - dt.timedelta(days=1)),
            "active_games": await count(db.Game, db.Game.status == "active"),
            "waiting_games": await count(db.Game, db.Game.status == "waiting"),
            "banned": await count(db.User, db.User.banned.is_(True)),
            "engine": "stockfish" if not _engine_disabled() else "zaxira",
        }


def _engine_disabled() -> bool:
    from .engine import engine
    return engine.disabled


@router.get("/admin/stats")
async def admin_stats(user: db.User = Depends(admin_only)):
    return await collect_stats()


@router.post("/admin/ban")
async def admin_ban(body: BanIn, user: db.User = Depends(admin_only)):
    async with db.session() as s:
        u = await s.get(db.User, body.user_id)
        if u is None:
            raise ServiceError("not_found", 404)
        u.banned = body.banned
        await s.commit()
    return {"ok": True}


# ---------- WebSocket ----------
GAME_ACTIONS = {"move": "move", "resign": "resign", "draw_offer": "draw_offer",
                "draw_accept": "draw_accept", "draw_decline": "draw_decline"}


@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    user: db.User | None = None
    live = None
    try:
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive_json(), 10 if user is None else 120)
            except asyncio.TimeoutError:
                await ws.close(code=4408)
                return
            except ValueError:
                await ws.send_json({"type": "error", "code": "bad_message"})
                continue
            if not isinstance(msg, dict):
                await ws.send_json({"type": "error", "code": "bad_message"})
                continue
            t = msg.get("type")
            if t == "ping":
                await ws.send_json({"type": "pong"})
                continue
            try:
                if user is None:
                    if t != "auth":
                        await ws.close(code=4401)
                        return
                    user, _ = await authenticate(str(msg.get("init_data", "")), msg.get("dev"))
                    await ws.send_json({"type": "auth_ok"})
                elif t == "join":
                    gid = msg.get("game_id")
                    if not isinstance(gid, int):
                        raise ServiceError("bad_message")
                    new_live = await svc.get_live(gid)
                    if new_live.color_of(user.id) is None:
                        raise ServiceError("not_player", 403)
                    if live is not None:
                        live.sockets.pop(ws, None)
                    live = new_live
                    live.sockets[ws] = user.id
                    await ws.send_json({"type": "state", "game": live.snapshot(user.id)})
                elif t in GAME_ACTIONS:
                    if live is None:
                        raise ServiceError("not_joined")
                    if t == "move" and not ratelimit.allowed(user.id, "move", 20, 10):
                        raise ServiceError("rate_limited", 429)
                    await svc.act(live.id, user.id, GAME_ACTIONS[t], msg.get("uci"))
                else:
                    raise ServiceError("bad_message")
            except ServiceError as e:
                if e.code in ("unauthorized", "banned") and user is None:
                    await ws.send_json({"type": "error", "code": e.code})
                    await ws.close(code=4401)
                    return
                await ws.send_json({"type": "error", "code": e.code, **e.extra})
                if live is not None and e.code in ("not_your_turn", "illegal_move", "timeout",
                                                   "promotion_required", "game_over"):
                    # Mijoz holati eskirgan bo'lishi mumkin: to'g'ri holatni qayta yuboramiz
                    await ws.send_json({"type": "state", "game": live.snapshot(user.id)})
    except WebSocketDisconnect:
        pass
    except Exception:
        log.exception("WebSocket xatosi")
    finally:
        if live is not None:
            live.sockets.pop(ws, None)
