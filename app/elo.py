"""Elo reyting hisobi."""

MIN_RATING = 100


def expected(ra: int, rb: int) -> float:
    return 1.0 / (1.0 + 10 ** ((rb - ra) / 400.0))


def k_factor(games: int, rating: int) -> int:
    if games < 30:
        return 40          # yangi o'yinchi: reyting tez moslashadi
    if rating >= 2400:
        return 10
    return 20


def delta(ra: int, rb: int, score_a: float, games_a: int) -> int:
    """A o'yinchining reyting o'zgarishi. score_a: 1 g'alaba, 0.5 durang, 0 mag'lubiyat."""
    d = round(k_factor(games_a, ra) * (score_a - expected(ra, rb)))
    return max(d, MIN_RATING - ra)   # reyting 100 dan pasaymaydi
