import chess

from app import elo
from app.game import BLACK, WHITE, GameState


def play(g, ucis, t0=1000.0, step=1.0):
    t = t0
    for u in ucis:
        r = g.make_move(g.turn, u, t)
        assert r.ok, (u, r.error)
        t += step
    return t


def test_scholars_mate():
    g = GameState()
    play(g, ["e2e4", "e7e5", "d1h5", "b8c6", "f1c4", "g8f6", "h5f7"])
    assert g.status == "finished" and g.result == "1-0" and g.reason == "mate"
    assert g.sans[-1] == "Qxf7#"
    assert g.make_move(BLACK, "a7a6", 0).error == "game_over"


def test_illegal_and_turn_checks():
    g = GameState()
    assert g.make_move(BLACK, "e7e5", 0).error == "not_your_turn"
    assert g.make_move(WHITE, "e2e5", 0).error == "illegal_move"
    assert g.make_move(WHITE, "zz", 0).error == "bad_move"
    assert g.make_move(WHITE, "e2e4", 0).ok
    assert g.moves == ["e2e4"]


def test_cannot_leave_king_in_check():
    g = GameState()
    play(g, ["e2e4", "e7e5", "d1h5", "b8c6"])
    g2 = GameState(moves=["e2e4", "f7f6", "d1h5"])  # qora shohi shaxda
    assert g2.board.is_check()
    assert g2.make_move(BLACK, "a7a6", 0).error == "illegal_move"
    assert g2.make_move(BLACK, "g7g6", 0).ok


def test_castling_and_en_passant():
    g = GameState()
    play(g, ["e2e4", "g8f6", "g1f3", "b8c6", "f1e2", "e7e6", "e1g1"])
    assert g.board.piece_at(chess.G1).piece_type == chess.KING
    assert g.board.piece_at(chess.F1).piece_type == chess.ROOK
    g = GameState()
    play(g, ["e2e4", "a7a6", "e4e5", "d7d5", "e5d6"])
    assert g.board.piece_at(chess.D5) is None and g.board.piece_at(chess.D6).piece_type == chess.PAWN


def test_castling_not_allowed_through_check():
    g = GameState()
    g.board = chess.Board("4k3/8/8/8/8/8/5r2/R3K2R w KQ - 0 1")   # f2 rok f1 ni uradi
    assert g.make_move(WHITE, "e1g1", 0).error == "illegal_move"
    assert g.make_move(WHITE, "e1c1", 0).ok


def test_promotion_required_and_chosen():
    g = GameState()
    g.board = chess.Board("8/P6k/8/8/8/8/8/K7 w - - 0 1")
    assert g.make_move(WHITE, "a7a8", 0).error == "promotion_required"
    legal, promo = g.legal_map()
    assert "a7a8" in promo and "a8" in legal["a7"]
    assert g.make_move(WHITE, "a7a8n", 0).ok
    assert g.board.piece_at(chess.A8).piece_type == chess.KNIGHT


def test_stalemate_is_draw():
    g = GameState()
    g.board = chess.Board("k7/8/1Q6/8/8/8/8/7K w - - 0 1")
    assert g.make_move(WHITE, "b6c7", 0).ok
    assert g.result == "1/2-1/2" and g.reason == "stalemate"


def test_insufficient_material():
    g = GameState()
    g.board = chess.Board("k7/8/8/8/8/8/1p6/K7 w - - 0 1")
    assert g.make_move(WHITE, "a1b2", 0).ok
    assert g.result == "1/2-1/2" and g.reason == "insufficient"


def test_threefold_repetition_draw():
    g = GameState()
    play(g, ["g1f3", "g8f6", "f3g1", "f6g8"])
    play(g, ["g1f3", "g8f6", "f3g1"])
    assert g.status == "active"                       # hali 2 marta xolos: o'yin davom etadi
    assert g.make_move(BLACK, "f6g8", 9999).ok        # boshlang'ich pozitsiya 3-marta
    assert g.status == "finished" and g.result == "1/2-1/2" and g.reason == "repetition"


def test_fifty_move_rule():
    g = GameState()
    g.board = chess.Board("4k3/8/8/8/8/8/8/R3K3 w - - 99 80")
    assert g.make_move(WHITE, "a1a2", 0).ok
    assert g.result == "1/2-1/2" and g.reason == "50moves"


def test_clock_runs_after_both_moved_and_timeout():
    g = GameState(base_ms=60_000)
    assert g.make_move(WHITE, "e2e4", 100).ok          # soat hali yurmaydi
    assert g.make_move(BLACK, "e7e5", 500).ok          # 400 soniya kutildi, hisoblanmaydi
    assert g.clocks_now(500) == {WHITE: 60_000, BLACK: 60_000}
    assert g.clocks_now(510)[WHITE] == 50_000          # endi oq soati yuradi
    assert g.make_move(WHITE, "g1f3", 520).ok
    assert g.clock[WHITE] == 40_000
    assert g.make_move(BLACK, "b8c6", 530).ok
    # oq 100 soniya o'ylab vaqti tugaydi
    r = g.make_move(WHITE, "f1c4", 700)
    assert not r.ok and r.error == "timeout"
    assert g.result == "0-1" and g.reason == "timeout" and g.moves[-1] == "b8c6"


