"""Oddiy tezlik cheklovi (xotirada): bir foydalanuvchi bir amalni juda tez-tez bajarolmasin."""
import time
from collections import defaultdict, deque

_hits: dict[tuple, deque] = defaultdict(deque)


def allowed(user_id: int, action: str, limit: int, per_seconds: float) -> bool:
    now = time.monotonic()
    q = _hits[(user_id, action)]
    while q and now - q[0] > per_seconds:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(now)
    return True


def reset():
    _hits.clear()
