"""
Requests to the Overpass API, shared by all OSM retrievals.

The public servers are often overloaded (502 / 504, timeouts). Every request
therefore tries the servers in ``OVERPASS_SERVERS`` one after the other and
repeats the round with a growing pause. The environment variable
``OVERPASS_URL`` replaces the list (one URL or several, comma separated),
e.g. to use one server only or a local instance.
"""

import os
import time

import requests

# Public instances with worldwide, current data and area support
# (https://wiki.openstreetmap.org/wiki/Overpass_API#Public_Overpass_API_instances)
OVERPASS_SERVERS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
# Rounds over all servers, and the pause before each further round in seconds
ROUNDS = 4
PAUSES_S = (5, 15, 45)

HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Speed-limit-30-tool",
}


class OverpassQueryError(ValueError):
    """The server rejected the query itself (HTTP 400); other servers would too."""


class OverpassClient:
    @staticmethod
    def servers() -> list[str]:
        configured = os.environ.get("OVERPASS_URL", "")
        urls = [url.strip() for url in configured.split(",") if url.strip()]
        return urls or list(OVERPASS_SERVERS)

    @staticmethod
    def post(query: str, timeout: int) -> dict:
        """JSON answer of the first server that answers ``query``; RuntimeError if none does."""
        servers = OverpassClient.servers()
        for round_number in range(ROUNDS):
            if round_number:
                pause = PAUSES_S[min(round_number, len(PAUSES_S)) - 1]
                print(f"All Overpass servers failed, retrying in {pause}s ...")
                time.sleep(pause)
            for url in servers:
                try:
                    response = requests.post(url, data={"data": query}, timeout=timeout, headers=HEADERS)
                    if response.status_code == 400:
                        raise OverpassQueryError(f"Overpass rejected the query: {response.text[:300]}")
                    response.raise_for_status()
                    return response.json()
                except OverpassQueryError:
                    raise
                except (requests.exceptions.RequestException, ValueError) as exc:
                    # ValueError: an error page instead of JSON
                    print(f"Overpass request to {url} failed: {exc}")
        raise RuntimeError(f"Overpass failed on all servers ({', '.join(servers)})")
