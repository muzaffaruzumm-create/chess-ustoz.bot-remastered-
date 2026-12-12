"""O'yinlar xizmati: jonli o'yinlar, bot bilan o'ynash, do'stga havola, tasodifiy raqib, reyting."""
import asyncio
import datetime as dt
import logging
import secrets
import time
from collections import deque

import chess
from sqlalchemy import func, or_, select

from . import db, elo
from .engine import analyzer, clamp_level, engine
from .game import BLACK, WHITE, GameState

log = logging.getLogger("service")

TIME_PRESETS = (0, 180, 300, 600, 1800)      # soniya; 0 = vaqtsiz
MAX_OPEN_HUMAN_GAMES = 5
BOT_MIN_DELAY = 0.6                          # bot juda tez yurib yubormasligi uchun
RANDOM_STALE = 20                            # shuncha soniya so'rov kelmasa, navbatdan chiqariladi
WAITING_TTL = 24 * 3600                      # kutayotgan taklif muddati
IDLE_TTL = 3 * 24 * 3600                     # shuncha vaqt yurilmasa, o'yin bekor qilinadi
UTC = dt.timezone.utc


class ServiceError(Exception):
    def __init__(self, code: str, status: int = 400, **extra):
        super().__init__(code)
        self.code, self.status, self.extra = code, status, extra


def to_ts(d: dt.datetime | None) -> float | None:
    return d.replace(tzinfo=UTC).timestamp() if d else None


def to_dt(ts: float | None) -> dt.datetime | None:
    return dt.datetime.fromtimestamp(ts, UTC).replace(tzinfo=None) if ts else None


def other(color: str) -> str:
    return BLACK if color == WHITE else WHITE


class Live:
    """Xotiradagi bitta jonli o'yin."""

    def __init__(self, row: db.Game, players: dict[int, dict], code: str | None = None):
        self.id = row.id
        self.mode = row.mode
        self.level = row.level
        self.white_id = row.white_id
        self.black_id = row.black_id
        self.base_seconds = row.base_seconds
        self.players = players
        self.code = code
        self.deltas = {"w": row.white_delta, "b": row.black_delta}
        self.created_at = row.created_at
        self.lock = asyncio.Lock()
        self.sockets: dict = {}               # websocket -> user_id
        self.timer: asyncio.Task | None = None
        self.bot_task: asyncio.Task | None = None
        self.finalized = row.status == "finished"
        self.state = GameState(
            base_ms=row.base_seconds * 1000,
            moves=row.moves.split() if row.moves else [],
            white_ms=row.white_ms, black_ms=row.black_ms,
            last_move_ts=to_ts(row.last_move_at), status=row.status,
            result=row.result, reason=row.reason, draw_offer=row.draw_offer or None)

    # ---- ma'lumot ----
    def color_of(self, user_id: int | None) -> str | None:
        if user_id is None:
            return None
        if user_id == self.white_id:
            return WHITE
        if user_id == self.black_id:
            return BLACK
        return None

    def bot_color(self) -> str | None:
        if self.mode != "bot":
            return None
        return WHITE if self.white_id is None else BLACK

    @property
    def rated(self) -> bool:
        return self.mode in ("friend", "random") and bool(self.white_id) and bool(self.black_id)

    def player(self, user_id: int | None) -> dict:
        if user_id is None:
            return {"id": None, "name": "", "rating": None, "bot": True}
        return self.players.get(user_id) or {"id": user_id, "name": "?", "rating": None, "bot": False}

    def snapshot(self, viewer_id: int | None) -> dict:
        now = time.time()
        d = self.state.to_dict(now)
        you = self.color_of(viewer_id)
        if you != self.state.turn:
            d["legal"], d["promo"] = {}, []          # yurish navbati sizda emas
        d.update(id=self.id, mode=self.mode, level=self.level, base_seconds=self.base_seconds,
                 you=you, white=self.player(self.white_id), black=self.player(self.black_id),
                 rated=self.rated, server_ms=int(now * 1000), deltas=self.deltas,
                 code=self.code if self.state.status == "waiting" else None)
        return d

    async def broadcast(self):
        dead = []
        for ws, uid in list(self.sockets.items()):
            try:
                await ws.send_json({"type": "state", "game": self.snapshot(uid)})
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.sockets.pop(ws, None)

    async def persist(self):
        st = self.state
        async with db.session() as s:
            row = await s.get(db.Game, self.id)
            if row is None:
                return
            row.white_id, row.black_id = self.white_id, self.black_id
            row.moves = " ".join(st.moves)
            row.white_ms, row.black_ms = st.clock[WHITE], st.clock[BLACK]
            row.status, row.result, row.reason = st.status, st.result, st.reason
            row.draw_offer = st.draw_offer or ""
            row.last_move_at = to_dt(st.last_move_ts)
            row.white_delta, row.black_delta = self.deltas["w"], self.deltas["b"]
            if st.status == "finished" and row.finished_at is None:
                row.finished_at = db.utcnow()
            await s.commit()


