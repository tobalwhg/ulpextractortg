"""Extracción, validación y análisis de URLs en texto."""
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

import httpx

from utils.logger import logger


@dataclass(frozen=True, slots=True)
class UrlInfo:
    url: str
    domain: str
    scheme: str
    is_valid_format: bool
    status_code: Optional[int] = None
    response_time_ms: Optional[float] = None
    content_type: Optional[str] = None

    @property
    def is_reachable(self) -> bool:
        return self.status_code is not None and 200 <= self.status_code < 400

_URL_PATTERN = re.compile(
    r"https?://[^\s<>\"'`{}|\\^()\[\]]+",
    re.IGNORECASE,
)

_URL_NO_SCHEME = re.compile(
    r"\b(?:www\.)?[a-zA-Z0-9][a-zA-Z0-9-]{0,61}[a-zA-Z0-9]\.[a-zA-Z]{2,}(?:[^\s<>\"'`{}|\\^()\[\]]*)\b"
)


def extract_urls(text: str) -> list[str]:
    if not text:
        return []

    found: list[str] = []
    seen: set[str] = set()

    for match in _URL_PATTERN.finditer(text):
        url = match.group(0).rstrip(".,;:!?)")
        if url not in seen:
            seen.add(url)
            found.append(url)

    for match in _URL_NO_SCHEME.finditer(text):
        candidate = match.group(0).rstrip(".,;:!?)")
        if "://" not in candidate:
            candidate = "https://" + candidate
        if candidate not in seen:
            seen.add(candidate)
            found.append(candidate)

    return found


def parse_url(url: str) -> UrlInfo:
    try:
        parsed = urlparse(url)
        return UrlInfo(
            url=url,
            domain=parsed.netloc.lower(),
            scheme=parsed.scheme.lower(),
            is_valid_format=bool(parsed.netloc and parsed.scheme in ("http", "https")),
        )
    except Exception as e:
        logger.debug("URL inválida '%s': %s", url, e)
        return UrlInfo(
            url=url,
            domain="",
            scheme="",
            is_valid_format=False,
        )


def filter_by_domain(urls: list[str], domain: str) -> list[str]:
    domain = domain.lower().strip()
    return [u for u in urls if domain in urlparse(u).netloc.lower()]


async def validate_urls(
    urls: list[str],
    timeout: float = 5.0,
    max_concurrent: int = 10,
) -> list[UrlInfo]:
    import asyncio

    semaphore = asyncio.Semaphore(max_concurrent)

    async def check_one(client: httpx.AsyncClient, url: str) -> UrlInfo:
        info = parse_url(url)
        if not info.is_valid_format:
            return info

        async with semaphore:
            try:
                response = await client.head(
                    url,
                    timeout=timeout,
                    follow_redirects=True,
                )
                if response.status_code in (405, 403, 501):
                    response = await client.get(
                        url,
                        timeout=timeout,
                        follow_redirects=True,
                    )

                return UrlInfo(
                    url=url,
                    domain=info.domain,
                    scheme=info.scheme,
                    is_valid_format=True,
                    status_code=response.status_code,
                    response_time_ms=response.elapsed.total_seconds() * 1000
                    if response.elapsed else None,
                    content_type=response.headers.get("content-type"),
                )
            except httpx.TimeoutException:
                logger.debug("Timeout al validar %s", url)
                return UrlInfo(
                    url=url, domain=info.domain, scheme=info.scheme,
                    is_valid_format=True, status_code=None,
                )
            except Exception as e:
                logger.debug("Error validando %s: %s", url, e)
                return UrlInfo(
                    url=url, domain=info.domain, scheme=info.scheme,
                    is_valid_format=True, status_code=None,
                )

    async with httpx.AsyncClient(
        headers={"User-Agent": "ULPBot/1.0 (+telegram)"},
        verify=False,
    ) as client:
        tasks = [check_one(client, url) for url in urls]
        return await asyncio.gather(*tasks)


def get_statistics(url_infos: list[UrlInfo]) -> dict:
    total = len(url_infos)
    if total == 0:
        return {"total": 0}

    valid_format = sum(1 for u in url_infos if u.is_valid_format)
    reachable = sum(1 for u in url_infos if u.is_reachable)

    domain_count: dict[str, int] = {}
    for u in url_infos:
        if u.domain:
            domain_count[u.domain] = domain_count.get(u.domain, 0) + 1

    top_domains = sorted(
        domain_count.items(), key=lambda x: x[1], reverse=True
    )[:5]

    status_dist: dict[str, int] = {}
    for u in url_infos:
        if u.status_code is not None:
            bucket = f"{u.status_code // 100}xx"
            status_dist[bucket] = status_dist.get(bucket, 0) + 1

    return {
        "total": total,
        "valid_format": valid_format,
        "reachable": reachable,
        "unreachable": total - reachable,
        "top_domains": top_domains,
        "status_distribution": status_dist,
    }
