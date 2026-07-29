"""
Sistema de diseño central: emojis temáticos, decoradores, formato
de tarjetas y helpers de microinteracciones.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from utils.security import sanitize_for_telegram

# ---------------------------------------------------------------------------
# Paleta de emojis temáticos
# ---------------------------------------------------------------------------

THEME = {
    "ulp": "📋",
    "search": "🔍",
    "intelx": "🌐",
    "combo": "📥",
    "phones": "📞",
    "account": "👤",
    "email": "📧",
    "help": "❓",
    "admin": "⚙️",
    "tokens": "💰",
    "fire": "🔥",
    "ok": "✅",
    "fail": "❌",
    "warn": "⚠️",
    "lock": "🔒",
    "key": "🔑",
    "rocket": "🚀",
    "sparkle": "✨",
    "bolt": "⚡",
    "package": "📦",
    "chart": "📊",
    "shield": "🛡️",
    "crown": "👑",
    "gear": "⚙️",
    "money": "💎",
    "clock": "⏱️",
    "wave": "👋",
    "pin": "📌",
    "tag": "🏷️",
    "back": "⬅️",
    "home": "🏠",
    "close": "❌",
    "plus": "➕",
    "minus": "➖",
    "edit": "✏️",
    "check": "✔️",
    "cross": "✖️",
    "dot": "•",
}

# ---------------------------------------------------------------------------
# Decoradores y separadores
# ---------------------------------------------------------------------------

SEPARATOR_THIN = "─" * 24
SEPARATOR_BOLD = "━" * 24
SEPARATOR_DOUBLE = "═" * 24


def banner(emoji: str, title: str, subtitle: str = "") -> str:
    title_up = title.upper()
    lines = [
        f"┏{SEPARATOR_BOLD}",
        f"┃  {emoji}  *{sanitize_for_telegram(title_up)}*",
    ]
    if subtitle:
        lines.append(
            f"┃  _{sanitize_for_telegram(subtitle)}_"
        )
    lines.append(f"┗{SEPARATOR_BOLD}")
    return "\n".join(lines)


def footer(text: str = "ULP BOT • v2.0") -> str:
    return f"_{sanitize_for_telegram(text)}_"


def card(
    title: str,
    emoji: str,
    rows: list[tuple[str, str]],
    badge: str | None = None,
    accent: str | None = None,
) -> str:
    header = f"┏{SEPARATOR_BOLD}"
    badge_str = f"  {badge}" if badge else ""
    title_line = f"┃  {emoji}  *{sanitize_for_telegram(title)}*{badge_str}"
    sep = f"┣{SEPARATOR_BOLD}"

    body_lines: list[str] = []
    for label, value in rows:
        body_lines.append(
            f"┃  {THEME['dot']} *{sanitize_for_telegram(label)}*"
            f"\\: {sanitize_for_telegram(value)}"
        )

    end = f"┗{SEPARATOR_BOLD}"
    return "\n".join([header, title_line, sep, *body_lines, end])


def kv(label: str, value: str, emoji: str = "") -> str:
    prefix = f"{emoji} " if emoji else ""
    return (
        f"{prefix}*{sanitize_for_telegram(label)}*: "
        f"`{sanitize_for_telegram(value)}`"
    )


def status_line(ok: bool, label: str, value: str) -> str:
    icon = THEME["ok"] if ok else THEME["fail"]
    return f"{icon} *{sanitize_for_telegram(label)}*: `{sanitize_for_telegram(value)}`"


def role_badge(role: str) -> str:
    badges = {
        "owner": f"{THEME['crown']} OWNER",
        "admin": f"{THEME['shield']} ADMIN",
        "user": f"{THEME['dot']} USER",
    }
    return badges.get(role, role.upper())


def progress_bar(current: int, maximum: int, width: int = 10) -> str:
    if maximum <= 0:
        return "▱" * width
    ratio = max(0.0, min(1.0, current / maximum))
    filled = int(ratio * width)
    return "▰" * filled + "▱" * (width - filled)


def token_meter(tokens: int, maximum: int = 100) -> str:
    bar = progress_bar(tokens, maximum, width=10)
    return f"{THEME['tokens']} `{tokens:>4}` {bar}"


def bulleted(items: Iterable[str], emoji: str = "▸") -> str:
    return "\n".join(
        f"  {emoji}  {sanitize_for_telegram(i)}" for i in items
    )


def section_break(emoji: str = "✦") -> str:
    return f"\n_{emoji} {emoji} {emoji}_\n"


def highlight(text: str, emoji: str = "🔥") -> str:
    return f"{emoji} *{sanitize_for_telegram(text)}* {emoji}"


@dataclass(frozen=True, slots=True)
class Toast:
    emoji: str
    text: str
    alert: bool = False

    def to_answer(self) -> tuple[str, bool]:
        return (f"{self.emoji} {sanitize_for_telegram(self.text)}", self.alert)


def toast_ok(text: str) -> Toast:
    return Toast(THEME["ok"], text)


def toast_warn(text: str) -> Toast:
    return Toast(THEME["warn"], text)


def toast_fail(text: str, alert: bool = True) -> Toast:
    return Toast(THEME["fail"], text, alert=alert)
