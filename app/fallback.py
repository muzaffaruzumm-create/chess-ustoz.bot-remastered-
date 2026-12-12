"""Zaxira dvigatel: Stockfish ishlamay qolsa ham bot o'ynashda davom etadi (sodda, lekin xatosiz)."""
import random

import chess

VALUES = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
          chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}
MATE = 100_000
CENTER = chess.SquareSet([chess.D4, chess.E4, chess.D5, chess.E5])


def _evaluate(board: chess.Board) -> int:
    """Hozir yurayotgan tomon uchun baho (santipiyoda)."""
    score = 0
    for sq, piece in board.piece_map().items():
        v = VALUES[piece.piece_type]
        if piece.piece_type in (chess.PAWN, chess.KNIGHT, chess.BISHOP) and sq in CENTER:
            v += 20
        score += v if piece.color == board.turn else -v
    return score


def _order(board: chess.Board):
    def key(m: chess.Move):
        s = 0
        if board.is_capture(m):
            victim = board.piece_at(m.to_square)
            s += 10 + (VALUES[victim.piece_type] if victim else 100)
        if m.promotion:
            s += 800
        return -s
    return sorted(board.legal_moves, key=key)


def _negamax(board: chess.Board, depth: int, alpha: int, beta: int, ply: int) -> int:
    if board.is_checkmate():
        return -MATE + ply
    if board.is_stalemate() or board.is_insufficient_material() or board.is_repetition(2):
        return 0
    if depth == 0:
        return _evaluate(board)
    best = -MATE
    for m in _order(board):
        board.push(m)
        val = -_negamax(board, depth - 1, -beta, -alpha, ply + 1)
        board.pop()
        if val > best:
            best = val
        alpha = max(alpha, val)
        if alpha >= beta:
            break
    return best


def best_move(board: chess.Board, level: int, rng: random.Random | None = None) -> chess.Move:
    rng = rng or random
    moves = list(board.legal_moves)
    if not moves:
        raise ValueError("yurish yo'q")
    depth = {1: 1, 2: 2, 3: 3}.get(level, 2)
    if level == 1 and rng.random() < 0.3:     # oson daraja: ba'zan tasodifiy yuradi
        return rng.choice(moves)
    scored = []
    for m in _order(board):
        board.push(m)
        val = -_negamax(board, depth - 1, -MATE, MATE, 1)
        board.pop()
        scored.append((val, m))
    top = max(v for v, _ in scored)
    # Teng yaxshi yurishlardan tasodifiy birini tanlaymiz (o'yin bir xil bo'lib qolmasin)
    return rng.choice([m for v, m in scored if v >= top - (10 if level > 1 else 40)])
