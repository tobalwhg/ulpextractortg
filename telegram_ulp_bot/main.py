"""Entry point del bot."""
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler,
    MessageHandler, filters,
)

from bot.handlers import (
    account_command, addtokens_command, combo_command,
    cost_callback_handler,
    handle_document, handle_text, help_command, intelx_command,
    listusers_command, menu_callback, menu_command, phones_command,
    readfile_command, setrole_command, start_command, stats_command,
    subtokens_command,
)
from config import Config
from database import db
from utils.logger import logger


async def _post_init(app) -> None:
    await db.init()


def main() -> None:
    try:
        Config.validate()
    except ValueError as e:
        logger.error("Error de configuración: %s", e)
        return

    if not Config.INTELX_API_KEY:
        logger.warning("INTELX_API_KEY no configurado")

    logger.info("Iniciando bot...")
    app = Application.builder().token(Config.TELEGRAM_BOT_TOKEN).post_init(_post_init).build()

    # Comandos de usuario
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("menu", menu_command))
    app.add_handler(CommandHandler("account", account_command))
    app.add_handler(CommandHandler("intelx", intelx_command))
    app.add_handler(CommandHandler("readfile", readfile_command))
    app.add_handler(CommandHandler("combo", combo_command))
    app.add_handler(CommandHandler("phones", phones_command))

    # Comandos admin
    app.add_handler(CommandHandler("addtokens", addtokens_command))
    app.add_handler(CommandHandler("subtokens", subtokens_command))
    app.add_handler(CommandHandler("setrole", setrole_command))
    app.add_handler(CommandHandler("listusers", listusers_command))
    app.add_handler(CommandHandler("stats", stats_command))

    # Callbacks + texto + documentos
    app.add_handler(CallbackQueryHandler(cost_callback_handler, pattern=r"^cost:"))
    app.add_handler(CallbackQueryHandler(menu_callback))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    logger.info("Bot listo.")
    app.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("Bot detenido.")
