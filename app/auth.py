"""Telegram Mini App initData tekshiruvi (HMAC-SHA256, rasmiy usul)."""
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


class AuthError(Exception):
    pass


def validate_init_data(init_data: str, bot_token: str, max_age: int = 24 * 3600,
                       now: float | None = None) -> dict:
    """Haqiqiy bo'lsa foydalanuvchi ma'lumotini (dict) qaytaradi, aks holda AuthError."""
    if not init_data or not bot_token:
        raise AuthError("initData yo'q")
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise AuthError("initData noto'g'ri")
    data = dict(pairs)
    got_hash = data.pop("hash", None)
    if not got_hash:
        raise AuthError("hash yo'q")
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    want = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want, got_hash):
        raise AuthError("imzo noto'g'ri")
    try:
        auth_date = int(data.get("auth_date", "0"))
    except ValueError:
        raise AuthError("auth_date noto'g'ri")
    if (now if now is not None else time.time()) - auth_date > max_age:
        raise AuthError("sessiya eskirgan, ilovani qayta oching")
    try:
        user = json.loads(data.get("user", ""))
    except (ValueError, TypeError):
        raise AuthError("foydalanuvchi ma'lumoti yo'q")
    if not isinstance(user, dict) or not isinstance(user.get("id"), int):
        raise AuthError("foydalanuvchi ID yo'q")
    user["start_param"] = data.get("start_param", "")
    return user


def make_init_data(user: dict, bot_token: str, auth_date: int | None = None,
                   start_param: str = "") -> str:
    """Faqat sinov uchun: Telegram yasaydigan initData'ni o'zimiz yasaymiz."""
    from urllib.parse import urlencode
    data = {"auth_date": str(auth_date if auth_date is not None else int(time.time())),
            "user": json.dumps(user, separators=(",", ":"), ensure_ascii=False)}
    if start_param:
        data["start_param"] = start_param
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    data["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(data)
