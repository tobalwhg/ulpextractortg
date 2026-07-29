"""Capa de persistencia con SQLite asíncrono."""
import aiosqlite
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from config import Config
from utils.logger import logger


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id      INTEGER PRIMARY KEY,
    username     TEXT,
    full_name    TEXT,
    role         TEXT NOT NULL DEFAULT 'user',
    tokens       INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen    TEXT
);

CREATE TABLE IF NOT EXISTS transactions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    action       TEXT NOT NULL,
    tokens_delta INTEGER NOT NULL,
    balance      INTEGER NOT NULL,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS search_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    command      TEXT NOT NULL,
    query        TEXT,
    results      INTEGER,
    tokens_used  INTEGER NOT NULL,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS command_costs (
    command     TEXT PRIMARY KEY,
    tokens      INTEGER NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_by  INTEGER
);

CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_log_user ON search_log(user_id);
"""


class Database:
    """Wrapper de SQLite con operaciones async."""

    DEFAULT_COSTS: dict[str, int] = {
        "intelx": 1,
        "intelx_recursive": 1,
        "readfile": 1,
        "combo": 1,
        "phones": 1,
    }

    def __init__(self, path: str | None = None) -> None:
        self.path = path or Config.DATABASE_PATH

    @asynccontextmanager
    async def _conn(self) -> AsyncIterator[aiosqlite.Connection]:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("PRAGMA foreign_keys = ON")
            await db.commit()
            yield db

    async def init(self) -> None:
        """Crea las tablas si no existen."""
        async with self._conn() as db:
            await db.executescript(SCHEMA)
        await self.init_default_costs()
        logger.info("Base de datos inicializada en %s", self.path)

    async def init_default_costs(self) -> None:
        """Carga costos por defecto si la tabla está vacía."""
        async with self._conn() as db:
            cur = await db.execute("SELECT COUNT(*) FROM command_costs")
            row = await cur.fetchone()
            if row[0] == 0:
                await db.executemany(
                    "INSERT INTO command_costs (command, tokens) VALUES (?, ?)",
                    list(self.DEFAULT_COSTS.items()),
                )
                await db.commit()
                logger.info("Costos por defecto cargados")

    async def get_all_costs(self) -> dict[str, int]:
        async with self._conn() as db:
            cur = await db.execute(
                "SELECT command, tokens FROM command_costs ORDER BY command"
            )
            return {row[0]: row[1] for row in await cur.fetchall()}

    async def get_cost(self, command: str) -> int:
        async with self._conn() as db:
            cur = await db.execute(
                "SELECT tokens FROM command_costs WHERE command = ?", (command,),
            )
            row = await cur.fetchone()
            return row[0] if row else self.DEFAULT_COSTS.get(command, 1)

    async def set_cost(self, command: str, tokens: int, updated_by: int) -> bool:
        async with self._conn() as db:
            cur = await db.execute(
                "INSERT INTO command_costs (command, tokens, updated_by) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(command) DO UPDATE SET "
                "tokens = excluded.tokens, "
                "updated_at = datetime('now'), "
                "updated_by = excluded.updated_by",
                (command, tokens, updated_by),
            )
            await db.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------

    async def get_or_create_user(
        self, user_id: int, username: str = "", full_name: str = "",
        role: str = "user", tokens: int = 0,
    ) -> dict:
        """Devuelve el usuario; lo crea si no existe."""
        async with self._conn() as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,),
            )
            row = await cur.fetchone()
            if row:
                await db.execute(
                    "UPDATE users SET last_seen = datetime('now'), "
                    "username = COALESCE(NULLIF(?, ''), username), "
                    "full_name = COALESCE(NULLIF(?, ''), full_name) "
                    "WHERE user_id = ?",
                    (username, full_name, user_id),
                )
                await db.commit()
                return dict(row)

            await db.execute(
                "INSERT INTO users (user_id, username, full_name, role, tokens) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, username, full_name, role, tokens),
            )
            await db.commit()
            await db.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,),
            )
            return dict(await db.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,),
            ).fetchone())

    async def get_user(self, user_id: int) -> Optional[dict]:
        async with self._conn() as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,),
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def list_users(self, role: Optional[str] = None) -> list[dict]:
        async with self._conn() as db:
            db.row_factory = aiosqlite.Row
            if role:
                cur = await db.execute(
                    "SELECT * FROM users WHERE role = ? ORDER BY created_at",
                    (role,),
                )
            else:
                cur = await db.execute("SELECT * FROM users ORDER BY created_at")
            return [dict(r) for r in await cur.fetchall()]

    async def set_role(self, user_id: int, role: str) -> bool:
        async with self._conn() as db:
            cur = await db.execute(
                "UPDATE users SET role = ? WHERE user_id = ?", (role, user_id),
            )
            await db.commit()
            return cur.rowcount > 0

    async def set_tokens(self, user_id: int, tokens: int) -> bool:
        async with self._conn() as db:
            cur = await db.execute(
                "UPDATE users SET tokens = ? WHERE user_id = ?",
                (tokens, user_id),
            )
            await db.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Tokens / transacciones
    # ------------------------------------------------------------------

    async def adjust_tokens(
        self, user_id: int, delta: int, action: str,
    ) -> Optional[dict]:
        """Ajusta tokens atómicamente. Retorna {balance} o None si no hay saldo."""
        async with self._conn() as db:
            db.row_factory = aiosqlite.Row
            await db.execute("BEGIN")
            try:
                cur = await db.execute(
                    "SELECT tokens FROM users WHERE user_id = ?", (user_id,),
                )
                row = await cur.fetchone()
                if not row:
                    await db.execute("ROLLBACK")
                    return None

                current = row["tokens"]
                new_balance = current + delta
                if new_balance < 0:
                    await db.execute("ROLLBACK")
                    return None

                await db.execute(
                    "UPDATE users SET tokens = ? WHERE user_id = ?",
                    (new_balance, user_id),
                )
                await db.execute(
                    "INSERT INTO transactions "
                    "(user_id, action, tokens_delta, balance) "
                    "VALUES (?, ?, ?, ?)",
                    (user_id, action, delta, new_balance),
                )
                await db.commit()
                return {"balance": new_balance, "delta": delta}
            except Exception:
                await db.execute("ROLLBACK")
                raise

    # ------------------------------------------------------------------
    # Search log
    # ------------------------------------------------------------------

    async def log_search(
        self, user_id: int, command: str, query: str,
        results: int, tokens_used: int,
    ) -> None:
        async with self._conn() as db:
            await db.execute(
                "INSERT INTO search_log "
                "(user_id, command, query, results, tokens_used) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, command, query, results, tokens_used),
            )
            await db.commit()

    async def user_stats(self, user_id: int) -> dict:
        async with self._conn() as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT COUNT(*) AS total, "
                "COALESCE(SUM(tokens_used), 0) AS spent "
                "FROM search_log WHERE user_id = ?",
                (user_id,),
            )
            return dict(await cur.fetchone())


db = Database()
