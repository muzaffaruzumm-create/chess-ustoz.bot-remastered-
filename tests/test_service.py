import asyncio
import time

import pytest

from app import db
from app.game import WHITE
from app.service import ServiceError, svc, to_dt


@pytest.fixture()
async def env(tmp_path):
    db.init_engine(f"sqlite+aiosqlite:///{tmp_path}/s.db")
    await db.create_tables()
    svc.live.clear(); svc.queue.clear(); svc.matched.clear()
    for uid in (1, 2):
        await db.upsert_user({"id": uid, "first_name": f"P{uid}"})
    yield
    await svc.shutdown()
    await db.dispose()


async def make_row(**kw):
    base = dict(mode="random", white_id=1, black_id=2, base_seconds=1, white_ms=1000, black_ms=1000,
                status="active")
    base.update(kw)
    async with db.session() as s:
        row = db.Game(**base)
        s.add(row)
        await s.commit()
    return row


async def test_flag_timer_ends_game_and_updates_rating(env):
    row = await make_row()
    live = await svc.get_live(row.id)
    await svc.act(row.id, 1, "move", "e2e4")
    await svc.act(row.id, 2, "move", "e7e5")
    assert live.timer is not None                           # oq soati yurmoqda
    await asyncio.sleep(1.5)
    assert live.state.status == "finished" and live.state.result == "0-1" and live.state.reason == "timeout"
    w, b = await db.get_user(1), await db.get_user(2)
    assert (w.rating, b.rating, w.losses, b.wins) == (1180, 1220, 1, 1)


async def test_restart_restores_game(env):
    row = await make_row(base_seconds=300, white_ms=300000, black_ms=300000)
    await svc.get_live(row.id)
    await svc.act(row.id, 1, "move", "e2e4")
    await svc.act(row.id, 2, "move", "c7c5")
    await svc.act(row.id, 1, "draw_offer")
    old = svc.live[row.id]
    before = old.snapshot(1)
    clock_before, ts_before = dict(old.state.clock), old.state.last_move_ts
    svc.live.clear()                                        # server qayta ishga tushdi
    new = await svc.get_live(row.id)
    after = new.snapshot(1)
    for k in ("fen", "moves", "san", "turn", "draw_offer", "status"):
        assert before[k] == after[k], k
    assert new.state.clock == clock_before                  # saqlangan soat qiymatlari bir xil
    assert abs(new.state.last_move_ts - ts_before) < 0.01   # oxirgi yurish vaqti saqlangan
    assert after["draw_offer"] == "w" and new.timer is not None   # taymer qayta ishga tushdi


async def test_flagged_while_server_was_asleep(env):
    row = await make_row(moves="e2e4 e7e5", white_ms=1000, black_ms=1000,
                         last_move_at=to_dt(time.time() - 30))
    live = await svc.get_live(row.id)                       # yuklanganda vaqti tugagani aniqlanadi
    assert live.state.status == "finished" and live.state.result == "0-1"
    assert (await db.get_user(1)).rating == 1180


async def test_bot_moves_first_when_user_is_black(env):
    live = await svc.create_bot_game(1, 1, "b", 0)
    for _ in range(50):
        if live.state.moves:
            break
        await asyncio.sleep(0.1)
    assert len(live.state.moves) == 1 and live.state.turn == "b"
    assert live.bot_color() == WHITE and not live.rated


async def test_new_bot_game_aborts_old_one(env):
    first = await svc.create_bot_game(1, 1, "w", 0)
    second = await svc.create_bot_game(1, 2, "w", 0)
    assert first.state.status == "finished" and first.state.reason == "aborted"
    assert second.state.status == "active"
    assert (await db.get_user(1)).games == 0               # bot o'yini reytingga ta'sir qilmaydi


async def test_bot_answers_draw_offer(env):
    live = await svc.create_bot_game(1, 1, "w", 0)
    await svc.act(live.id, 1, "move", "e2e4")
    for _ in range(100):
        if len(live.state.moves) == 2:
            break
        await asyncio.sleep(0.1)
    assert len(live.state.moves) == 2, "bot javob yurmadi"
    await svc.act(live.id, 1, "draw_offer")
    for _ in range(80):
        if live.state.draw_offer is None:
            break
        await asyncio.sleep(0.1)
    assert live.state.draw_offer is None                    # qabul qildi yoki rad etdi, osilib qolmadi


async def test_abort_before_two_moves_is_unrated(env):
    row = await make_row(base_seconds=0, white_ms=0, black_ms=0)
    await svc.get_live(row.id)
    await svc.act(row.id, 1, "move", "e2e4")
    await svc.act(row.id, 1, "resign")
    live = svc.live[row.id]
    assert live.state.reason == "aborted"
    assert (await db.get_user(1)).games == 0 and (await db.get_user(2)).rating == 1200


async def test_errors(env):
    row = await make_row(base_seconds=0, white_ms=0, black_ms=0)
    with pytest.raises(ServiceError) as e:
        await svc.act(row.id, 99, "move", "e2e4")
    assert e.value.code == "not_player"
    with pytest.raises(ServiceError) as e:
        await svc.act(row.id, 2, "move", "e7e5")
    assert e.value.code == "not_your_turn"
    with pytest.raises(ServiceError) as e:
        await svc.act(row.id, 1, "move", "e2e5")
    assert e.value.code == "illegal_move"
    with pytest.raises(ServiceError) as e:
        await svc.get_live(9999)
    assert e.value.code == "not_found"
    with pytest.raises(ServiceError) as e:
        await svc.act(row.id, 1, "fly")
    assert e.value.code == "bad_action"
    with pytest.raises(ServiceError) as e:
        await svc.analysis(row.id, 1)
    assert e.value.code == "game_not_finished"


async def test_analysis_after_finish(env):
    row = await make_row(base_seconds=0, white_ms=0, black_ms=0)
    for who, uci in [(1, "f2f3"), (2, "e7e5"), (1, "g2g4"), (2, "d8h4")]:
        await svc.act(row.id, who, "move", uci)
    res = await svc.analysis(row.id, 1)
    assert res["available"] and res["moves"][2]["tag"] == "blunder"
    assert (await svc.analysis(row.id, 2)) is res           # ikkinchi marta keshdan


async def test_cleanup_aborts_stale_waiting(env):
    import datetime as dt
    row = await make_row(mode="friend", status="waiting", black_id=None, base_seconds=0, white_ms=0, black_ms=0,
                         created_at=db.utcnow() - dt.timedelta(days=2))
    await svc.cleanup()
    live = await svc.get_live(row.id)
    assert live.state.status == "finished" and live.state.reason == "aborted"
