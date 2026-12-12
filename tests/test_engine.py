import os
import random

import chess
import pytest

from app import fallback
from app.engine import Engine, classify, clamp_level, win_percent

SF = "/usr/games/stockfish"
needs_sf = pytest.mark.skipif(not os.path.exists(SF), reason="Stockfish o'rnatilmagan")
MATE_IN_1 = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"       # Rd8#


def test_helpers():
    assert clamp_level(0) == 1 and clamp_level(9) == 3 and clamp_level("x") == 2 and clamp_level(2) == 2
    assert classify(10) == "ok" and classify(100) == "inaccuracy"
    assert classify(200) == "mistake" and classify(400) == "blunder"
    assert 49 < win_percent(0) < 51 and win_percent(500) > 80 > win_percent(-500) + 60


def test_fallback_always_legal_and_finds_mate():
    rng = random.Random(1)
    for level in (1, 2, 3):
        b = chess.Board()
        for _ in range(30):
            if b.is_game_over():
                break
            m = fallback.best_move(b, level, rng)
            assert m in b.legal_moves
            b.push(m)
    b = chess.Board(MATE_IN_1)
    assert fallback.best_move(b, 3, rng).uci() == "d1d8"
    assert fallback.best_move(b, 2, rng).uci() == "d1d8"


def test_fallback_takes_free_queen():
    b = chess.Board("4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1")     # Rxd5
    assert fallback.best_move(b, 2, random.Random(0)).uci() == "d1d5"


@needs_sf
async def test_stockfish_all_levels_legal_and_mate():
    e = Engine(SF)
    try:
        for level in (1, 2, 3):
            b = chess.Board()
            m = await e.best_move(b, level)
            assert m in b.legal_moves
        m = await e.best_move(chess.Board(MATE_IN_1), 3)
        assert m.uci() == "d1d8"
    finally:
        await e.close()


@needs_sf
async def test_hint_and_no_moves():
    e = Engine(SF)
    try:
        h = await e.hint(chess.Board(MATE_IN_1))
        assert h["move"] == "d1d8" and h["san"] == "Rd8#"
        with pytest.raises(ValueError):
            await e.hint(chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"))    # mat qilingan
    finally:
        await e.close()


@needs_sf
async def test_analyze_flags_blunder():
    e = Engine(SF)
    try:
        # 2...Qh4?? emas: 1.e4 e5 2.Qh5 Nc6 3.Qxf7# emas. Oddiy xato: 1.f3 e5 2.g4?? Qh4#
        res = await e.analyze_game(["f2f3", "e7e5", "g2g4", "d8h4"], secs=0.1)
        assert res["available"] and len(res["moves"]) == 4
        assert res["moves"][2]["tag"] == "blunder" and res["moves"][2]["color"] == "w"
        assert res["moves"][2]["best"] is not None
        assert res["moves"][3]["tag"] == "ok"
        assert res["accuracy"]["w"] < res["accuracy"]["b"]
    finally:
        await e.close()


async def test_missing_stockfish_falls_back():
    e = Engine("/yo'q/stockfish")
    b = chess.Board(MATE_IN_1)
    m = await e.best_move(b, 3)
    assert m.uci() == "d1d8" and e.disabled
    assert (await e.hint(b))["move"] == "d1d8"
    assert (await e.analyze_game(["e2e4"]))["available"] is False


@needs_sf
async def test_engine_recovers_after_crash():
    import asyncio
    e = Engine(SF)
    try:
        b = chess.Board(MATE_IN_1)
        assert (await e.best_move(b, 3)).uci() == "d1d8"
        first = e._engine
        e._transport.get_pid()
        e._transport.kill()                      # jarayonni majburan o'ldiramiz
        await asyncio.sleep(0.3)
        assert (await e.best_move(b, 3)).uci() == "d1d8"
        assert e._engine is not None and e._engine is not first   # yangi jarayon ishga tushdi
        assert not e.disabled
    finally:
        await e.close()
