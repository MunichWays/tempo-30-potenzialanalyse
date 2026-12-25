import time
from collections.abc import Callable
from typing import TypeVar

import requests

T = TypeVar("T")

ATTEMPTS = 4


def get_with_retry(url: str, params: dict, parse: Callable[[requests.Response], T], timeout: int) -> T:
    """
    GET ``url`` and ``parse`` the response. Network errors, HTTP errors and
    responses ``parse`` rejects (ValueError) are retried with backoff.
    """
    for attempt in range(ATTEMPTS):
        try:
            response = requests.get(url, params=params, timeout=timeout)
            response.raise_for_status()
            return parse(response)
        except (requests.exceptions.RequestException, ValueError) as exc:
            print(f"Attempt {attempt + 1} failed: {exc}")
            wait = min(60, 2 ** attempt)
            print(f"Retrying in {wait}s...")
            time.sleep(wait)
    raise RuntimeError(f"Download of noise data from {url} failed")