def test_check_timeout_without_move():
    g = GameState(base_ms=10_000, moves=["e2e4", "e7e5"], last_move_ts=0.0)
    assert not g.check_timeout(5)
    assert g.check_timeout(11)
    assert g.status == "finished" and g.result == "0-1" and g.reason == "timeout"   # oq vaqti tugadi


def test_timeout_vs_insufficient_is_draw():
    g = GameState(base_ms=10_000, moves=["e2e4", "e7e5", "g1f3"], last_move_ts=0.0)
    g.board = chess.Board("k7/8/8/8/8/8/8/KB6 b - - 0 40")     # qora yuradi; oqda faqat fil
    assert g.check_timeout(20)
    assert g.result == "1/2-1/2" and g.reason == "timeout"      # fil bilan mat qilib bo'lmaydi


def test_increment():
    g = GameState(base_ms=60_000, inc_ms=2_000)
    play(g, ["e2e4", "e7e5"], t0=0, step=0)
    assert g.make_move(WHITE, "g1f3", 10).ok
    assert g.clock[WHITE] == 60_000 - 10_000 + 2_000


def test_untimed_never_times_out():
    g = GameState()
    g.make_move(WHITE, "e2e4", 0)
    g.make_move(BLACK, "e7e5", 10)
    assert not g.check_timeout(10**9)
    assert g.to_dict(10**9)["clock_running"] is False


def test_resign_and_abort():
    g = GameState()
    g.make_move(WHITE, "e2e4", 0)
    assert g.resign(WHITE)
    assert g.status == "finished" and g.result == "" and g.reason == "aborted"
    g = GameState(moves=["e2e4", "e7e5"])
    assert g.resign(WHITE) and g.result == "0-1" and g.reason == "resign"
    assert not g.resign(BLACK)


def test_draw_offers():
    g = GameState(moves=["e2e4", "e7e5"])
    assert g.offer_draw(WHITE) and g.draw_offer == WHITE
    assert not g.accept_draw(WHITE)           # o'z taklifini qabul qilolmaydi
    assert g.decline_draw(BLACK) and g.draw_offer is None
    assert g.offer_draw(WHITE)
    assert g.make_move(WHITE, "g1f3", 1).ok and g.draw_offer == WHITE   # o'z yurishi taklifni bekor qilmaydi
    assert g.make_move(BLACK, "b8c6", 2).ok and g.draw_offer is None    # raqib yurdi: rad
    assert g.offer_draw(WHITE) and g.offer_draw(BLACK)                  # o'zaro taklif = kelishuv
    assert g.result == "1/2-1/2" and g.reason == "agreed"


def test_no_draw_offer_before_first_moves():
    assert not GameState().offer_draw(WHITE)


def test_restore_roundtrip():
    g = GameState(base_ms=300_000)
    play(g, ["e2e4", "e7e5", "g1f3", "b8c6"])
    g2 = GameState(base_ms=300_000, moves=g.moves, white_ms=g.clock[WHITE], black_ms=g.clock[BLACK],
                   last_move_ts=g.last_move_ts)
    assert g2.board.fen() == g.board.fen() and g2.sans == g.sans
    assert g2.to_dict(2000) == g.to_dict(2000)


def test_legal_map_start_position():
    legal, promo = GameState().legal_map()
    assert sorted(legal["e2"]) == ["e3", "e4"] and promo == []
    assert sum(len(v) for v in legal.values()) == 20


def test_elo():
    assert elo.delta(1200, 1200, 1, 0) == 20
    assert elo.delta(1200, 1200, 0.5, 0) == 0
    assert elo.delta(1200, 1200, 0, 0) == -20
    assert elo.delta(1600, 1200, 1, 0) < 20
    assert elo.delta(100, 2000, 0, 0) == 0          # pastga tushmaydi
    assert elo.k_factor(5, 1500) == 40 and elo.k_factor(50, 1500) == 20 and elo.k_factor(50, 2500) == 10


def test_random_games_never_break():
    import random
    rng = random.Random(42)
    for _ in range(200):
        g = GameState(base_ms=300_000)
        t = 0.0
        for _ply in range(600):
            if g.status != "active":
                break
            legal, promo = g.legal_map()
            assert legal, "faol o'yinda yurish bo'lishi kerak"
            frm = rng.choice(sorted(legal))
            to = rng.choice(legal[frm])
            uci = frm + to + ("q" if frm + to in promo else "")
            t += rng.random()
            r = g.make_move(g.turn, uci, t)
            assert r.ok, (uci, r.error)
        d = g.to_dict(t)
        g2 = GameState(base_ms=300_000, moves=g.moves, white_ms=g.clock[WHITE], black_ms=g.clock[BLACK],
                       last_move_ts=g.last_move_ts, status=g.status, result=g.result, reason=g.reason)
        assert g2.board.fen() == g.board.fen() and g2.to_dict(t) == d
        if g.status == "finished":
            assert g.result in ("1-0", "0-1", "1/2-1/2")
