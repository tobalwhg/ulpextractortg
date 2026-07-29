"""
Constructores de teclados inline — versión modernizada.
"""
from __future__ import annotations

from typing import Optional

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from bot.design import THEME


def _row(*buttons: InlineKeyboardButton) -> list[InlineKeyboardButton]:
    return list(buttons)


def main_menu_keyboard(is_admin: bool = False) -> InlineKeyboardMarkup:
    cost_intelx = _cost_badge("intelx")
    cost_combo = _cost_badge("combo")
    cost_phones = _cost_badge("phones")

    rows: list[list[InlineKeyboardButton]] = [
        _row(
            InlineKeyboardButton(
                f"{THEME['ulp']} Extraer ULP", callback_data="m:extract",
            ),
            InlineKeyboardButton(
                f"{THEME['search']} Buscar URLs", callback_data="m:search",
            ),
        ),
        [
            InlineKeyboardButton(
                f"{THEME['intelx']}  Intelligence X  •  {cost_intelx}",
                callback_data="m:intelx",
            ),
        ],
        _row(
            InlineKeyboardButton(
                f"{THEME['combo']} Combolist  {cost_combo}",
                callback_data="m:combo",
            ),
            InlineKeyboardButton(
                f"{THEME['phones']} Phones  {cost_phones}",
                callback_data="m:phones",
            ),
        ),
        _row(
            InlineKeyboardButton(
                f"{THEME['account']} Mi cuenta", callback_data="m:account",
            ),
            InlineKeyboardButton(
                f"{THEME['help']} Ayuda", callback_data="m:help",
            ),
        ),
    ]

    if is_admin:
        rows.append([
            InlineKeyboardButton(
                f"{THEME['admin']}  Panel Admin  {THEME['shield']}",
                callback_data="m:admin",
            ),
        ])

    rows.append([
        InlineKeyboardButton(
            f"{THEME['close']} Cerrar", callback_data="m:close",
        ),
    ])

    return InlineKeyboardMarkup(rows)


def intelx_keyboard() -> InlineKeyboardMarkup:
    cost = _cost_badge("intelx")
    cost_rec = _cost_badge("intelx_recursive")
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📧 Email", callback_data="ix:email"),
            InlineKeyboardButton("🌐 Dominio", callback_data="ix:domain"),
        ],
        [
            InlineKeyboardButton("🔗 URL", callback_data="ix:url"),
            InlineKeyboardButton("🖥️ IPv4 / CIDR", callback_data="ix:ipv4"),
        ],
        [
            InlineKeyboardButton("📞 Teléfono", callback_data="ix:phone"),
            InlineKeyboardButton("💰 Bitcoin", callback_data="ix:bitcoin"),
        ],
        [
            InlineKeyboardButton(
                f"🪣 Buckets  {THEME['tag']}", callback_data="ix:buckets",
            ),
        ],
        [
            InlineKeyboardButton(
                f"🔁 Recursiva  {cost_rec}", callback_data="ix:recursive",
            ),
        ],
        [
            InlineKeyboardButton(
                f"{THEME['back']} Volver  {cost}", callback_data="m:main",
            ),
        ],
    ])


def buckets_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💧 Leaks", callback_data="bk:leaks"),
            InlineKeyboardButton("🕸️ Darknet", callback_data="bk:darknet"),
        ],
        [
            InlineKeyboardButton("📋 Pastes", callback_data="bk:pastes"),
            InlineKeyboardButton("📜 Logs", callback_data="bk:logs"),
        ],
        [
            InlineKeyboardButton("💬 Forum", callback_data="bk:forum"),
            InlineKeyboardButton("🌍 Todos", callback_data="bk:all"),
        ],
        [
            InlineKeyboardButton(
                f"{THEME['back']} Volver", callback_data="m:intelx",
            ),
        ],
    ])


def admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                f"{THEME['account']} Usuarios", callback_data="ad:list",
            ),
            InlineKeyboardButton(
                f"{THEME['chart']} Stats", callback_data="ad:stats",
            ),
        ],
        [
            InlineKeyboardButton(
                f"{THEME['plus']} Agregar tokens", callback_data="ad:add",
            ),
            InlineKeyboardButton(
                f"{THEME['minus']} Quitar tokens", callback_data="ad:sub",
            ),
        ],
        [
            InlineKeyboardButton(
                f"{THEME['key']} Crear admin", callback_data="ad:promote",
            ),
            InlineKeyboardButton(
                f"{THEME['lock']} Revocar admin", callback_data="ad:demote",
            ),
        ],
        [
            InlineKeyboardButton(
                f"{THEME['money']}  Configurar costos",
                callback_data="ad:costs",
            ),
        ],
        [
            InlineKeyboardButton(
                f"{THEME['back']} Volver", callback_data="m:main",
            ),
        ],
    ])


def cost_config_keyboard(costs: dict[str, int]) -> InlineKeyboardMarkup:
    command_labels = {
        "intelx": (f"{THEME['intelx']} IntelX", "🌐"),
        "intelx_recursive": (f"{THEME['bolt']} IntelX recursiva", "🔁"),
        "readfile": (f"{THEME['package']} Read file", "📄"),
        "combo": (f"{THEME['combo']} Combolist", "📥"),
        "phones": (f"{THEME['phones']} Phones", "📞"),
    }

    rows: list[list[InlineKeyboardButton]] = []
    for cmd, cost in costs.items():
        label, emoji = command_labels.get(cmd, (cmd, ""))
        rows.append([
            InlineKeyboardButton(
                f"{emoji} {label}", callback_data="cost:noop",
            ),
            InlineKeyboardButton(
                THEME["minus"], callback_data=f"cost:dec:{cmd}",
            ),
            InlineKeyboardButton(
                f"⟁ {cost} ⟁", callback_data="cost:noop",
            ),
            InlineKeyboardButton(
                THEME["plus"], callback_data=f"cost:inc:{cmd}",
            ),
            InlineKeyboardButton(
                THEME["edit"], callback_data=f"cost:set:{cmd}",
            ),
        ])

    rows.append([
        InlineKeyboardButton(
            f"🔄 Refrescar", callback_data="ad:costs",
        ),
    ])
    rows.append([
        InlineKeyboardButton(
            f"{THEME['back']} Volver al panel", callback_data="m:admin",
        ),
    ])
    return InlineKeyboardMarkup(rows)


def back_to_menu_keyboard(
    text: str = "🏠 Menú principal",
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(text, callback_data="m:main")]]
    )


def confirm_keyboard(
    yes_callback: str, no_callback: str = "m:main",
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                f"✅ Confirmar", callback_data=yes_callback,
            ),
            InlineKeyboardButton(
                f"❌ Cancelar", callback_data=no_callback,
            ),
        ],
    ])


def _cost_badge(command: str) -> str:
    try:
        from database import db
        cost = _COST_CACHE.get(command)
        if cost is None:
            import asyncio
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    cost = _COST_CACHE.get(command, 1)
                else:
                    cost = loop.run_until_complete(db.get_cost(command))
                    _COST_CACHE[command] = cost
            except Exception:
                cost = 1
    except Exception:
        cost = 1

    if cost == 0:
        return f"·{THEME['sparkle']}GRATIS"
    return f"·💎{cost}"


_COST_CACHE: dict[str, int] = {
    "intelx": 1,
    "intelx_recursive": 1,
    "readfile": 1,
    "combo": 1,
    "phones": 1,
}


def invalidate_cost_cache() -> None:
    _COST_CACHE.clear()
