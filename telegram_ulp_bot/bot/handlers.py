"""Handlers del bot — versión modernizada con roles, tokens y diseño."""
import asyncio
from io import BytesIO
from urllib.parse import urlparse

from telegram import Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import ContextTypes

from bot.extractors import (
    combolist_to_txt,
    extract_phones,
    fetch_combolist_from_url,
    parse_combolist,
    phones_to_txt,
    split_text_into_chunks,
)
from bot.formatter import format_credentials_table, format_summary
from bot.intelx import BUCKET_PRESETS, IntelxClient, results_to_txt
from bot.keyboards import (
    admin_keyboard,
    back_to_menu_keyboard,
    buckets_keyboard,
    cost_config_keyboard,
    intelx_keyboard,
    invalidate_cost_cache,
    main_menu_keyboard,
)
from bot.parser import extract_from_text
from bot.url_search import extract_urls
from bot.design import (
    THEME,
    banner,
    bulleted,
    card,
    footer,
    highlight,
    kv,
    role_badge,
    status_line,
    toast_ok,
    token_meter,
)
from config import Config
from database import db
from utils.logger import logger
from utils.security import (
    Role,
    consume_tokens,
    get_or_register_user,
    require_role,
    sanitize_for_telegram,
    user_role,
)

MAX_TELEGRAM_FILE_BYTES = 10 * 1024 * 1024  # 10 MB por chunk

_state: dict[int, dict] = {}
_url_cache: dict[int, dict] = {}
_intelx_buckets: dict[int, list[str]] = {}


def _set_state(chat_id: int, key: str, value) -> None:
    _state.setdefault(chat_id, {})[key] = value


def _get_state(chat_id: int, key: str, default=None):
    return _state.get(chat_id, {}).get(key, default)


def _pop_state(chat_id: int, key: str):
    return _state.get(chat_id, {}).pop(key, None)


async def _send_txt_chunks(
    update, context, text: str, base_name: str,
    caption: str = "",
) -> None:
    chunks = split_text_into_chunks(text, max_chunk_bytes=MAX_TELEGRAM_FILE_BYTES)
    total = len(chunks)
    chat_id = update.effective_chat.id

    if total == 1:
        bio = BytesIO(chunks[0].encode("utf-8"))
        bio.name = f"{base_name}.txt"
        await context.bot.send_document(
            chat_id=chat_id, document=bio, filename=bio.name,
            caption=caption[:1024], parse_mode=ParseMode.MARKDOWN_V2,
        )
        return

    if caption:
        await update.message.reply_text(
            f"📦 *{total} partes* (≤10 MB c/u)\n\n"
            f"{sanitize_for_telegram(caption)}",
            parse_mode=ParseMode.MARKDOWN_V2,
        )

    width = len(str(total))
    for idx, chunk in enumerate(chunks, start=1):
        await context.bot.send_chat_action(
            chat_id=chat_id, action=ChatAction.UPLOAD_DOCUMENT,
        )
        bio = BytesIO(chunk.encode("utf-8"))
        bio.name = f"{base_name}_parte_{idx:0{width}d}_de_{total}.txt"
        part_caption = f"Parte {idx}/{total} — {base_name}"
        if idx == 1 and caption:
            part_caption = f"{caption}\n\n{part_caption}"
        await context.bot.send_document(
            chat_id=chat_id, document=bio, filename=bio.name,
            caption=part_caption[:1024], parse_mode=ParseMode.MARKDOWN_V2,
        )
        await asyncio.sleep(0.3)


def _url_safe(url: str) -> str:
    p = urlparse(url)
    return (p.netloc or "url").replace(":", "_").replace("/", "_")[:30]


