"""Extractores adicionales: COMBOLIST y Teléfonos."""
import re
from typing import Optional

import phonenumbers
from phonenumbers import PhoneNumberFormat

from utils.logger import logger


def parse_combolist(text: str) -> list[dict]:
    """Extrae pares MAIL:PASS de un texto."""
    pattern = re.compile(r"^[^:@]+@[^:]+:[^\s]+$", re.MULTILINE)
    matches = pattern.findall(text)
    entries = []
    for m in matches:
        parts = m.split(":", 1)
        if len(parts) == 2:
            entries.append({"email": parts[0], "password": parts[1]})
    return entries


def combolist_to_txt(entries: list[dict], source: str) -> str:
    lines = [
        "=" * 60,
        f"COMBOLIST EXTRAÍDA ({source})",
        "=" * 60,
        f"Total: {len(entries)}",
        "",
    ]
    for i, e in enumerate(entries, start=1):
        lines.append(f"{i:04d} | {e['email']}:{e['password']}")
    lines.append("=" * 60)
    return "\n".join(lines)


def extract_phones(text: str, default_country: str = "US") -> list[dict]:
    """Extrae números de teléfono válidos usando phonenumbers."""
    phones = []
    # Buscar patrones que parezcan teléfonos
    potential_phones = re.findall(r"(?:\+?\d{1,3}[\s.-]?)?\(?(?:\d{2,4})\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}", text)
    
    for p in potential_phones:
        try:
            parsed = phonenumbers.parse(p, default_country)
            if phonenumbers.is_valid_number(parsed):
                formatted = phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
                phones.append({"raw": p, "e164": formatted, "country": phonenumbers.region_code_for_number(parsed)})
        except phonenumbers.NumberParseException:
            continue
    return phones


def phones_to_txt(entries: list[dict], country: str) -> str:
    lines = [
        "=" * 60,
        f"TELÉFONOS EXTRAÍDOS (País: {country})",
        "=" * 60,
        f"Total: {len(entries)}",
        "",
    ]
    for i, e in enumerate(entries, start=1):
        lines.append(f"{i:04d} | {e['e164']} (Raw: {e['raw']})")
    lines.append("=" * 60)
    return "\n".join(lines)


async def fetch_combolist_from_url(url: str) -> tuple[list[dict], str]:
    """Descarga y parsea una combolist desde una URL."""
    import httpx
    async with httpx.AsyncClient() as client:
        r = await client.get(url, timeout=10.0)
        r.raise_for_status()
        text = r.text
    return parse_combolist(text), text


def split_text_into_chunks(text: str, max_chunk_bytes: int = 10 * 1024 * 1024) -> list[str]:
    """Divide un texto grande en chunks de tamaño máximo."""
    chunks = []
    current_chunk = ""
    for line in text.splitlines(True):
        if len((current_chunk + line).encode("utf-8")) > max_chunk_bytes:
            if current_chunk:
                chunks.append(current_chunk)
            current_chunk = line
        else:
            current_chunk += line
    if current_chunk:
        chunks.append(current_chunk)
    return chunks
