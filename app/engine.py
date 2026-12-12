"""Stockfish bilan ishlash: bot yurishi (3 daraja), maslahat, o'yin tahlili.

Bepul serverda xotira kam, shuning uchun bitta dvigatel jarayoni, bitta ish ketma-ket.
Stockfish topilmasa yoki o'lib qolsa, zaxira dvigatelga o'tadi.
"""
import asyncio
import logging
import math

import chess
import chess.engine

from . import fallback
from .config import settings

log = logging.getLogger("engine")

# daraja -> (sozlama, vaqt chegarasi soniyada)
LEVELS = {
    1: ({"UCI_LimitStrength": False, "Skill Level": 0}, 0.05),       # Oson
    2: ({"UCI_LimitStrength": True, "UCI_Elo": 1700}, 0.3),          # O'rta
    3: ({"UCI_LimitStrength": True, "UCI_Elo": 2300}, 0.8),          # Qiyin
}
FULL = ({"UCI_LimitStrength": False, "Skill Level": 20}, 0.5)        # maslahat va tahlil uchun
CALL_TIMEOUT = 15.0
MATE_CP = 10_000
CLAMP_CP = 1000                                                      # tahlilda baho chegarasi


def clamp_level(level) -> int:
    try:
        return min(3, max(1, int(level)))
    except (TypeError, ValueError):
        return 2


def win_percent(cp: float) -> float:
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def classify(loss_cp: float) -> str:
    if loss_cp >= 350:
        return "blunder"
    if loss_cp >= 180:
        return "mistake"
    if loss_cp >= 80:
        return "inaccuracy"
    return "ok"