# ----------------------------------------------------------------------
# Comandos
# ----------------------------------------------------------------------

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_or_register_user(update)
    role = user_role(user)

    greeting = f"Hola {user['full_name'] or 'usuario'}"
    account_card = card(
        "Tu cuenta",
        THEME["account"],
        [
            ("ID", str(user["user_id"])),
            ("Rol", role_badge(user["role"])),
            ("Tokens", f"💎 {user['tokens']}"),
        ],
        badge=role_badge(user["role"]),
    )
    text = (
        f"{banner(THEME['wave'], 'Bienvenido', greeting)}\n"
        "\n"
        f"{account_card}\n"
        "\n"
        f"{highlight('Selecciona una opción del menú', THEME['sparkle'])}"
    )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=main_menu_keyboard(
            is_admin=role.level >= Role.ADMIN.level,
        ),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "📖 *Comandos disponibles*\n\n"
        "• `/start` — Menú principal\n"
        "• `/menu` — Mostrar menú inline\n"
        "• `/account` — Ver mi cuenta y tokens\n"
        "• `/intelx <selector>` — Buscar en IntelX (1 token)\n"
        "• `/combo <URL>` — COMBOLIST MAIL:PASS (1 token)\n"
        "• `/phones <país> <texto>` — Extraer teléfonos (1 token)\n"
        "• `/readfile <systemid>` — Leer item IntelX (1 token)\n\n"
        "*Admin:*\n"
        "• `/addtokens <user_id> <n>`\n"
        "• `/setrole <user_id> <admin|user>`\n"
        "• `/listusers`\n"
        "• `/stats`"
    )
    await update.message.reply_text(
        text, parse_mode=ParseMode.MARKDOWN_V2, reply_markup=main_menu_keyboard(),
    )


async def menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_or_register_user(update)
    role = user_role(user)
    await update.message.reply_text(
        "🏠 *Menú principal*",
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=main_menu_keyboard(is_admin=role.level >= Role.ADMIN.level),
    )


async def account_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_or_register_user(update)
    stats = await db.user_stats(user["user_id"])

    token_bar = token_meter(user["tokens"], maximum=max(user["tokens"], 100))

    profile_card = card(
        "Perfil",
        THEME["account"],
        [
            ("ID", str(user["user_id"])),
            ("Nombre", user["full_name"] or "-"),
            ("Username", "@" + (user["username"] or "-")),
            ("Rol", role_badge(user["role"])),
        ],
        badge=role_badge(user["role"]),
    )
    activity_card = card(
        "Actividad",
        THEME["chart"],
        [
            ("Tokens actuales", f"💎 {user['tokens']}"),
            ("Progreso", token_bar),
            ("Búsquedas", str(stats["total"])),
            ("Gastado", f"💎 {stats['spent']}"),
        ],
        badge=THEME["fire"],
    )
    text = (
        f"{banner(THEME['account'], 'Mi cuenta', 'Resumen y estadísticas')}\n"
        "\n"
        f"{profile_card}\n"
        "\n"
        f"{activity_card}\n"
        "\n"
        f"{footer('Usa el menú para volver a las funciones')}"
    )

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=back_to_menu_keyboard(),
    )


# ----------------------------------------------------------------------
# Callback router
# ----------------------------------------------------------------------

