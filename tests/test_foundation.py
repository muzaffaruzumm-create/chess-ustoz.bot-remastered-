import time

import pytest

from app import db
from app.auth import AuthError, make_init_data, validate_init_data
from app.config import normalize_db_url

TOKEN = "123456:TEST_TOKEN_FOR_TESTS"
USER = {"id": 777, "first_name": "Ali", "username": "ali", "language_code": "uz"}


def test_db_url_postgres_variants():
    assert normalize_db_url("") == "sqlite+aiosqlite:///./chess.db"
    assert normalize_db_url("postgres://u:p@h/d") == "postgresql+asyncpg://u:p@h/d"
    assert normalize_db_url("postgresql://u:p@h/d?sslmode=require&channel_binding=require") \
        == "postgresql+asyncpg://u:p@h/d?ssl=require"
    assert normalize_db_url("sqlite+aiosqlite:///x.db") == "sqlite+aiosqlite:///x.db"


def test_auth_ok():
    data = make_init_data(USER, TOKEN, start_param="join_abc")
    u = validate_init_data(data, TOKEN)
    assert u["id"] == 777 and u["start_param"] == "join_abc"


def test_auth_tampered_and_wrong_token():
    data = make_init_data(USER, TOKEN)
    with pytest.raises(AuthError):
        validate_init_data(data.replace("Ali", "Vali"), TOKEN)
    with pytest.raises(AuthError):
        validate_init_data(data, "999:OTHER")
    with pytest.raises(AuthError):
        validate_init_data("", TOKEN)
    with pytest.raises(AuthError):
        validate_init_data("garbage", TOKEN)


def test_auth_expired():
    old = make_init_data(USER, TOKEN, auth_date=int(time.time()) - 10 * 3600)
    with pytest.raises(AuthError):
        validate_init_data(old, TOKEN, max_age=3600)
    assert validate_init_data(old, TOKEN, max_age=24 * 3600)["id"] == 777


async def test_user_upsert_and_top(tmp_path):
    db.init_engine(f"sqlite+aiosqlite:///{tmp_path}/t.db")
    await db.create_tables()
    u = await db.upsert_user(USER)
    assert u.rating == db.START_RATING and u.lang == "uz"
    u2 = await db.upsert_user({**USER, "first_name": "Aliyev", "language_code": "ru"})
    assert u2.first_name == "Aliyev" and u2.lang == "uz"  # til qayta yozilmaydi
    assert await db.top_users() == []  # o'yin o'ynamaganlar jadvalga kirmaydi
    await db.dispose()
