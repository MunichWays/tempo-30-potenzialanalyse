from datetime import datetime, timezone
from typing import Tuple
import hashlib
from pathlib import Path
import json

from Model.RegionDefinition import RegionDefinition

class OSMDataCache:
    def __init__(self, datatype, cache_dir: str = "./overpass_cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.datatype = datatype

    def load_file_from_cache(self, region_definition):
        cache_file = self._cache_path(region_definition)

        if cache_file.exists():
            with open(cache_file, "r", encoding="utf-8") as f:
                return json.load(f)
        
        return None

    def _cache_path(self : str, region_definition: RegionDefinition) -> Path:
        return self.cache_dir / f"{self.datatype}_{region_definition.key}.json"
    
    # ------------------------------------------------------------------
    # Age of the cached data: data that changes rarely (buildings) is only
    # queried again after some time, not on every run
    # ------------------------------------------------------------------
    FETCHED_AT = "fetched_at"

    @staticmethod
    def stamp(data: dict) -> dict:
        """``data`` with the current time as fetch time (stored along with it)."""
        return {**data, OSMDataCache.FETCHED_AT: datetime.now(timezone.utc).isoformat()}

    def age_days(self, data: dict, region_definition: RegionDefinition) -> float:
        """Days since ``data`` (as loaded from the cache) was fetched; without a fetch time the file date counts."""
        fetched_at = data.get(self.FETCHED_AT)
        if fetched_at:
            fetched = datetime.fromisoformat(fetched_at)
        else:
            fetched = datetime.fromtimestamp(self._cache_path(region_definition).stat().st_mtime, timezone.utc)
        return (datetime.now(timezone.utc) - fetched).total_seconds() / 86400

    def store_data(self, data, region_definition):
        cache_file = self._cache_path(region_definition)
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(data, f)

    # ------------------------------------------------------------------
    # Tiles of a region queried piece by piece: every tile is kept as soon
    # as it arrived, so an aborted run only repeats the missing tiles
    # ------------------------------------------------------------------
    def _tile_dir(self, region_definition: RegionDefinition) -> Path:
        return self.cache_dir / f"{self.datatype}_{region_definition.key}_tiles"

    def _tile_path(self, region_definition: RegionDefinition, tile: Tuple[float, float, float, float]) -> Path:
        return self._tile_dir(region_definition) / ("_".join(f"{value:.6f}" for value in tile) + ".json")

    def load_tile(
        self,
        region_definition: RegionDefinition,
        tile: Tuple[float, float, float, float],
        max_age_days: float | None = None,
    ):
        """A cached tile, or None if there is none (or it is older than ``max_age_days``)."""
        tile_file = self._tile_path(region_definition, tile)
        if tile_file.exists():
            if max_age_days is not None:
                age = datetime.now().timestamp() - tile_file.stat().st_mtime
                if age > max_age_days * 86400:
                    return None
            with open(tile_file, "r", encoding="utf-8") as f:
                return json.load(f)
        return None

    def store_tile(self, data, region_definition: RegionDefinition, tile: Tuple[float, float, float, float]):
        tile_file = self._tile_path(region_definition, tile)
        tile_file.parent.mkdir(parents=True, exist_ok=True)
        with open(tile_file, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def clear_tiles(self, region_definition: RegionDefinition):
        tile_dir = self._tile_dir(region_definition)
        if tile_dir.is_dir():
            for tile_file in tile_dir.glob("*.json"):
                tile_file.unlink()
            tile_dir.rmdir()