async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user = await get_or_register_user(update)
    role = user_role(user)
    chat_id = query.message.chat_id
    data = query.data or ""

    if data == "m:main":
        await query.edit_message_text(
            "🏠 *Menú principal*",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=main_menu_keyboard(is_admin=role.level >= Role.ADMIN.level),
        )
    elif data == "m:extract":
        await query.edit_message_text(
            "📋 Envía texto o archivo `.txt` con `ULP:LOGIN:PASS`",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
    elif data == "m:search":
        await query.edit_message_text(
            "🔍 Envía texto con URLs",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
    elif data == "m:intelx":
        await query.edit_message_text(
            "🌐 *Intelligence X* — elige tipo:",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=intelx_keyboard(),
        )
    elif data == "m:combo":
        await query.edit_message_text(
            "📥 Envíame la *URL* de la combolist\n\nO usa `/combo <URL>`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        _set_state(chat_id, "awaiting_combo_url", True)
    elif data == "m:phones":
        await query.edit_message_text(
            "📞 Envíame el *país* ISO (CL, US, AR...) y luego el texto\n\n"
            "O usa `/phones <CL> <texto>`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        _set_state(chat_id, "awaiting_phone_country", True)
    elif data == "m:account":
        stats = await db.user_stats(user["user_id"])
        token_bar = token_meter(user["tokens"], maximum=max(user["tokens"], 100))
        profile_card = card(
            "Perfil",
            THEME["account"],
            [
                ("ID", str(user["user_id"])),
                ("Rol", role_badge(user["role"])),
            ],
            badge=role_badge(user["role"]),
        )
        activity_card = card(
            "Actividad",
            THEME["chart"],
            [
                ("Tokens", f"💎 {user['tokens']}"),
                ("Progreso", token_bar),
                ("Búsquedas", str(stats["total"])),
            ],
            badge=THEME["fire"],
        )
        await query.edit_message_text(
            f"{banner(THEME['account'], 'Mi cuenta', 'Resumen rápido')}\n"
            "\n"
            f"{profile_card}\n"
            "\n"
            f"{activity_card}",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
    elif data == "m:help":
        await query.edit_message_text(
            "📖 Usa `/help` para ver todos los comandos.",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
    elif data == "m:close":
        await query.edit_message_text("👋 Cerrado. /menu para volver.")
    elif data == "m:admin":
        if role.level < Role.ADMIN.level:
            await query.answer("⛔ Sin permisos", show_alert=True)
            return
        await query.edit_message_text(
            "⚙️ *Panel de administración*",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=admin_keyboard(),
        )
    elif data.startswith("ix:"):
        await _handle_intelx_callback(query, data, role, user)
    elif data.startswith("bk:"):
        preset = data.split(":", 1)[1]
        _intelx_buckets[chat_id] = BUCKET_PRESETS.get(preset, [])
        await query.edit_message_text(
            f"✅ Buckets: `{sanitize_for_telegram(', '.join(_intelx_buckets[chat_id]))}`",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=intelx_keyboard(),
        )
    elif data.startswith("ad:"):
        await _handle_admin_callback(query, data, user, role)
    elif data.startswith("cost:"):
        await cost_callback_handler(update, context)
        return


async def _handle_intelx_callback(query, data: str, role: Role, user: dict) -> None:
    from bot.keyboards import _cost_badge
    if data == "ix:buckets":
        await query.edit_message_text(
            f"{banner(THEME['tag'], 'Buckets', 'Elige un preset de fuentes')}\n"
            f"\n"
            f"{highlight('Filtrará los resultados al bucket seleccionado', THEME['sparkle'])}",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=buckets_keyboard(),
        )
    elif data == "ix:recursive":
        subtitle = f"Costo: {_cost_badge('intelx_recursive')} tokens"
        await query.edit_message_text(
            f"{banner(THEME['bolt'], 'Búsqueda recursiva', subtitle)}\n"
            "\n"
            f"{kv('Email inicial', 'Pendiente...', THEME['email'])}\n"
            "\n"
            f"{highlight('Encadenará email → dominio → IPs relacionadas', THEME['rocket'])}",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        _set_state(query.message.chat_id, "awaiting_intelx_recursive", True)
    else:
        sel = data.split(":", 1)[1]
        sel_icons = {
            "email": "📧", "domain": "🌐", "url": "🔗",
            "ipv4": "🖥️", "phone": "📞", "bitcoin": "💰",
        }
        icon = sel_icons.get(sel, "🔎")
        title = f"Buscar por {sel.upper()}"
        subtitle = f"Costo: {_cost_badge('intelx')} tokens"
        await query.edit_message_text(
            f"{banner(icon, title, subtitle)}\n"
            "\n"
            f"{kv('Selector', sel, icon)}\n"
            f"{kv('Acción', 'Esperando valor...', THEME['clock'])}\n"
            "\n"
            f"{highlight('Envíame el valor a buscar en el chat', THEME['sparkle'])}",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        _set_state(query.message.chat_id, "awaiting_intelx_type", sel)


async def _handle_admin_callback(query, data: str, user: dict, role: Role) -> None:
    if role.level < Role.ADMIN.level:
        await query.answer("⛔ Sin permisos", show_alert=True)
        return

    if data == "ad:list":
        users = await db.list_users()
        if not users:
            await query.edit_message_text(
                "📋 Sin usuarios registrados.",
                reply_markup=back_to_menu_keyboard(),
            )
            return
        lines = ["📋 *Usuarios registrados*\n"]
        for u in users[:30]:
            lines.append(
                f"• `{u['user_id']}` — {sanitize_for_telegram(u['full_name'] or '-')[:25]} "
                f"\\[{u['role']}\\] — 💰{u['tokens']}"
            )
        text = "\n".join(lines)
        if len(text) > 4000:
            text = text[:3950] + "\n…"
        await query.edit_message_text(
            text, parse_mode=ParseMode.MARKDOWN_V2, reply_markup=back_to_menu_keyboard(),
        )
    elif data == "ad:add":
        await query.edit_message_text(
            "➕ Envíame: `/addtokens <user_id> <n>`",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
    elif data == "ad:sub":
        await query.edit_message_text(
            "➖ Envíame: `/subtokens <user_id> <n>`",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
    elif data == "ad:promote":
        await query.edit_message_text(
            "🔑 Envíame: `/setrole <user_id> admin`",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
    elif data == "ad:demote":
        await query.edit_message_text(
            "⛔ Envíame: `/setrole <user_id> user`",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
    elif data == "ad:stats":
        users = await db.list_users()
        total_tokens = sum(u["tokens"] for u in users)
        text = (
            f"📊 *Estadísticas globales*\n\n"
            f"• Usuarios totales: `{len(users)}`\n"
            f"• Owners: `{sum(1 for u in users if u['role']=='owner')}`\n"
            f"• Admins: `{sum(1 for u in users if u['role']=='admin')}`\n"
            f"• Users: `{sum(1 for u in users if u['role']=='user')}`\n"
            f"• Tokens en circulación: `{total_tokens}`"
        )
        await query.edit_message_text(
            text, parse_mode=ParseMode.MARKDOWN_V2, reply_markup=back_to_menu_keyboard(),
        )
    elif data == "ad:costs":
        costs = await db.get_all_costs()
        from utils.security import DEFAULT_TOKEN_COSTS
        full_costs = {**DEFAULT_TOKEN_COSTS, **costs}
        invalidate_cost_cache()

        preview_rows = [
            (cmd.upper(), f"💎 {cost} tokens")
            for cmd, cost in full_costs.items()
        ]
        preview_card = card(
            "Costos actuales",
            THEME["money"],
            preview_rows,
            badge=THEME["bolt"],
        )

        options = bulleted(
            [
                "➖ Disminuye 1 token",
                "➕ Aumenta 1 token",
                "✏️ Fija un valor exacto",
                "🔄 Refresca la vista",
            ],
            emoji="▸",
        )
        await query.edit_message_text(
            f"{banner(THEME['money'], 'Configuración de costos', 'Ajusta sin reiniciar')}\n"
            "\n"
            f"{preview_card}\n"
            "\n"
            f"{options}\n"
            "\n"
            f"{highlight('Los cambios aplican al instante', THEME['sparkle'])}",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=cost_config_keyboard(full_costs),
        )


async def cost_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user = await get_or_register_user(update)
    if user_role(user).level < Role.ADMIN.level:
        await query.answer("⛔ Sin permisos", show_alert=True)
        return

    data = query.data or ""
    parts = data.split(":")

    if len(parts) < 3 or parts[1] == "noop":
        await query.answer(toast_ok("Vista refrescada").text, show_alert=False)
        return

    action = parts[1]
    command = parts[2]

    if action == "set":
        _set_state(query.message.chat_id, "awaiting_cost_value", command)
        await query.edit_message_text(
            f"{banner(THEME['edit'], 'Editar costo', f'Comando: {command}')}\n"
            f"\n"
            f"{kv('Acción', 'Esperando valor numérico', THEME['clock'])}\n"
            f"\n"
            f"{highlight('Envíame el nuevo costo (entero ≥ 0)', THEME['sparkle'])}",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
        return

    current = await db.get_cost(command)
    if action == "inc":
        new_value = current + 1
    elif action == "dec":
        new_value = max(0, current - 1)
    else:
        return

    await db.set_cost(command, new_value, updated_by=user["user_id"])
    invalidate_cost_cache()

    toast = toast_ok(f"{command} → {new_value}")
    await query.answer(toast.text, show_alert=False)

    costs = await db.get_all_costs()
    from utils.security import DEFAULT_TOKEN_COSTS
    full_costs = {**DEFAULT_TOKEN_COSTS, **costs}

    preview_rows = [
        (cmd.upper(), f"💎 {cost}") for cmd, cost in full_costs.items()
    ]
    await query.edit_message_text(
        f"{banner(THEME['money'], 'Configuración de costos', 'Ajusta sin reiniciar')}\n"
        f"\n"
        f"{card('Costos actuales', THEME['money'], preview_rows, badge=THEME['bolt'])}\n"
        f"\n"
        f"{highlight('Los cambios aplican al instante', THEME['sparkle'])}",
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=cost_config_keyboard(full_costs),
    )


# ----------------------------------------------------------------------
# IntelX
# ----------------------------------------------------------------------

async def intelx_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_or_register_user(update)
    args = context.args or []
    if not args:
        await update.message.reply_text(
            "Uso: `/intelx <selector>`",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=intelx_keyboard(),
        )
        return
    term = " ".join(args).strip()
    await _do_intelx_search(update, context, term, term, user, recursive=False)


async def _do_intelx_search(
    update, context, term: str, display_query: str,
    user: dict, recursive: bool = False,
) -> None:
    user_id = user["user_id"]
    cost_action = "intelx_recursive" if recursive else "intelx"

    tx = await consume_tokens(user_id, cost_action)
    if tx is None:
        await update.message.reply_text(
            "❌ *Sin tokens suficientes*\n\nContacta a un admin.",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
        return

    chat_id = update.effective_chat.id
    buckets = _intelx_buckets.get(chat_id)
    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    cost_str = f"💎 {abs(tx.get('delta', 0))}"
    status = await update.effective_chat.send_message(
        f"{banner(THEME['intelx'], 'Buscando en IntelX', display_query)}\n"
        "\n"
        f"{status_line(False, 'Estado', 'En progreso...')}\n"
        f"{kv('Costo', cost_str, THEME['money'])}\n"
        "\n"
        f"{highlight('Esto puede tardar unos segundos', THEME['clock'])}",
        parse_mode=ParseMode.MARKDOWN_V2,
    )

    try:
        async with IntelxClient() as client:
            if recursive:
                # Nota: recursive_search no implementado en este snippet, usamos search simple
                responses = {term: await client.search(
                    term=term, buckets=buckets, max_results=50, max_wait=25,
                )}
            else:
                responses = {term: await client.search(
                    term=term, buckets=buckets, max_results=50, max_wait=25,
                )}
    except Exception as e:
        await db.adjust_tokens(user_id, abs(tx.get("delta", 0)), action="refund")
        logger.exception("Error en IntelX")
        await status.edit_text(
            f"❌ Error: `{sanitize_for_telegram(type(e).__name__)}`\n"
            f"💰 Tokens reembolsados.",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        return

    all_results = [rec for r in responses.values() for rec in r.results]

    await db.log_search(
        user_id, cost_action, display_query,
        len(all_results), abs(tx.get("delta", 0)),
    )

    if not all_results:
        await status.edit_text(
            f"❌ Sin resultados para `{sanitize_for_telegram(display_query)}`\n"
            f"💰 Saldo: `{tx['balance']}` tokens",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
        return

    completed = f"{len(all_results)} items"
    balance_str = f"💎 {tx['balance']}"
    text = (
        f"{banner(THEME['intelx'], 'Resultados IntelX', display_query)}\n"
        "\n"
        f"{status_line(True, 'Búsqueda completada', completed)}\n"
        f"{kv('Saldo restante', balance_str, THEME['money'])}\n"
        f"{kv('Search ID', responses[term].search_id[:18] + '...', THEME['tag'])}\n"
        "\n"
        f"{highlight('Te envío el reporte completo en .txt', THEME['package'])}"
    )
    await status.edit_text(
        text,
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=back_to_menu_keyboard(),
    )

    txt = results_to_txt(all_results, display_query)
    await _send_txt_chunks(
        update, context, txt,
        base_name=f"intelx_{display_query[:30].replace(' ', '_')}",
        caption=f"IntelX: {display_query} — {len(all_results)} resultados",
    )


async def readfile_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_or_register_user(update)
    args = context.args or []
    if not args:
        await update.message.reply_text(
            "Uso: `/readfile <systemid> [full|preview|text|binary]`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        return

    tx = await consume_tokens(user["user_id"], "readfile")
    if tx is None:
        await update.message.reply_text("❌ Sin tokens suficientes.")
        return

    systemid = args[0]
    mode = args[1] if len(args) > 1 else "full"
    type_map = {"full": 0, "preview": 1, "text": 2, "binary": 3}
    type_ = type_map.get(mode, 0)

    status = await update.message.reply_text(
        f"⏳ Descargando `{sanitize_for_telegram(systemid)}`...",
        parse_mode=ParseMode.MARKDOWN_V2,
    )
    try:
        async with IntelxClient() as client:
            data = await client.get_file_content(systemid, type_=type_)
    except Exception as e:
        await db.adjust_tokens(user["user_id"], 5, action="refund")
        await status.edit_text(f"❌ Error: `{sanitize_for_telegram(type(e).__name__)}`")
        return

    bio = BytesIO(data)
    bio.name = f"{systemid[:12]}.txt"
    await update.message.reply_document(
        document=bio, filename=bio.name,
        caption=f"`{sanitize_for_telegram(systemid)}` ({mode})\n"
                f"💰 Saldo: `{tx['balance']}`",
        parse_mode=ParseMode.MARKDOWN_V2,
    )


# ----------------------------------------------------------------------
# COMBOLIST
# ----------------------------------------------------------------------

async def combo_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_or_register_user(update)
    args = context.args or []
    if not args:
        await update.message.reply_text(
            "Uso: `/combo <URL>`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        return
    await _do_combo(update, context, args[0], user)


async def _do_combo(update, context, url: str, user: dict) -> None:
    user_id = user["user_id"]
    tx = await consume_tokens(user_id, "combo")
    if tx is None:
        await update.message.reply_text("❌ Sin tokens suficientes.")
        return

    chat_id = update.effective_chat.id
    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    status = await update.message.reply_text(
        f"⏳ Descargando `{sanitize_for_telegram(url)}`...\n💰 Costo: 1 token",
        parse_mode=ParseMode.MARKDOWN_V2,
    )

    try:
        entries, _ = await fetch_combolist_from_url(url)
    except Exception as e:
        await db.adjust_tokens(user_id, 1, action="refund")
        await status.edit_text(
            f"❌ Error: `{sanitize_for_telegram(type(e).__name__)}`\n💰 Reembolsado",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        return

    await db.log_search(user_id, "combo", url, len(entries), 1)

    if not entries:
        await status.edit_text(
            f"❌ Sin pares `MAIL:PASS` en `{sanitize_for_telegram(url)}`\n"
            f"💰 Saldo: `{tx['balance']}`",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
        return

    await status.edit_text(
        f"✅ *{len(entries)}* pares `MAIL:PASS` extraídos\n"
        f"💰 Saldo: `{tx['balance']}` tokens",
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=back_to_menu_keyboard(),
    )

    txt = combolist_to_txt(entries, url)
    await _send_txt_chunks(
        update, context, txt,
        base_name=f"combolist_{_url_safe(url)}",
        caption=f"COMBOLIST — {len(entries)} entradas",
    )


# ----------------------------------------------------------------------
# Phones
# ----------------------------------------------------------------------

async def phones_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_or_register_user(update)
    args = context.args or []
    if len(args) < 2:
        await update.message.reply_text(
            "Uso: `/phones <país> <texto>`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        return

    country = args[0].upper()
    text = " ".join(args[1:])
    await _do_phones(update, context, country, text, user)


async def _do_phones(update, context, country: str, text: str, user: dict) -> None:
    user_id = user["user_id"]
    tx = await consume_tokens(user_id, "phones")
    if tx is None:
        await update.message.reply_text("❌ Sin tokens suficientes.")
        return

    entries = extract_phones(text, default_country=country)
    await db.log_search(user_id, "phones", country, len(entries), 1)

    if not entries:
        await update.message.reply_text(
            f"❌ Sin teléfonos válidos para `{sanitize_for_telegram(country)}`\n"
            f"💰 Saldo: `{tx['balance']}`",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
        return

    await update.message.reply_text(
        f"✅ *{len(entries)}* teléfonos extraídos\n"
        f"💰 Saldo: `{tx['balance']}` tokens",
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=back_to_menu_keyboard(),
    )

    txt = phones_to_txt(entries, country)
    await _send_txt_chunks(
        update, context, txt,
        base_name=f"phones_{country}",
        caption=f"Teléfonos extraídos (país {country})",
    )


# ----------------------------------------------------------------------
# Comandos admin
# ----------------------------------------------------------------------

async def addtokens_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_role(update, Role.ADMIN):
        return
    args = context.args or []
    if len(args) != 2 or not args[0].isdigit() or not args[1].lstrip("-").isdigit():
        await update.message.reply_text(
            "Uso: `/addtokens <user_id> <n>`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        return
    target = int(args[0])
    amount = int(args[1])
    result = await db.adjust_tokens(target, amount, action="admin_add")
    if result:
        await update.message.reply_text(
            f"✅ +`{amount}` tokens a `{target}`\n💰 Nuevo saldo: `{result['balance']}`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
    else:
        await update.message.reply_text(f"❌ Usuario `{target}` no encontrado.")


async def subtokens_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_role(update, Role.ADMIN):
        return
    args = context.args or []
    if len(args) != 2 or not args[0].isdigit() or not args[1].lstrip("-").isdigit():
        await update.message.reply_text(
            "Uso: `/subtokens <user_id> <n>`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        return
    target = int(args[0])
    amount = -abs(int(args[1]))
    result = await db.adjust_tokens(target, amount, action="admin_sub")
    if result:
        await update.message.reply_text(
            f"✅ -`{abs(amount)}` tokens a `{target}`\n💰 Saldo: `{result['balance']}`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
    else:
        await update.message.reply_text("❌ Saldo insuficiente o usuario no existe.")


async def setrole_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_role(update, Role.OWNER):
        return
    args = context.args or []
    if len(args) != 2 or args[1] not in ("admin", "user"):
        await update.message.reply_text(
            "Uso: `/setrole <user_id> <admin|user>`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        return
    target = int(args[0])
    new_role = args[1]
    ok = await db.set_role(target, new_role)
    if ok:
        await update.message.reply_text(
            f"✅ Rol de `{target}` actualizado a `{new_role}`",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
    else:
        await update.message.reply_text(f"❌ Usuario `{target}` no encontrado.")


async def listusers_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_role(update, Role.ADMIN):
        return
    users = await db.list_users()
    lines = [f"📋 *{len(users)} usuarios*\n"]
    for u in users[:40]:
        lines.append(
            f"• `{u['user_id']}` {sanitize_for_telegram((u['full_name'] or '-')[:20])} "
            f"\\[{u['role']}\\] 💰`{u['tokens']}`"
        )
    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:3950] + "\n…"
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN_V2)


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_role(update, Role.ADMIN):
        return
    users = await db.list_users()
    total_tokens = sum(u["tokens"] for u in users)
    text = (
        f"📊 *Estadísticas*\n\n"
        f"• Usuarios: `{len(users)}`\n"
        f"• Tokens en circulación: `{total_tokens}`\n"
        f"• Owners: `{sum(1 for u in users if u['role']=='owner')}`\n"
        f"• Admins: `{sum(1 for u in users if u['role']=='admin')}`"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN_V2)


# ----------------------------------------------------------------------
# Texto y archivos
# ----------------------------------------------------------------------

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_or_register_user(update)
    text = update.message.text or ""
    chat_id = update.effective_chat.id

    # Esperando valor manual de costo
    cmd_value = _state.get(chat_id, {}).pop("awaiting_cost_value", None)
    if cmd_value and text.strip().isdigit():
        new_value = int(text.strip())
        await db.set_cost(cmd_value, new_value, updated_by=user["user_id"])
        invalidate_cost_cache()
        await update.message.reply_text(
            f"✅ Costo de `{sanitize_for_telegram(cmd_value)}` actualizado a `{new_value}` tokens",
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=back_to_menu_keyboard(),
        )
        return

    if _pop_state(chat_id, "awaiting_combo_url"):
        await _do_combo(update, context, text.strip(), user)
        return
    if _pop_state(chat_id, "awaiting_phone_country"):
        country = text.strip().upper()[:3]
        _set_state(chat_id, "pending_phone_country", country)
        await update.message.reply_text(
            f"✅ País: `{sanitize_for_telegram(country)}`\n\nAhora envíame el texto.",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
        _set_state(chat_id, "awaiting_phone_text", True)
        return
    if _pop_state(chat_id, "awaiting_phone_text"):
        country = _pop_state(chat_id, "pending_phone_country") or "US"
        await _do_phones(update, context, country, text, user)
        return
    if _pop_state(chat_id, "awaiting_intelx_type"):
        await _do_intelx_search(update, context, text.strip(), text.strip(), user, recursive=False)
        return
    if _pop_state(chat_id, "awaiting_intelx_recursive"):
        await _do_intelx_search(update, context, text.strip(), text.strip(), user, recursive=True)
        return

    if not text:
        return

    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)

    credentials = extract_from_text(text)
    combos = parse_combolist(text)
    urls = extract_urls(text)
    if urls:
        _url_cache[chat_id] = {"urls": urls}

    if not (credentials or combos or urls):
        await update.message.reply_text(
            "🤔 No encontré credenciales, MAIL:PASS ni URLs.",
            reply_markup=main_menu_keyboard(
                is_admin=user_role(user).level >= Role.ADMIN.level
            ),
        )
        return

    if credentials:
        total = sum(1 for ln in text.splitlines() if ln.strip())
        invalid = total - len(credentials)
        summary = format_summary(total, len(credentials), invalid)
        table = format_credentials_table(credentials)
        response = f"{summary}\n\n{table}"
        if len(response) <= Config.MAX_MESSAGE_LENGTH:
            await update.message.reply_text(response, parse_mode=ParseMode.MARKDOWN_V2)
        else:
            await _send_creds_file(update, context, credentials, summary)
    if combos:
        await update.message.reply_text(
            f"📥 *{len(combos)}* pares `MAIL:PASS` detectados",
            parse_mode=ParseMode.MARKDOWN_V2,
        )
    if urls:
        await update.message.reply_text(
            f"🔗 *{len(urls)} URLs* detectadas",
            parse_mode=ParseMode.MARKDOWN_V2,
        )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await get_or_register_user(update)
    document = update.message.document
    if not document:
        return
    if document.file_size and document.file_size > 20 * 1024 * 1024:
        await update.message.reply_text("❌ Archivo demasiado grande (máx 20MB).")
        return

    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id, action=ChatAction.TYPING,
    )
    try:
        file = await context.bot.get_file(document.file_id)
        file_bytes = await file.download_as_bytearray()
        text = file_bytes.decode("utf-8", errors="replace")
    except Exception as e:
        logger.exception("Error al descargar archivo: %s", e)
        await update.message.reply_text("❌ No pude leer el archivo.")
        return

    credentials = extract_from_text(text)
    combos = parse_combolist(text)
    urls = extract_urls(text)
    if urls:
        _url_cache[update.effective_chat.id] = {"urls": urls}

    if credentials:
        total = sum(1 for ln in text.splitlines() if ln.strip())
        invalid = total - len(credentials)
        await _send_creds_file(
            update, context, credentials,
            format_summary(total, len(credentials), invalid),
        )
    if combos:
        await _send_combo_file(update, context, combos, source="archivo_adjunto")
    if urls:
        await update.message.reply_text(
            f"🔗 *{len(urls)} URLs* detectadas",
            parse_mode=ParseMode.MARKDOWN_V2,
        )


async def _send_creds_file(update, context, credentials, summary: str) -> None:
    if not credentials:
        return
    lines = [
        "=" * 60,
        "CREDENCIALES EXTRAÍDAS (ULP:LOGIN:PASS)",
        "=" * 60,
        f"Total: {len(credentials)}",
        "",
    ]
    for i, c in enumerate(credentials, start=1):
        lines.append(
            f"{i:04d} | ULP: {c.ulp} | LOGIN: {c.login} | "
            f"PASS: {c.password} | línea {c.line_number}"
        )
    lines.append("=" * 60)
    await _send_txt_chunks(
        update, context, "\n".join(lines),
        base_name="credenciales_extraidas", caption=summary,
    )


async def _send_combo_file(update, context, entries, source: str) -> None:
    if not entries:
        return
    txt = combolist_to_txt(entries, source)
    await _send_txt_chunks(
        update, context, txt,
        base_name="combolist_extraida",
        caption=f"COMBOLIST — {len(entries)} entradas",
    )
