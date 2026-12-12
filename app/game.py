"""O'yin mantig'i: qoidalar, soat, durang, taslim. Baza va tarmoqsiz (oson sinaladi)."""
from dataclasses import dataclass

import chess

WHITE, BLACK = "w", "b"
REASON_BY_TERMINATION = {
    chess.Termination.CHECKMATE: "mate",
    chess.Termination.STALEMATE: "stalemate",
    chess.Termination.INSUFFICIENT_MATERIAL: "insufficient",
    chess.Termination.SEVENTYFIVE_MOVES: "75moves",
    chess.Termination.FIVEFOLD_REPETITION: "repetition",
    chess.Termination.FIFTY_MOVES: "50moves",
    chess.Termination.THREEFOLD_REPETITION: "repetition",
}


@dataclass
class MoveResult:
    ok: bool
    error: str = ""
    san: str = ""


class GameState:
    """Bitta o'yin holati. Vaqt `now` (soniya) sifatida tashqaridan beriladi."""

    def __init__(self, base_ms: int = 0, inc_ms: int = 0, moves: list[str] | None = None,
                 white_ms: int | None = None, black_ms: int | None = None,
                 last_move_ts: float | None = None, status: str = "active",
                 result: str = "", reason: str = "", draw_offer: str | None = None):
        self.base_ms = base_ms
        self.inc_ms = inc_ms
        self.board = chess.Board()
        self.moves: list[str] = []
        self.sans: list[str] = []
        for uci in moves or []:
            self.sans.append(self.board.san(chess.Move.from_uci(uci)))
            self.board.push_uci(uci)
            self.moves.append(uci)
        self.clock = {WHITE: base_ms if white_ms is None else white_ms,
                      BLACK: base_ms if black_ms is None else black_ms}
        self.last_move_ts = last_move_ts
        self.status = status
        self.result = result
        self.reason = reason
        self.draw_offer = draw_offer

    # ---- yordamchi ----
    @property
    def turn(self) -> str:
        return WHITE if self.board.turn == chess.WHITE else BLACK

    @property
    def timed(self) -> bool:
        return self.base_ms > 0

    def _clock_running(self) -> bool:
        # Har ikki tomon birinchi yurishini qilguncha soat yurmaydi
        return self.timed and self.status == "active" and len(self.moves) >= 2 \
            and self.last_move_ts is not None

    def clocks_now(self, now: float) -> dict[str, int]:
        c = dict(self.clock)
        if self._clock_running():
            elapsed = max(0, int((now - self.last_move_ts) * 1000))
            c[self.turn] = max(0, c[self.turn] - elapsed)
        return c

    @property
    def clock_running(self) -> bool:
        return self._clock_running()

    def abort(self):
        """O'yinni reytingsiz bekor qiladi."""
        if self.status in ("active", "waiting"):
            self.status, self.result, self.reason, self.draw_offer = "finished", "", "aborted", None

    def _finish(self, result: str, reason: str):
        self.status = "finished"
        self.result = result
        self.reason = reason
        self.draw_offer = None

    def _win_for(self, color: str) -> str:
        return "1-0" if color == WHITE else "0-1"

    # ---- soat ----
    def check_timeout(self, now: float) -> bool:
        """Yurish navbatidagi tomon vaqti tugagan bo'lsa o'yinni tugatadi."""
        if not self._clock_running():
            return False
        if self.clocks_now(now)[self.turn] > 0:
            return False
        self.clock[self.turn] = 0
        loser = self.turn
        winner = BLACK if loser == WHITE else WHITE
        # Raqibda mat qilishga material yetmasa, vaqt tugashi durang
        win_color = chess.WHITE if winner == WHITE else chess.BLACK
        if self.board.has_insufficient_material(win_color):
            self._finish("1/2-1/2", "timeout")
        else:
            self._finish(self._win_for(winner), "timeout")
        return True

    # ---- yurish ----
    def make_move(self, color: str, uci: str, now: float) -> MoveResult:
        if self.status != "active":
            return MoveResult(False, "game_over")
        if color != self.turn:
            return MoveResult(False, "not_your_turn")
        if self.check_timeout(now):
            return MoveResult(False, "timeout")
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            return MoveResult(False, "bad_move")
        if move not in self.board.legal_moves:
            # Piyoda oxirgi qatorga chiqsa, qaysi dona kerakligi aytilmagan bo'lishi mumkin
            if move.promotion is None and chess.Move(move.from_square, move.to_square, chess.QUEEN) \
                    in self.board.legal_moves:
                return MoveResult(False, "promotion_required")
            return MoveResult(False, "illegal_move")
        if self._clock_running():
            elapsed = max(0, int((now - self.last_move_ts) * 1000))
            self.clock[color] = max(0, self.clock[color] - elapsed)
        if self.timed and len(self.moves) >= 2:
            self.clock[color] += self.inc_ms
        san = self.board.san(move)
        self.board.push(move)
        self.moves.append(move.uci())
        self.sans.append(san)
        self.last_move_ts = now
        if self.draw_offer is not None and self.draw_offer != color:
            self.draw_offer = None          # raqib yurdi: taklif rad etilgan hisoblanadi
        outcome = self.board.outcome()           # mat, pat, material yetmasligi, 75 yurish, 5 takror
        if outcome is not None:
            reason = REASON_BY_TERMINATION.get(outcome.termination, "draw")
            if outcome.winner is None:
                self._finish("1/2-1/2", reason)
            else:
                self._finish(self._win_for(WHITE if outcome.winner else BLACK), reason)
        elif self.board.is_repetition(3):        # pozitsiya haqiqatan 3 marta takrorlandi
            self._finish("1/2-1/2", "repetition")
        elif self.board.is_fifty_moves():        # 50 yurish qoidasi
            self._finish("1/2-1/2", "50moves")
        return MoveResult(True, san=san)

    # ---- taslim va durang ----
    def resign(self, color: str) -> bool:
        if self.status != "active":
            return False
        if len(self.moves) < 2:
            # Boshlanmagan o'yin: bekor qilinadi, reytingga ta'sir qilmaydi
            self.status, self.result, self.reason, self.draw_offer = "finished", "", "aborted", None
            return True
        self._finish(self._win_for(BLACK if color == WHITE else WHITE), "resign")
        return True

    def offer_draw(self, color: str) -> bool:
        if self.status != "active" or len(self.moves) < 2 or self.draw_offer == color:
            return False
        if self.draw_offer is not None:      # raqib allaqachon taklif qilgan: bu qabul qilish
            return self.accept_draw(color)
        self.draw_offer = color
        return True

    def accept_draw(self, color: str) -> bool:
        if self.status != "active" or self.draw_offer is None or self.draw_offer == color:
            return False
        self._finish("1/2-1/2", "agreed")
        return True

    def decline_draw(self, color: str) -> bool:
        if self.status != "active" or self.draw_offer is None or self.draw_offer == color:
            return False
        self.draw_offer = None
        return True

    # ---- mijozga yuboriladigan holat ----
    def legal_map(self) -> tuple[dict[str, list[str]], list[str]]:
        legal: dict[str, list[str]] = {}
        promo: set[str] = set()
        if self.status == "active":
            for m in self.board.legal_moves:
                f, t = chess.square_name(m.from_square), chess.square_name(m.to_square)
                if m.promotion:
                    promo.add(f + t)
                if t not in legal.setdefault(f, []):
                    legal[f].append(t)
        return legal, sorted(promo)

    def to_dict(self, now: float) -> dict:
        legal, promo = self.legal_map()
        clocks = self.clocks_now(now)
        last = None
        if self.moves:
            last = [self.moves[-1][:2], self.moves[-1][2:4]]
        return {
            "fen": self.board.fen(),
            "moves": list(self.moves),
            "san": list(self.sans),
            "turn": self.turn,
            "white_ms": clocks[WHITE],
            "black_ms": clocks[BLACK],
            "timed": self.timed,
            "clock_running": self._clock_running(),
            "status": self.status,
            "result": self.result,
            "reason": self.reason,
            "draw_offer": self.draw_offer,
            "in_check": self.board.is_check(),
            "last_move": last,
            "legal": legal,
            "promo": promo,
        }
