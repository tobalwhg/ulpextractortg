"""Seguridad, autorización y validación de roles."""
from enum import Enum
from typing import Optional

from telegram import Update

from database import db
from utils.logger import logger


class Role(str, Enum):
    """Jerarquía de roles del bot."""
    OWNER = "owner"
    ADMIN = "admin"
    USER = "user"

    @property
    def level(self) -> int:
        order = {Role.USER: 1, Role.ADMIN: 2, Role.OWNER: 3}
        return order[self]

    def can_manage(self, other: "Role") -> bool:
        return self.level > other.level


DEFAULT_TOKEN_COSTS: dict[str, int] = {
    "intelx": 1,
    "intelx_recursive": 1,
    "readfile": 1,
    "combo": 1,
    "phones": 1,
}


async def get_command_cost(command: str) -> int:
    """Lee el costo actual desde la base de datos (con fallback)."""
    try:
        return await db.get_cost(command)
    except Exception:
        return DEFAULT_TOKEN_COSTS.get(command, 1)


async def get_or_register_user(update: Update) -> dict:
    """Registra al usuario y devuelve su ficha."""
    user = update.effective_user
    if not user:
        raise ValueError("Update sin effective_user")

    existing = await db.get_user(user.id)
    if not existing:
        role = "owner" if user.id == _owner_id() else "user"
        tokens = 999_999 if role == "owner" else 10  # welcome bonus
        existing = await db.get_or_create_user(
            user_id=user.id,
            username=user.username or "",
            full_name=user.full_name or "",
            role=role,
            tokens=tokens,
        )
    else:
        existing = await db.get_or_create_user(
            user_id=user.id,
            username=user.username or "",
            full_name=user.full_name or "",
        )
    return existing


def _owner_id() -> int:
    from config import Config
    return Config.OWNER_USER_ID


def user_role(user: dict) -> Role:
    return Role(user.get("role", "user"))


async def is_authorized(update: Update) -> bool:
    """Cualquier usuario registrado puede usar el bot (con tokens)."""
    if not update.effective_user:
        return False
    user = await db.get_user(update.effective_user.id)
    if not user:
        return True
    return True


async def require_role(update: Update, min_role: Role) -> bool:
    """Verifica que el usuario tenga al menos el rol `min_role`."""
    user = await get_or_register_user(update)
    return user_role(user).level >= min_role.level


async def consume_tokens(user_id: int, action: str) -> Optional[dict]:
    """
    Descuenta tokens. Owners no consumen. Retorna info de balance
    o None si no hay saldo.
    """
    user = await db.get_user(user_id)
    if not user:
        return None
    if user["role"] == "owner":
        return {"balance": user["tokens"], "delta": 0, "free": True}

    cost = await get_command_cost(action)
    return await db.adjust_tokens(user_id, -cost, action=action)


def sanitize_for_telegram(text: str) -> str:
    """Escapa caracteres problemáticos para MarkdownV2."""
    import re
    escape_chars = r"_*[]()~`>#+-=|{}.!"
    return re.sub(f"([{re.escape(escape_chars)}])", r"\\\1", text)


def mask_password(password: str, visible: int = 2) -> str:
    if len(password) <= visible:
        return "*" * len(password)
    return "*" * (len(password) - visible) + password[-visible:]
