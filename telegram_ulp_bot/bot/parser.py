"""Lógica de extracción y validación de credenciales ULP:LOGIN:PASS."""
import re
from dataclasses import dataclass
from typing import Optional

from utils.logger import logger


@dataclass(frozen=True, slots=True)
class UlpCredential:
    ulp: str
    login: str
    password: str
    line_number: int
    raw: str

    def to_dict(self) -> dict:
        return {
            "ulp": self.ulp,
            "login": self.login,
            "password": self.password,
            "line": self.line_number,
        }

_CREDENTIAL_PATTERN = re.compile(
    r"^(?P<ulp>[^:\s][^:]*?):(?P<login>[^:\s][^:]*?):(?P<password>[^:\s].*?)\s*$"
)


def parse_credential(line: str, line_number: int = 0) -> Optional[UlpCredential]:
    line = line.strip()
    if not line:
        return None

    match = _CREDENTIAL_PATTERN.match(line)
    if not match:
        return None

    return UlpCredential(
        ulp=match.group("ulp").strip(),
        login=match.group("login").strip(),
        password=match.group("password").strip(),
        line_number=line_number,
        raw=line,
    )


def extract_from_text(text: str) -> list[UlpCredential]:
    credentials: list[UlpCredential] = []
    for idx, raw_line in enumerate(text.splitlines(), start=1):
        cred = parse_credential(raw_line, line_number=idx)
        if cred:
            credentials.append(cred)
        elif raw_line.strip():
            logger.debug("Línea %d ignorada (formato inválido): %s", idx, raw_line[:50])
    return credentials
