import os
import time

import pytest
from fastapi.testclient import TestClient

from app import db, ratelimit
from app.auth import make_init_data
from app.config import settings
from app.service import svc

TOKEN = os.environ["BOT_TOKEN"]


def tma(uid, name="User", lang="uz"):
    return make_init_data({"id": uid, "first_name": name, "language_code": lang}, TOKEN)


def H(uid, name=None):
    return {"Authorization": "tma " + tma(uid, name or f"U{uid}")}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/api.db")
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{tmp_path}/api.db")
    monkeypatch.setattr(settings, "bot_username", "testbot")
    monkeypatch.setattr(settings, "admin_ids", [1])
    ratelimit.reset()
    svc.live.clear(); svc.queue.clear(); svc.matched.clear(); svc.analysis_cache.clear()
    from app.main import app
    with TestClient(app) as c:
        yield c


def test_auth_required_and_bad_signature(client):
    assert client.post("/api/auth").status_code == 401
    bad = {"Authorization": "tma " + tma(5).replace("hash=", "hash=0")}
    assert client.post("/api/auth", headers=bad).status_code == 401
    r = client.post("/api/auth", headers=H(5, "Ali"))
    assert r.status_code == 200 and r.json()["user"]["name"] == "Ali" and r.json()["user"]["rating"] == 1200


def test_health_and_config(client):
    assert client.get("/health").json() == {"ok": True}
    assert client.get("/api/config").json()["time_presets"] == [0, 180, 300, 600, 1800]


def test_bot_game_over_websocket(client):
    r = client.post("/api/game/bot", headers=H(10), json={"level": 1, "color": "w", "seconds": 0})
    gid = r.json()["game_id"]
    with client.websocket_connect("/api/ws") as ws:
        ws.send_json({"type": "auth", "init_data": tma(10, "U10")})
        assert ws.receive_json()["type"] == "auth_ok"
        ws.send_json({"type": "join", "game_id": gid})
        st = ws.receive_json()["game"]
        assert st["you"] == "w" and st["turn"] == "w" and "e2" in st["legal"] and st["black"]["bot"]
        ws.send_json({"type": "move", "uci": "e2e5"})              # noqonuniy yurish
        err = ws.receive_json()
        assert err["type"] == "error" and err["code"] == "illegal_move"
        assert ws.receive_json()["type"] == "state"                # mijozga to'g'ri holat qaytariladi
        ws.send_json({"type": "move", "uci": "e2e4"})
        deadline = time.time() + 10
        got_bot_reply = False
        while time.time() < deadline and not got_bot_reply:
            m = ws.receive_json()
            if m["type"] == "state" and len(m["game"]["moves"]) == 2:
                got_bot_reply = True
                assert m["game"]["turn"] == "w" and m["game"]["moves"][0] == "e2e4"
        assert got_bot_reply, "bot javob yurmadi"


def test_friend_flow_and_rating(client):
    g = client.post("/api/game/friend", headers=H(20, "Ali"), json={"color": "w", "seconds": 300}).json()
    assert g["link"].endswith("start=join_" + g["code"])
    # yaratuvchi o'zi qo'shilolmaydi
    r = client.post("/api/game/join", headers=H(20), json={"code": g["code"]})
    assert r.status_code == 400 and r.json()["error"] == "own_game"
    assert client.post("/api/game/join", headers=H(21, "Vali"), json={"code": "nonexist"}).status_code == 404
    assert client.post("/api/game/join", headers=H(21, "Vali"), json={"code": g["code"]}).json()["game_id"] == g["game_id"]
    # uchinchi kishi qo'shilolmaydi
    r = client.post("/api/game/join", headers=H(22), json={"code": g["code"]})
    assert r.status_code == 409 and r.json()["error"] == "invite_used"
    # begona o'yinni ko'ra olmaydi
    assert client.get(f"/api/game/{g['game_id']}", headers=H(22)).status_code == 403
    with client.websocket_connect("/api/ws") as w1, client.websocket_connect("/api/ws") as w2:
        for ws, uid in ((w1, 20), (w2, 21)):
            ws.send_json({"type": "auth", "init_data": tma(uid, f"U{uid}")}); ws.receive_json()
            ws.send_json({"type": "join", "game_id": g["game_id"]})
        s1, s2 = w1.receive_json()["game"], w2.receive_json()["game"]
        assert s1["you"] == "w" and s2["you"] == "b" and s1["rated"]
        assert s2["legal"] == {}                                    # qora navbati emas
        for uci, ws, other in [("f2f3", w1, w2), ("e7e5", w2, w1), ("g2g4", w1, w2), ("d8h4", w2, w1)]:
            ws.send_json({"type": "move", "uci": uci})
            ws.receive_json(); other.receive_json()
    s = client.get(f"/api/game/{g['game_id']}", headers=H(20)).json()
    assert s["status"] == "finished" and s["result"] == "0-1" and s["reason"] == "mate"
    assert s["deltas"] == {"w": -20, "b": 20}
    me20 = client.post("/api/auth", headers=H(20)).json()["user"]
    me21 = client.post("/api/auth", headers=H(21)).json()["user"]
    assert me20["rating"] == 1180 and me21["rating"] == 1220 and me21["wins"] == 1 and me20["losses"] == 1
    top = client.get("/api/top", headers=H(20)).json()
    assert [t["name"] for t in top["top"]] == ["U21", "U20"] and top["my_rank"] == 2
    hist = client.get("/api/history", headers=H(21)).json()["games"]
    assert hist[0]["result"] == "0-1" and hist[0]["delta"] == 20 and hist[0]["opponent"] == "U20"
    assert client.post(f"/api/game/{g['game_id']}/hint", headers=H(20)).status_code == 403  # odamga qarshi maslahat yo'q


