from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

import httpx

from go_go_gazette.config import (
    BASE_URL,
    DEFAULT_BACKOFF_FACTOR,
    DEFAULT_REQUEST_DELAY,
    DEFAULT_RETRIES,
    DEFAULT_TIMEOUT,
    DEFAULT_USER_AGENT,
)


def new_client(
    base_url: str = BASE_URL,
    timeout: float = DEFAULT_TIMEOUT,
    user_agent: str = DEFAULT_USER_AGENT,
) -> httpx.Client:
    return httpx.Client(base_url=base_url, timeout=timeout, headers={"User-Agent": user_agent})


def post_json(
    client: httpx.Client,
    path: str,
    data: dict[str, str],
    *,
    retries: int = DEFAULT_RETRIES,
    backoff_factor: float = DEFAULT_BACKOFF_FACTOR,
    delay: float = DEFAULT_REQUEST_DELAY,
) -> Any:
    for attempt in range(1, retries + 1):
        try:
            response = client.post(path, data=data)
            response.raise_for_status()
            if delay:
                time.sleep(delay)
            return response.json()
        except Exception as exc:
            if attempt == retries:
                raise
            print(f"POST {path} failed (attempt {attempt}/{retries}): {exc}; retrying", file=sys.stderr)
            time.sleep(backoff_factor * (2 ** (attempt - 1)))


def download(
    client: httpx.Client,
    url: str,
    destination: Path,
    *,
    headers: dict[str, str] | None = None,
    data: dict[str, str] | None = None,
    retries: int = DEFAULT_RETRIES,
    backoff_factor: float = DEFAULT_BACKOFF_FACTOR,
    delay: float = DEFAULT_REQUEST_DELAY,
) -> None:
    for attempt in range(1, retries + 1):
        try:
            if data is None:
                response = client.get(url, headers=headers)
            else:
                response = client.post(url, headers=headers, data=data)
            response.raise_for_status()
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(response.content)
            if delay:
                time.sleep(delay)
            return
        except Exception as exc:
            if attempt == retries:
                raise
            print(f"Download {url} failed (attempt {attempt}/{retries}): {exc}; retrying", file=sys.stderr)
            time.sleep(backoff_factor * (2 ** (attempt - 1)))
