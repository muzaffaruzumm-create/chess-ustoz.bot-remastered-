"""Ilova kirish nuqtasi: uvicorn app.main:app"""
import asyncio
import hmac
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import api, bot as botmod, db
from .config import settings
from .engine import analyzer, engine
from .service import ServiceError, svc

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")
WEBAPP_DIR = Path(__file__).resolve().parent.parent / "webapp"


async def _init_db():
    """Bepul bazalar uyqudan ancha kech uyg'onishi mumkin, shuning uchun bir necha marta urinamiz."""
    last = None
    for i in range(6):
        try:
            db.init_engine()
            await db.create_tables()
            return
        except Exception as e:
            last = e
            log.warning("Bazaga ulanib bo'lmadi (urinish %d/6): %s", i + 1, e)
            await asyncio.sleep(3 * (i + 1))
    raise RuntimeError(f"Bazaga ulanib bo'lmadi: {last}")


async def _cleanup_loop():
    while True:
        await asyncio.sleep(3600)
        try:
            await svc.cleanup()
        except Exception:
            log.exception("Tozalash xatosi")


async def _keepalive_loop():
    """Bepul server 15 daqiqa so'rovsiz qolsa uxlaydi: har 10 daqiqada o'ziga so'rov yuboramiz."""
    async with httpx.AsyncClient(timeout=20) as client:
        while True:
            await asyncio.sleep(600)
            try:
                await client.get(settings.webapp_url + "/health")
            except Exception:
                log.warning("Keepalive so'rovi bajarilmadi")


@asynccontextmanager
async def lifespan(app: FastAPI):
    problems = settings.problems()
    if problems and not settings.dev_mode and not settings.disable_bot:
        raise RuntimeError("Sozlamalar to'liq emas: " + "; ".join(problems))
    await _init_db()
    botmod.create_bot()
    await botmod.setup_bot()
    await svc.resume_all()
    tasks = [asyncio.create_task(_cleanup_loop())]
    if settings.keepalive and settings.webapp_url.startswith("https://") and not settings.dev_mode:
        tasks.append(asyncio.create_task(_keepalive_loop()))
    log.info("Ishga tushdi. Dvigatel: %s", settings.stockfish_path)
    yield
    for t in tasks:
        t.cancel()
    await svc.shutdown()
    await engine.close()
    await analyzer.close()
    await botmod.shutdown_bot()
    await db.dispose()


app = FastAPI(title="chess ustoz.bot", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(api.router)


@app.exception_handler(ServiceError)
async def service_error(request: Request, exc: ServiceError):
    return JSONResponse({"error": exc.code, **exc.extra}, status_code=exc.status)


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/webhook/{secret}")
async def webhook(secret: str, request: Request):
    from aiogram.types import Update
    b = botmod.bot
    token = request.headers.get("x-telegram-bot-api-secret-token", "")
    if b is None or not settings.webhook_secret \
            or not hmac.compare_digest(secret, settings.webhook_secret) \
            or not hmac.compare_digest(token, settings.webhook_secret):
        raise HTTPException(403)
    update = Update.model_validate(await request.json(), context={"bot": b})
    await botmod.dp.feed_update(b, update)
    return {"ok": True}


@app.middleware("http")
async def no_stale_cache(request: Request, call_next):
    resp = await call_next(request)
    if not request.url.path.startswith("/api"):
        resp.headers["Cache-Control"] = "no-cache"      # Telegram eski faylni ushlab qolmasin
    return resp


if WEBAPP_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(WEBAPP_DIR), html=True), name="webapp")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port)