def test_random_matchmaking(client):
    r1 = client.post("/api/random", headers=H(30), json={"seconds": 180}).json()
    assert r1 == {"queued": True}
    assert client.get("/api/random/status", headers=H(30)).json() == {"queued": True}
    r2 = client.post("/api/random", headers=H(31), json={"seconds": 180}).json()
    gid = r2["game_id"]
    assert client.get("/api/random/status", headers=H(30)).json() == {"game_id": gid}
    assert client.get("/api/random/status", headers=H(30)).json() == {"queued": False}
    # boshqa vaqt turidagi navbat aralashmaydi
    assert client.post("/api/random", headers=H(32), json={"seconds": 600}).json() == {"queued": True}
    assert client.delete("/api/random", headers=H(32)).json() == {"ok": True}
    assert client.get("/api/random/status", headers=H(32)).json() == {"queued": False}
    s = client.get(f"/api/game/{gid}", headers=H(30)).json()
    assert s["mode"] == "random" and s["status"] == "active" and s["rated"]


def test_validation(client):
    assert client.post("/api/game/bot", headers=H(40), json={"level": 7}).status_code == 422
    assert client.post("/api/game/bot", headers=H(40), json={"seconds": 77}).json()["error"] == "bad_time"
    assert client.post("/api/game/friend", headers=H(40), json={"seconds": 99}).json()["error"] == "bad_time"
    assert client.post("/api/lang", headers=H(40), json={"lang": "en"}).status_code == 422
    assert client.post("/api/lang", headers=H(40), json={"lang": "ru"}).status_code == 200


def test_cancel_waiting_and_limit(client):
    ids = [client.post("/api/game/friend", headers=H(50), json={}).json() for _ in range(5)]
    r = client.post("/api/game/friend", headers=H(50), json={})
    assert r.status_code == 429 and r.json()["error"] == "too_many_games"
    assert client.post(f"/api/game/{ids[0]['game_id']}/cancel", headers=H(50)).status_code == 200
    assert client.post("/api/game/friend", headers=H(50), json={}).status_code == 200
    r = client.post("/api/game/join", headers=H(51), json={"code": ids[0]["code"]})
    assert r.status_code == 409


def test_admin_access(client):
    client.post("/api/auth", headers=H(60))
    assert client.get("/api/admin/stats", headers=H(60)).status_code == 403
    st = client.get("/api/admin/stats", headers=H(1)).json()
    assert st["users"] >= 1 and "engine" in st
    assert client.post("/api/admin/ban", headers=H(1), json={"user_id": 60}).status_code == 200
    r = client.post("/api/auth", headers=H(60))
    assert r.status_code == 403 and r.json()["error"] == "banned"
    assert client.post("/api/admin/ban", headers=H(1), json={"user_id": 60, "banned": False}).status_code == 200
    assert client.post("/api/auth", headers=H(60)).status_code == 200


def test_ws_rejects_bad_auth(client):
    with client.websocket_connect("/api/ws") as ws:
        ws.send_json({"type": "auth", "init_data": "garbage"})
        assert ws.receive_json()["code"] == "unauthorized"
    with client.websocket_connect("/api/ws") as ws:
        ws.send_json({"type": "join", "game_id": 1})
        with pytest.raises(Exception):
            ws.receive_json()


def test_webhook_secret(client):
    # bot o'chirilgan: webhook har doim 403
    assert client.post("/webhook/testsecret", json={}).status_code == 403
