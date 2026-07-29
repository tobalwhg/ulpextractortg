"""Formateo de respuestas para Telegram."""
from typing import Iterable

from bot.parser import UlpCredential
from utils.security import mask_password, sanitize_for_telegram


def format_credentials_table(creds: Iterable[UlpCredential]) -> str:
    creds_list = list(creds)
    if not creds_list:
        return "_No se encontraron credenciales válidas\\._"

    lines = [
        "*Credenciales extraídas*",
        f"`Total: {len(creds_list)}`",
        "",
    ]

    for i, c in enumerate(creds_list, start=1):
        entry = (
            f"*{i}\\.* `{sanitize_for_telegram(c.ulp)}`\n"
            f"   Login: `{sanitize_for_telegram(c.login)}`\n"
            f"   Pass:  `{sanitize_for_telegram(mask_password(c.password))}`\n"
            f"   Línea: `{c.line_number}`"
        )
        lines.append(entry)

    return "\n".join(lines)


def format_credentials_csv(creds: Iterable[UlpCredential]) -> str:
    creds_list = list(creds)
    if not creds_list:
        return ""

    header = "linea,ulp,login,password"
    rows = [
        f"{c.line_number},{c.ulp},{c.login},{c.password}"
        for c in creds_list
    ]
    return "\n".join([header, *rows])


def format_summary(total: int, valid: int, invalid: int) -> str:
    return (
        f"📊 *Resumen*\n"
        f"• Líneas procesadas: `{total}`\n"
        f"• Válidas: `{valid}`\n"
        f"• Inválidas: `{invalid}`"
    )
