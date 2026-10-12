from __future__ import annotations

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

DEFAULT_USER_AGENT = "ai-news-digestor/0.1 (+https://local.dev)"


class HTTPFetchError(RuntimeError):
    pass


def build_async_client(timeout_seconds: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        follow_redirects=True,
        headers={"User-Agent": DEFAULT_USER_AGENT},
        timeout=httpx.Timeout(timeout_seconds),
    )


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, HTTPFetchError)),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
    stop=stop_after_attempt(3),
    reraise=True,
)
async def fetch_text(client: httpx.AsyncClient, url: str) -> str:
    response = await client.get(url)
    if response.status_code >= 400:
        raise HTTPFetchError(f"{url} returned HTTP {response.status_code}")
    return response.text


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, HTTPFetchError)),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
    stop=stop_after_attempt(2),
    reraise=True,
)
async def probe_url(client: httpx.AsyncClient, url: str) -> tuple[int, str]:
    response = await client.head(url)
    if response.status_code == 405:
        response = await client.get(url)
    if response.status_code >= 400:
        raise HTTPFetchError(f"{url} returned HTTP {response.status_code}")
    return response.status_code, response.headers.get("content-type", "")