class Engine:
    def __init__(self, path: str | None = None):
        self.path = path or settings.stockfish_path
        self._transport = None
        self._engine: chess.engine.UciProtocol | None = None
        self._lock = asyncio.Lock()
        self._cfg_key = None
        self.disabled = False          # Stockfish umuman topilmadi

    @property
    def available(self) -> bool:
        return not self.disabled

    async def _start(self):
        if self._engine is not None:
            return
        self._transport, self._engine = await chess.engine.popen_uci(self.path)
        opts = self._engine.options
        cfg = {}
        if "Threads" in opts:
            cfg["Threads"] = 1
        if "Hash" in opts:
            cfg["Hash"] = 16
        if cfg:
            await self._engine.configure(cfg)
        self._cfg_key = None

    async def _kill(self):
        eng, self._engine, self._transport, self._cfg_key = self._engine, None, None, None
        if eng is not None:
            try:
                await asyncio.wait_for(eng.quit(), 2)
            except Exception:
                try:
                    eng.close()
                except Exception:
                    pass

    async def close(self):
        async with self._lock:
            await self._kill()

    def reset(self):
        """Faqat testlar uchun: boshqa hodisalar siklida qolgan jarayonni tashlab, noldan boshlaydi."""
        if self._transport is not None:
            try:
                self._transport.kill()
            except Exception:
                pass
        self._engine = self._transport = self._cfg_key = None
        self._lock = asyncio.Lock()
        self.disabled = False

    async def _configure(self, cfg: dict):
        key = tuple(sorted(cfg.items()))
        if key != self._cfg_key:
            opts = self._engine.options
            await self._engine.configure({k: v for k, v in cfg.items() if k in opts})
            self._cfg_key = key

    async def _run(self, fn, timeout: float = CALL_TIMEOUT):
        """Dvigatel bilan ishlash. Xato bo'lsa jarayonni qayta ishga tushirib, bir marta qayta urinadi."""
        async with self._lock:
            for attempt in (1, 2):
                try:
                    await self._start()
                    return await asyncio.wait_for(fn(), timeout)
                except FileNotFoundError:
                    log.error("Stockfish topilmadi: %s. Zaxira dvigatel ishlatiladi.", self.path)
                    self.disabled = True
                    raise
                except Exception:
                    log.exception("Dvigatel xatosi (urinish %d)", attempt)
                    await self._kill()
                    if attempt == 2:
                        raise

    # ---- bot yurishi ----
    async def best_move(self, board: chess.Board, level: int) -> chess.Move:
        level = clamp_level(level)
        if not any(board.legal_moves):
            raise ValueError("yurish yo'q")
        if not self.disabled:
            cfg, secs = LEVELS[level]

            async def go():
                await self._configure(cfg)
                res = await self._engine.play(board, chess.engine.Limit(time=secs))
                return res.move
            try:
                move = await self._run(go)
                if move is not None and move in board.legal_moves:
                    return move
            except Exception:
                pass
        return await asyncio.to_thread(fallback.best_move, board.copy(), level)

    # ---- maslahat ----
    async def hint(self, board: chess.Board) -> dict:
        """Eng yaxshi yurish va baho (oq nuqtai nazaridan, santipiyoda)."""
        if not any(board.legal_moves):
            raise ValueError("yurish yo'q")
        if not self.disabled:
            cfg, secs = FULL

            async def go():
                await self._configure(cfg)
                info = await self._engine.analyse(board, chess.engine.Limit(time=secs))
                return info
            try:
                info = await self._run(go)
                pv = info.get("pv") or []
                if pv and pv[0] in board.legal_moves:
                    return {"move": pv[0].uci(), "san": board.san(pv[0]),
                            "cp": info["score"].white().score(mate_score=MATE_CP),
                            "mate": info["score"].white().mate()}
            except Exception:
                pass
        mv = await asyncio.to_thread(fallback.best_move, board.copy(), 3)
        return {"move": mv.uci(), "san": board.san(mv), "cp": None, "mate": None}

    # ---- o'yin tahlili ----
    async def analyze_game(self, moves: list[str], secs: float = 0.1, max_plies: int = 200) -> dict:
        """Har yurish uchun baho, xato turi va yaxshiroq yurish. Faqat Stockfish bilan."""
        if self.disabled:
            return {"available": False, "moves": [], "accuracy": {}}
        moves = moves[:max_plies]
        secs = max(0.04, min(secs, 8.0 / (len(moves) + 1)))   # uzun o'yinlarda ham tez tugasin
        board = chess.Board()
        positions = [board.copy()]
        for uci in moves:
            board.push_uci(uci)
            positions.append(board.copy())
        cfg, _ = FULL

        async def go():
            await self._configure(cfg)
            out = []
            for pos in positions:
                if pos.is_game_over():
                    out.append((pos, None))
                    continue
                info = await self._engine.analyse(pos, chess.engine.Limit(time=secs))
                out.append((pos, info))
            return out
        try:
            infos = await self._run(go, timeout=len(positions) * secs + 15)
        except Exception:
            return {"available": False, "moves": [], "accuracy": {}}

        evals = []
        for pos, info in infos:
            if info is None:
                if pos.is_checkmate():
                    evals.append(-MATE_CP if pos.turn == chess.WHITE else MATE_CP)
                else:
                    evals.append(0)
            else:
                evals.append(info["score"].white().score(mate_score=MATE_CP))
        result = []
        acc = {"w": [], "b": []}
        for i, uci in enumerate(moves):
            pos_before = positions[i]
            white = pos_before.turn == chess.WHITE
            b, a = max(-CLAMP_CP, min(CLAMP_CP, evals[i])), max(-CLAMP_CP, min(CLAMP_CP, evals[i + 1]))
            loss = max(0, (b - a) if white else (a - b))
            tag = classify(loss)
            wb = win_percent(b if white else -b)
            wa = win_percent(a if white else -a)
            acc["w" if white else "b"].append(max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * (wb - wa)) - 3.1669)))
            best_san = None
            info = infos[i][1]
            if tag != "ok" and info and info.get("pv"):
                bm = info["pv"][0]
                if bm.uci() != uci and bm in pos_before.legal_moves:
                    best_san = pos_before.san(bm)
            result.append({"ply": i + 1, "san": pos_before.san(chess.Move.from_uci(uci)),
                           "color": "w" if white else "b", "eval": evals[i + 1],
                           "loss": int(loss), "tag": tag, "best": best_san})
        accuracy = {c: (round(sum(v) / len(v), 1) if v else None) for c, v in acc.items()}
        return {"available": True, "moves": result, "accuracy": accuracy, "start_eval": evals[0]}


engine = Engine()      # bot yurishlari uchun
analyzer = Engine()    # maslahat va tahlil uchun (bot yurishlarini kechiktirmaydi)
