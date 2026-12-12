"""Sozlamalar: hammasi muhit o'zgaruvchilaridan o'qiladi (.env yoki server sozlamasi)."""
import os
from dataclasses import dataclass, field


def _int_list(value: str) -> list[int]:
    out = []
    for part in value.replace(";", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.append(int(part))
    return out


def normalize_db_url(url: str) -> str:
    """Bepul hostinglar beradigan postgres:// manzilini asyncpg shakliga o'tkazadi."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    url = url.strip()
    if not url:
        return "sqlite+aiosqlite:///./chess.db"
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    if url.startswith("postgresql+asyncpg://"):
        parts = urlsplit(url)
        query = []
        for k, v in parse_qsl(parts.query, keep_blank_values=True):
            if k == "channel_binding":      # asyncpg tanimaydi
                continue
            query.append(("ssl" if k == "sslmode" else k, v))   # asyncpg: sslmode emas, ssl
        url = urlunsplit(parts._replace(query=urlencode(query)))
    return url


@dataclass
class Settings:
    bot_token: str = ""
    webapp_url: str = ""
    bot_username: str = ""
    database_url: str = "sqlite+aiosqlite:///./chess.db"
    admin_ids: list[int] = field(default_factory=list)
    stockfish_path: str = "/usr/games/stockfish"
    webhook_secret: str = ""
    ai_api_key: str = ""
    ai_model: str = "gemini-2.0-flash"
    dev_mode: bool = False
    disable_bot: bool = False
    use_polling: bool = False
    keepalive: bool = True
    port: int = 8000
    init_data_max_age: int = 24 * 3600

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ.get
        return cls(
            bot_token=e("BOT_TOKEN", "").strip(),
            webapp_url=e("WEBAPP_URL", "").strip().rstrip("/"),
            bot_username=e("BOT_USERNAME", "").strip().lstrip("@"),
            database_url=normalize_db_url(e("DATABASE_URL", "")),
            admin_ids=_int_list(e("ADMIN_IDS", "")),
            stockfish_path=e("STOCKFISH_PATH", "/usr/games/stockfish").strip(),
            webhook_secret=e("WEBHOOK_SECRET", "").strip(),
            ai_api_key=e("AI_API_KEY", "").strip(),
            ai_model=e("AI_MODEL", "gemini-2.0-flash").strip(),
            dev_mode=e("DEV_MODE", "0").strip() in ("1", "true", "True"),
            disable_bot=e("DISABLE_BOT", "0").strip() in ("1", "true", "True"),
            use_polling=e("USE_POLLING", "0").strip() in ("1", "true", "True"),
            keepalive=e("KEEPALIVE", "1").strip() in ("1", "true", "True"),
            port=int(e("PORT", "8000") or 8000),
        )

    def problems(self) -> list[str]:
        """Ishga tushirishdan oldin tekshiruv: nima yetishmayapti."""
        out = []
        if not self.bot_token and not self.dev_mode:
            out.append("BOT_TOKEN kiritilmagan")
        if not self.webapp_url and not self.dev_mode:
            out.append("WEBAPP_URL kiritilmagan (HTTPS manzil)")
        elif self.webapp_url and not self.webapp_url.startswith("https://") and not self.dev_mode:
            out.append("WEBAPP_URL https:// bilan boshlanishi kerak")
        if not self.bot_username and not self.dev_mode:
            out.append("BOT_USERNAME kiritilmagan")
        if self.dev_mode is False and not self.webhook_secret:
            out.append("WEBHOOK_SECRET kiritilmagan")
        return out


settings = Settings.from_env()