class GameService:
    def __init__(self):
        self.live: dict[int, Live] = {}
        self.queue: dict[int, list[list]] = {}      # soniya -> [[user_id, oxirgi_so'rov_vaqti]]
        self.matched: dict[int, tuple[int, float]] = {}
        self.analysis_cache: dict[int, dict] = {}
        self._queue_lock = asyncio.Lock()
        self._rating_lock = asyncio.Lock()
        self._load_lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()
        self.notifier = None                        # async def (event: str, **data)

    # ---------- yordamchi ----------
    def _spawn(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        return t

    async def _notify(self, event: str, **data):
        if self.notifier is None:
            return
        try:
            await self.notifier(event, **data)
        except Exception:
            log.exception("Xabar yuborishda xato: %s", event)

    @staticmethod
    def _check_seconds(seconds: int):
        if seconds not in TIME_PRESETS:
            raise ServiceError("bad_time")

    async def _players(self, ids) -> dict[int, dict]:
        ids = [i for i in ids if i]
        if not ids:
            return {}
        async with db.session() as s:
            res = await s.execute(select(db.User).where(db.User.id.in_(ids)))
            return {u.id: {"id": u.id, "name": u.first_name or u.username or str(u.id),
                           "rating": u.rating, "bot": False} for u in res.scalars()}

    async def _open_human_count(self, user_id: int) -> int:
        async with db.session() as s:
            res = await s.execute(
                select(func.count()).select_from(db.Game).where(
                    db.Game.status.in_(("waiting", "active")), db.Game.mode != "bot",
                    or_(db.Game.white_id == user_id, db.Game.black_id == user_id)))
            return res.scalar_one()

    async def _check_can_open(self, user_id: int):
        if await self._open_human_count(user_id) >= MAX_OPEN_HUMAN_GAMES:
            raise ServiceError("too_many_games", 429)

    async def _make_live(self, row: db.Game, code: str | None = None) -> Live:
        live = Live(row, await self._players([row.white_id, row.black_id]), code)
        self.live[live.id] = live
        return live

    # ---------- yuklash ----------
    async def get_live(self, game_id: int) -> Live:
        live = self.live.get(game_id)
        if live is not None:
            return live
        async with self._load_lock:
            live = self.live.get(game_id)
            if live is not None:
                return live
            async with db.session() as s:
                row = await s.get(db.Game, game_id)
                if row is None:
                    raise ServiceError("not_found", 404)
                code = None
                if row.status == "waiting":
                    code = (await s.execute(select(db.Invite.code).where(db.Invite.game_id == game_id))).scalar()
            live = await self._make_live(row, code)
        if live.state.status == "active":
            async with live.lock:
                if live.state.check_timeout(time.time()):
                    await self._after_change(live)
                else:
                    self._schedule_timer(live)
                    self._kick_bot(live)
        return live

    async def resume_all(self):
        """Server qayta ishga tushganda faol o'yinlarni tiklaydi (taymerlar, bot yurishlari)."""
        async with db.session() as s:
            ids = list((await s.execute(select(db.Game.id).where(db.Game.status == "active"))).scalars())
        for gid in ids:
            try:
                await self.get_live(gid)
            except Exception:
                log.exception("O'yinni tiklab bo'lmadi: %s", gid)
        log.info("Tiklangan faol o'yinlar: %d", len(ids))

    # ---------- o'yin yaratish ----------
    async def create_bot_game(self, user_id: int, level: int, color: str, seconds: int) -> Live:
        self._check_seconds(seconds)
        level = clamp_level(level)
        if color == "random":
            color = secrets.choice((WHITE, BLACK))
        # Bir vaqtda bitta bot o'yini: eskisi reytingsiz bekor qilinadi
        async with db.session() as s:
            old = list((await s.execute(select(db.Game.id).where(
                db.Game.mode == "bot", db.Game.status == "active",
                or_(db.Game.white_id == user_id, db.Game.black_id == user_id)))).scalars())
        for gid in old:
            await self._abort(gid)
        ms = seconds * 1000
        async with db.session() as s:
            row = db.Game(mode="bot", level=level, base_seconds=seconds, white_ms=ms, black_ms=ms,
                          white_id=user_id if color == WHITE else None,
                          black_id=user_id if color == BLACK else None, status="active")
            s.add(row)
            await s.commit()
        live = await self._make_live(row)
        async with live.lock:
            self._kick_bot(live)
        return live

    async def create_friend_game(self, user_id: int, color: str, seconds: int) -> Live:
        self._check_seconds(seconds)
        await self._check_can_open(user_id)
        if color == "random":
            color = secrets.choice((WHITE, BLACK))
        ms = seconds * 1000
        code = secrets.token_hex(4)
        async with db.session() as s:
            row = db.Game(mode="friend", base_seconds=seconds, white_ms=ms, black_ms=ms,
                          white_id=user_id if color == WHITE else None,
                          black_id=user_id if color == BLACK else None, status="waiting")
            s.add(row)
            await s.flush()
            s.add(db.Invite(code=code, game_id=row.id))
            await s.commit()
        return await self._make_live(row, code)

    async def join_invite(self, user_id: int, code: str) -> Live:
        async with self._queue_lock:                  # ikki kishi bir vaqtda qo'shilib ketmasin
            async with db.session() as s:
                inv = await s.get(db.Invite, code.strip().lower())
            if inv is None:
                raise ServiceError("invite_not_found", 404)
            live = await self.get_live(inv.game_id)
            async with live.lock:
                st = live.state
                if live.color_of(user_id):
                    raise ServiceError("own_game", game_id=live.id)
                if st.status != "waiting":
                    raise ServiceError("invite_used", 409)
                await self._check_can_open(user_id)
                if live.white_id is None:
                    live.white_id = user_id
                else:
                    live.black_id = user_id
                live.players = await self._players([live.white_id, live.black_id])
                st.status = "active"
                live.code = None
                await live.persist()
                await live.broadcast()
                creator = live.white_id if live.black_id == user_id else live.black_id
        joiner = live.player(user_id)["name"]
        self._spawn(self._notify("game_joined", game_id=live.id, creator_id=creator, joiner_name=joiner))
        return live

    async def find_random(self, user_id: int, seconds: int) -> dict:
        self._check_seconds(seconds)
        async with self._queue_lock:
            now = time.time()
            for k in list(self.queue):
                self.queue[k] = [e for e in self.queue[k] if now - e[1] < RANDOM_STALE]
            await self._check_can_open(user_id)
            for k in self.queue:                      # oldingi navbatdan chiqaramiz
                self.queue[k] = [e for e in self.queue[k] if e[0] != user_id]
            bucket = self.queue.setdefault(seconds, [])
            if bucket:
                partner = bucket.pop(0)[0]
                a, b = (partner, user_id) if secrets.randbelow(2) else (user_id, partner)
                ms = seconds * 1000
                async with db.session() as s:
                    row = db.Game(mode="random", base_seconds=seconds, white_ms=ms, black_ms=ms,
                                  white_id=a, black_id=b, status="active")
                    s.add(row)
                    await s.commit()
                live = await self._make_live(row)
                self.matched[partner] = (live.id, now)
                return {"game_id": live.id}
            bucket.append([user_id, now])
            return {"queued": True}

    async def random_status(self, user_id: int) -> dict:
        async with self._queue_lock:
            if user_id in self.matched:
                return {"game_id": self.matched.pop(user_id)[0]}
            now = time.time()
            for entries in self.queue.values():
                for e in entries:
                    if e[0] == user_id:
                        e[1] = now                   # hali kutyapti
                        return {"queued": True}
            return {"queued": False}

    async def cancel_random(self, user_id: int):
        async with self._queue_lock:
            for k in self.queue:
                self.queue[k] = [e for e in self.queue[k] if e[0] != user_id]

    # ---------- harakatlar ----------
    async def act(self, game_id: int, user_id: int, action: str, uci: str | None = None):
        live = await self.get_live(game_id)
        color = live.color_of(user_id)
        if color is None:
            raise ServiceError("not_player", 403)
        err = None
        async with live.lock:
            st = live.state
            if st.status == "waiting":
                raise ServiceError("not_started")
            if st.status != "active":
                raise ServiceError("game_over")
            now = time.time()
            if action == "move":
                if not isinstance(uci, str) or not 4 <= len(uci) <= 5:
                    raise ServiceError("bad_move")
                res = st.make_move(color, uci.lower(), now)
                err = None if res.ok else res.error
            elif action == "resign":
                st.resign(color)
            elif action == "draw_offer":
                if not st.offer_draw(color):
                    err = "cannot_offer_draw"
                elif live.mode == "bot":
                    self._spawn(self._bot_draw(live))
            elif action == "draw_accept":
                if not st.accept_draw(color):
                    err = "no_draw_offer"
            elif action == "draw_decline":
                if not st.decline_draw(color):
                    err = "no_draw_offer"
            else:
                raise ServiceError("bad_action")
            if err is None or err == "timeout":
                await self._after_change(live)
        if err:
            raise ServiceError(err, game_id=game_id)

    async def cancel_waiting(self, game_id: int, user_id: int):
        """Do'st qo'shilmagan taklifni yaratuvchi bekor qiladi."""
        live = await self.get_live(game_id)
        if live.color_of(user_id) is None:
            raise ServiceError("not_player", 403)
        async with live.lock:
            if live.state.status != "waiting":
                raise ServiceError("not_waiting")
            live.state.abort()
            await self._after_change(live)

    async def _after_change(self, live: Live):
        """O'zgarishdan keyin: saqlash, reyting, taymer, yuborish, bot yurishi. live.lock ushlangan bo'lishi kerak."""
        if live.state.status == "finished":
            await self._finalize(live)
        else:
            await live.persist()
        self._schedule_timer(live)
        await live.broadcast()
        self._kick_bot(live)

    async def _abort(self, game_id: int):
        live = await self.get_live(game_id)
        async with live.lock:
            if live.state.status in ("active", "waiting"):
                live.state.abort()
                await self._after_change(live)

    # ---------- reyting ----------
    async def _finalize(self, live: Live):
        st = live.state
        if live.finalized:
            await live.persist()
            return
        live.finalized = True
        if live.rated and st.result in ("1-0", "0-1", "1/2-1/2") and st.reason != "aborted":
            async with self._rating_lock, db.session() as s:
                w, b = await s.get(db.User, live.white_id), await s.get(db.User, live.black_id)
                sw = {"1-0": 1.0, "0-1": 0.0}.get(st.result, 0.5)
                dw = elo.delta(w.rating, b.rating, sw, w.games)
                db_ = elo.delta(b.rating, w.rating, 1.0 - sw, b.games)
                for u, d, sc in ((w, dw, sw), (b, db_, 1.0 - sw)):
                    u.rating += d
                    u.games += 1
                    u.wins += sc == 1.0
                    u.losses += sc == 0.0
                    u.draws += sc == 0.5
                await s.commit()
                live.deltas = {"w": dw, "b": db_}
                live.players[w.id]["rating"], live.players[b.id]["rating"] = w.rating, b.rating
        await live.persist()
        self._spawn(self._notify("game_finished", game_id=live.id, mode=live.mode,
                                 white_id=live.white_id, black_id=live.black_id,
                                 result=st.result, reason=st.reason, deltas=dict(live.deltas)))

    # ---------- soat ----------
    def _schedule_timer(self, live: Live):
        if live.timer is not None and live.timer is not asyncio.current_task():
            live.timer.cancel()
        live.timer = None
        st = live.state
        if st.status == "active" and st.clock_running:
            ms = st.clocks_now(time.time())[st.turn]
            live.timer = asyncio.create_task(self._flag_later(live, ms / 1000 + 0.05))

    async def _flag_later(self, live: Live, delay: float):
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            return
        live.timer = None
        async with live.lock:
            if live.state.status != "active":
                return
            if live.state.check_timeout(time.time()):
                await self._after_change(live)
            else:
                self._schedule_timer(live)

    # ---------- bot ----------
    def _kick_bot(self, live: Live):
        st = live.state
        if live.mode == "bot" and st.status == "active" and st.turn == live.bot_color() \
                and (live.bot_task is None or live.bot_task.done()):
            live.bot_task = self._spawn(self._bot_move(live))

    async def _bot_move(self, live: Live):
        try:
            t0 = time.monotonic()
            async with live.lock:
                st = live.state
                if st.status != "active" or st.turn != live.bot_color():
                    return
                board, n = st.board.copy(), len(st.moves)
            move = await engine.best_move(board, live.level)
            wait = BOT_MIN_DELAY - (time.monotonic() - t0)
            if wait > 0:
                await asyncio.sleep(wait)
            async with live.lock:
                st = live.state
                if st.status != "active" or len(st.moves) != n or st.turn != live.bot_color():
                    return
                res = st.make_move(live.bot_color(), move.uci(), time.time())
                if res.ok or res.error == "timeout":
                    await self._after_change(live)
                else:
                    log.error("Bot noqonuniy yurish qildi: %s (%s)", move.uci(), res.error)
        except Exception:
            log.exception("Bot yurishida xato (o'yin %s)", live.id)

    async def _bot_draw(self, live: Live):
        """Durang taklifiga bot javobi: o'zi yomon yoki teng turgan bo'lsa qabul qiladi."""
        try:
            async with live.lock:
                st = live.state
                if st.status != "active" or st.draw_offer is None:
                    return
                board = st.board.copy()
            bc = live.bot_color()
            try:
                h = await analyzer.hint(board)
            except Exception:
                h = None
            accept = False
            if h and h["cp"] is not None:
                accept = (h["cp"] if bc == WHITE else -h["cp"]) <= 20
            await asyncio.sleep(1.0)
            async with live.lock:
                st = live.state
                if st.status != "active" or st.draw_offer is None or st.draw_offer == bc:
                    return
                (st.accept_draw if accept else st.decline_draw)(bc)
                await self._after_change(live)
        except Exception:
            log.exception("Bot durang javobida xato")

    async def hint(self, game_id: int, user_id: int) -> dict:
        live = await self.get_live(game_id)
        color = live.color_of(user_id)
        if color is None:
            raise ServiceError("not_player", 403)
        if live.mode != "bot":
            raise ServiceError("hint_not_allowed", 403)
        async with live.lock:
            st = live.state
            if st.status != "active" or st.turn != color:
                raise ServiceError("not_your_turn")
            board = st.board.copy()
        return await analyzer.hint(board)

    async def analysis(self, game_id: int, user_id: int) -> dict:
        live = await self.get_live(game_id)
        if live.color_of(user_id) is None:
            raise ServiceError("not_player", 403)
        st = live.state
        if st.status != "finished":
            raise ServiceError("game_not_finished")
        if len(st.moves) < 2:
            raise ServiceError("too_short")
        if game_id not in self.analysis_cache:
            res = await analyzer.analyze_game(list(st.moves))
            if not res.get("available"):
                raise ServiceError("analysis_unavailable", 503)
            if len(self.analysis_cache) > 100:
                self.analysis_cache.pop(next(iter(self.analysis_cache)))
            self.analysis_cache[game_id] = res
        return self.analysis_cache[game_id]

    # ---------- ma'lumotlar ----------
    async def my_games(self, user_id: int) -> list[dict]:
        """Tugallanmagan o'yinlar (davom ettirish uchun)."""
        async with db.session() as s:
            rows = list((await s.execute(select(db.Game).where(
                db.Game.status.in_(("waiting", "active")),
                or_(db.Game.white_id == user_id, db.Game.black_id == user_id))
                .order_by(db.Game.id.desc()).limit(10))).scalars())
        out = []
        names = await self._players({r.white_id for r in rows} | {r.black_id for r in rows})
        for r in rows:
            you = WHITE if r.white_id == user_id else BLACK
            opp = r.black_id if you == WHITE else r.white_id
            out.append({"id": r.id, "mode": r.mode, "status": r.status, "you": you, "level": r.level,
                        "base_seconds": r.base_seconds, "moves": len(r.moves.split()) if r.moves else 0,
                        "opponent": (names.get(opp) or {}).get("name", "")})
        return out

    async def history(self, user_id: int, limit: int = 20) -> list[dict]:
        async with db.session() as s:
            rows = list((await s.execute(select(db.Game).where(
                db.Game.status == "finished", db.Game.reason != "aborted",
                or_(db.Game.white_id == user_id, db.Game.black_id == user_id))
                .order_by(db.Game.id.desc()).limit(limit))).scalars())
        names = await self._players({r.white_id for r in rows} | {r.black_id for r in rows})
        out = []
        for r in rows:
            you = WHITE if r.white_id == user_id else BLACK
            opp = r.black_id if you == WHITE else r.white_id
            out.append({"id": r.id, "mode": r.mode, "level": r.level, "you": you, "result": r.result,
                        "reason": r.reason, "base_seconds": r.base_seconds,
                        "moves": len(r.moves.split()) if r.moves else 0,
                        "delta": r.white_delta if you == WHITE else r.black_delta,
                        "opponent": (names.get(opp) or {}).get("name", ""),
                        "date": (r.finished_at or r.created_at).strftime("%Y-%m-%d")})
        return out

    async def leaderboard(self, user_id: int, limit: int = 20) -> dict:
        top = await db.top_users(limit)
        me = await db.get_user(user_id)
        rank = None
        if me and me.games > 0:
            async with db.session() as s:
                better = (await s.execute(select(func.count()).select_from(db.User).where(
                    db.User.games > 0, db.User.banned.is_(False), db.User.rating > me.rating))).scalar_one()
            rank = better + 1
        return {"top": [{"id": u.id, "name": u.first_name or u.username or str(u.id), "rating": u.rating,
                         "games": u.games, "wins": u.wins} for u in top], "my_rank": rank}

    # ---------- tozalash ----------
    async def cleanup(self):
        now = db.utcnow()
        async with db.session() as s:
            waiting = list((await s.execute(select(db.Game.id).where(
                db.Game.status == "waiting",
                db.Game.created_at < now - dt.timedelta(seconds=WAITING_TTL)))).scalars())
            idle = list((await s.execute(select(db.Game.id).where(
                db.Game.status == "active", db.Game.base_seconds == 0,
                func.coalesce(db.Game.last_move_at, db.Game.created_at) < now - dt.timedelta(seconds=IDLE_TTL)))).scalars())
        for gid in waiting + idle:
            try:
                await self._abort(gid)
            except Exception:
                log.exception("Tozalashda xato: %s", gid)
        t = time.time()
        for k in [k for k, v in self.matched.items() if t - v[1] > 600]:
            self.matched.pop(k, None)
        for gid in [g for g, lv in self.live.items() if lv.state.status == "finished" and not lv.sockets]:
            self.live.pop(gid, None)               # tugagan va hech kim ko'rmayotgan o'yinlar xotiradan chiqadi

    async def shutdown(self):
        tasks = [lv.timer for lv in self.live.values() if lv.timer] + list(self._tasks)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)   # tugashini kutamiz


svc = GameService()
