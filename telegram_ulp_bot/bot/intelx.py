"""
Cliente para la API de Intelligence X (intelx.io).
"""
import asyncio
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

from config import Config
from utils.logger import logger

VALID_SELECTORS = {
    "email", "domain", "url", "ipv4", "ipv6", "cidrv4", "cidrv6",
    "phone", "bitcoin", "mac", "ipfs", "uuid", "simhash",
    "creditcard", "ssn", "iban",
}

BUCKET_PRESETS = {
    "leaks": ["leaks.public", "leaks.private"],
    "darknet": ["darknet.tor", "darknet.i2p"],
    "pastes": ["pastes.public", "pastes.private"],
    "logs": ["logs.public"],
    "forum": ["forum.public"],
    "all": [],
}


@dataclass(frozen=True, slots=True)
class IntelxResult:
    systemid: str
    storageid: str
    name: str
    bucket: str
    media: int
    type: int
    size: int
    date: str
    accesslevel: int
    xscore: float
    added: str

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "IntelxResult":
        return cls(
            systemid=data.get("systemid", ""),
            storageid=data.get("storageid", ""),
            name=data.get("name", ""),
            bucket=data.get("bucket", ""),
            media=data.get("media", 0),
            type=data.get("type", 0),
            size=data.get("size", 0),
            date=data.get("date", ""),
            accesslevel=data.get("accesslevel", 0),
            xscore=data.get("xscore", 0.0),
            added=data.get("added", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "systemid": self.systemid,
            "storageid": self.storageid,
            "name": self.name,
            "bucket": self.bucket,
            "media": self.media,
            "type": self.type,
            "size": self.size,
            "date": self.date,
            "accesslevel": self.accesslevel,
            "xscore": self.xscore,
            "added": self.added,
        }


@dataclass
class IntelxSearchResponse:
    search_id: str
    results: list[IntelxResult] = field(default_factory=list)
    total: int = 0


class IntelxClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
    ) -> None:
        self.api_key = api_key or Config.INTELX_API_KEY
        self.base_url = (base_url or Config.INTELX_BASE_URL).rstrip("/")
        self.timeout = timeout or Config.INTELX_TIMEOUT

        if not self.api_key:
            raise ValueError(
                "INTELX_API_KEY no configurado. Obtén una clave en "
                "https://intelx.io/account?tab=developer"
            )

        self._headers = {
            "x-key": self.api_key,
            "User-Agent": "ULPBot/1.0 (+telegram)",
            "Accept": "application/json",
        }

    async def search(
        self,
        term: str,
        media: int = 0,
        buckets: Optional[list[str]] = None,
        timeout: int = 20,
        max_results: int = 100,
        poll_interval: float = 1.5,
        max_wait: float = 30.0,
    ) -> IntelxSearchResponse:
        if not term or not term.strip():
            raise ValueError("El término de búsqueda no puede estar vacío")

        params: dict[str, Any] = {
            "term": term.strip(),
            "media": media,
            "timeout": timeout,
        }
        if buckets:
            params["buckets"] = ",".join(buckets)

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            logger.info("IntelX search: term=%r media=%s", term, media)
            r = await client.get(
                f"{self.base_url}/intelligent/search",
                params=params,
                headers=self._headers,
            )
            r.raise_for_status()
            data = r.json()
            search_id = data.get("id", "")
            if not search_id:
                raise RuntimeError(f"IntelX no devolvió search id: {data}")

            results: list[IntelxResult] = []
            waited = 0.0
            status = 0
            while waited < max_wait:
                await asyncio.sleep(poll_interval)
                waited += poll_interval

                rr = await client.get(
                    f"{self.base_url}/intelligent/search/result",
                    params={"id": search_id, "limit": max_results, "statistics": 1, "previewlines": 10},
                    headers=self._headers,
                )
                rr.raise_for_status()
                payload = rr.json()

                status = payload.get("status", 0)
                records = payload.get("records", []) or []
                results = [IntelxResult.from_api(rec) for rec in records]

                if status in (0, 1) and records:
                    break
                if status == 2:
                    break
                if records:
                    break

            logger.info(
                "IntelX search done: id=%s records=%d status=%d",
                search_id, len(results), status,
            )
            return IntelxSearchResponse(
                search_id=search_id,
                results=results[:max_results],
                total=len(results),
            )

    async def get_file_content(
        self,
        systemid: str,
        type_: int = 0,
    ) -> bytes:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.get(
                f"{self.base_url}/file/read",
                params={"type": type_, "systemid": systemid},
                headers=self._headers,
            )
            r.raise_for_status()
            return r.content

    async def close(self) -> None:
        return None


def results_to_txt(results: list[IntelxResult], query: str) -> str:
    lines: list[str] = [
        "=" * 70,
        f"Intelligence X - Resultados de búsqueda",
        f"Query: {query}",
        f"Total de resultados: {len(results)}",
        "=" * 70,
        "",
        f"{'#':<5} {'Fecha':<22} {'Bucket':<20} {'Nombre / URL'}",
        "-" * 70,
    ]

    for i, r in enumerate(results, start=1):
        date_str = (r.date or "")[:19].replace("T", " ")
        lines.append(
            f"{i:<5} {date_str:<22} {r.bucket[:20]:<20} {r.name}"
        )

    lines.append("-" * 70)
    lines.append("")
    lines.append("DETALLE POR ITEM")
    lines.append("=" * 70)
    for i, r in enumerate(results, start=1):
        lines.append(f"\n[{i}] {r.name}")
        lines.append(f"  systemid : {r.systemid}")
        lines.append(f"  storageid: {r.storageid}")
        lines.append(f"  bucket   : {r.bucket}")
        lines.append(f"  media    : {r.media}")
        lines.append(f"  type     : {r.type}")
        lines.append(f"  size     : {r.size} bytes")
        lines.append(f"  date     : {r.date}")
        lines.append(f"  xscore   : {r.xscore}")
        lines.append(f"  access   : {r.accesslevel}")

    lines.append("")
    lines.append("=" * 70)
    lines.append("Fin del reporte")
    return "\n".join(lines)
