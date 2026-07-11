"""Shared connector plumbing: one async HTTP client, timeouts, retries, errors."""
import asyncio
import logging
from typing import Any, Dict, Optional

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class ConnectorError(Exception):
    """Upstream failed. The service degrades gracefully and reports an evidence gap."""


class ConnectorSkipped(Exception):
    """Connector not applicable to this request, or not configured."""


_client: Optional[httpx.AsyncClient] = None


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        s = get_settings()
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(s.upstream_timeout_seconds),
            headers={"User-Agent": f"{s.user_agent} (mailto:{s.contact_email})"},
            follow_redirects=True,
        )
    return _client


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


async def fetch_json(
    url: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    method: str = "GET",
    json_body: Any = None,
    headers: Optional[Dict[str, str]] = None,
    retries: int = 2,
) -> Any:
    client = get_client()
    last: Optional[Exception] = None

    for attempt in range(retries + 1):
        try:
            resp = await client.request(
                method, url, params=params, json=json_body, headers=headers
            )
            if resp.status_code == 429:
                wait = float(resp.headers.get("Retry-After", 2 ** attempt))
                logger.warning("Rate limited by %s; sleeping %.1fs", url, wait)
                await asyncio.sleep(min(wait, 5))
                last = ConnectorError("rate limited")
                continue
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPError, ValueError) as exc:  # ValueError = bad JSON
            last = exc
            logger.warning("Upstream %s attempt %d failed: %s", url, attempt + 1, exc)
            if attempt < retries:
                await asyncio.sleep(0.5 * (2 ** attempt))

    raise ConnectorError(str(last))
