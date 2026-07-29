"""Configuración central del bot."""
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Carga y valida la configuración desde variables de entorno."""

    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    MAX_MESSAGE_LENGTH: int = int(os.getenv("MAX_MESSAGE_LENGTH", "4096"))

    INTELX_API_KEY: str = os.getenv("INTELX_API_KEY", "")
    INTELX_BASE_URL: str = os.getenv("INTELX_BASE_URL", "https://2.intelx.io")
    INTELX_TIMEOUT: float = float(os.getenv("INTELX_TIMEOUT", "30"))

    OWNER_USER_ID: int = int(os.getenv("OWNER_USER_ID", "0"))
    DATABASE_PATH: str = os.getenv("DATABASE_PATH", "bot_data.db")

    @classmethod
    def validate(cls) -> None:
        """Valida que la configuración crítica esté presente."""
        if not cls.TELEGRAM_BOT_TOKEN:
            raise ValueError("TELEGRAM_BOT_TOKEN no está configurado en .env")
        if not cls.OWNER_USER_ID:
            raise ValueError("OWNER_USER_ID no está configurado en .env")
