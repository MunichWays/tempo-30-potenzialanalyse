"""
Retrieval of strategic noise map data (EU Environmental Noise Directive,
2002/49/EC) for a region.

There is no uniform nationwide download in Germany: every federal state or
agglomeration publishes its noise maps differently. The sources of a region are
therefore configured in its YAML file (see ``NoiseSourceConfig``). Two kinds of
data are supported:

* noise contour polygons (isophone bands, e.g. "65-70" dB(A)), and
* facade level points (e.g. Berlin: Lden / Lnight at the building facades).

Every source is normalised to a GeoDataFrame in EPSG:25832 with one numeric
column ``level_db`` (lower bound of the band, or the point level) and clipped
to the region polygon. WFS downloads are cached in ``noise_cache/``.
"""

import hashlib
import json
import math
import re
import time
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry.base import BaseGeometry

from RegionDefinition import NoiseSourceConfig, RegionDefinition

METRIC_CRS = "EPSG:25832"
REPO_ROOT = Path(__file__).resolve().parents[2]

POLYGON = "polygon"
POINT = "point"

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


@dataclass
class NoiseLayer:
    """All noise data of one indicator (lden / lnight) inside a region."""
    indicator: str
    features: gpd.GeoDataFrame      # columns: level_db, geometry (EPSG:25832)
    kind: str                       # POLYGON | POINT
    attribution: str | None = None


def parse_level(value, value_map: dict[str, float] | None = None) -> float:
    """
    Convert a noise level or band label to the lower bound in dB(A).

    Numbers are returned unchanged. Band labels like "65-70", ">= 75" or
    "55 - 60 dB(A)" return their first number; "< 55" returns the band below
    (50). With a ``value_map`` (class code -> dB) only mapped codes are valid.
    """
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return math.nan

    if value_map:
        key = str(int(value)) if isinstance(value, float) and value.is_integer() else str(value).strip()
        return float(value_map[key]) if key in value_map else math.nan

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)

    text = str(value).strip()
    match = _NUMBER.search(text)
    if match is None:
        return math.nan
    number = float(match.group().replace(",", "."))
    return number - 5.0 if text.startswith("<") else number


class NoiseDataRetrieval:
    def __init__(
        self,
        cache_dir: str | Path = "./noise_cache",
        timeout: int = 120,
        page_size: int = 10_000,
    ):
        self.cache_dir = Path(cache_dir)
        self.timeout = timeout
        self.page_size = page_size

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def fetch_for_region(
        self,
        region: RegionDefinition,
        region_polygon: BaseGeometry,
    ) -> dict[str, NoiseLayer]:
        """
        Noise data per indicator inside ``region_polygon`` (WGS84). Several
        sources of one indicator (e.g. major roads and agglomeration) are merged.
        """
        clip_area = gpd.GeoSeries([region_polygon], crs="EPSG:4326").to_crs(METRIC_CRS)
        per_indicator: dict[str, list[tuple[gpd.GeoDataFrame, str, str | None]]] = {}

        for source in region.noise:
            features = self.load_source(region, source, region_polygon)
            features = gpd.clip(features, clip_area).reset_index(drop=True)
            print(f"Noise {source.indicator}: {len(features):,} features from {source.layer or source.path}")
            per_indicator.setdefault(source.indicator, []).append(
                (features, self._kind(features), source.attribution)
            )

        layers = {}
        for indicator, parts in per_indicator.items():
            kinds = {kind for features, kind, _ in parts if not features.empty}
            if len(kinds) > 1:
                raise ValueError(
                    f"Noise sources for {indicator} mix polygons and points; use one kind per indicator"
                )
            features = pd.concat([features for features, _, _ in parts], ignore_index=True)
            attributions = [attribution for _, _, attribution in parts if attribution]
            layers[indicator] = NoiseLayer(
                indicator=indicator,
                features=gpd.GeoDataFrame(features, geometry="geometry", crs=METRIC_CRS),
                kind=kinds.pop() if kinds else POLYGON,
                attribution="; ".join(dict.fromkeys(attributions)) or None,
            )
        return layers

    def load_source(
        self,
        region: RegionDefinition,
        source: NoiseSourceConfig,
        region_polygon: BaseGeometry,
    ) -> gpd.GeoDataFrame:
        """Normalised (level_db, EPSG:25832) but unclipped features of one source."""
        if source.type == "file":
            path = Path(source.path)
            if not path.is_absolute():
                path = REPO_ROOT / path
            bbox = gpd.GeoSeries([region_polygon], crs="EPSG:4326")
            raw = gpd.read_file(path, bbox=bbox)
            if raw.crs is None:
                raw = raw.set_crs(source.crs)
            return self.normalize(raw, source)

        cache_file = self.cache_dir / f"{region.key}_{source.indicator}_{self._source_hash(source)}.gpkg"
        if cache_file.exists():
            print(f"Using cached noise data {cache_file.name}")
            return gpd.read_file(cache_file)

        features = self.normalize(self.download_wfs(source, region_polygon), source)
        if not features.empty:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            features.to_file(cache_file, driver="GPKG")
        return features

    def download_wfs(self, source: NoiseSourceConfig, region_polygon: BaseGeometry) -> gpd.GeoDataFrame:
        """All features of a WFS layer inside the bounds of the region (paged GetFeature)."""
        minx, miny, maxx, maxy = (
            gpd.GeoSeries([region_polygon], crs="EPSG:4326").to_crs(source.crs).total_bounds
        )
        params = {
            "SERVICE": "WFS",
            "VERSION": "2.0.0",
            "REQUEST": "GetFeature",
            "TYPENAMES": source.layer,
            "OUTPUTFORMAT": "application/json",
            "SRSNAME": source.crs,
            "COUNT": self.page_size,
        }
        if source.geometry_field:
            params["PROPERTYNAME"] = f"{source.value_field},{source.geometry_field}"

        if source.cql_filter:
            # BBOX and CQL_FILTER are mutually exclusive in GeoServer
            spatial = (
                f"BBOX({source.geometry_field},{minx},{miny},{maxx},{maxy}) AND "
                if source.geometry_field else ""
            )
            params["CQL_FILTER"] = f"{spatial}({source.cql_filter})"
        else:
            epsg = source.crs.split(":")[-1]
            params["BBOX"] = f"{minx},{miny},{maxx},{maxy},urn:ogc:def:crs:EPSG::{epsg}"

        print(f"Downloading noise data {source.layer} ...")
        features = []
        start = 0
        while True:
            page = self._get_json(source.url, {**params, "STARTINDEX": start})
            page_features = page.get("features", [])
            features.extend(page_features)
            start += len(page_features)
            matched = page.get("numberMatched")
            if len(page_features) < self.page_size or (
                isinstance(matched, int) and start >= matched
            ):
                break
            print(f"  {start:,} / {matched if isinstance(matched, int) else '?'} features")

        if not features:
            return gpd.GeoDataFrame({source.value_field: []}, geometry=[], crs=source.crs)
        return gpd.GeoDataFrame.from_features(features, crs=source.crs)

    @staticmethod
    def normalize(raw: gpd.GeoDataFrame, source: NoiseSourceConfig) -> gpd.GeoDataFrame:
        """Reduce to ``level_db`` + geometry in EPSG:25832; polygons are dissolved per band."""
        if source.value_field not in raw.columns:
            raise ValueError(
                f"Noise source {source.layer or source.path} has no field '{source.value_field}'"
            )

        value_map = dict(source.value_map) or None
        levels = raw[source.value_field].map(lambda value: parse_level(value, value_map))
        features = gpd.GeoDataFrame(
            {"level_db": levels.astype(float)}, geometry=raw.geometry, crs=raw.crs
        )
        features = features[features["level_db"].notna() & features.geometry.notna()]
        features = features[~features.geometry.is_empty].to_crs(METRIC_CRS)

        if NoiseDataRetrieval._kind(features) == POLYGON:
            features["geometry"] = features.geometry.make_valid()
            features = features.dissolve(by="level_db", as_index=False)

        return features[["level_db", "geometry"]].reset_index(drop=True)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _kind(features: gpd.GeoDataFrame) -> str:
        if features.empty:
            return POLYGON
        return POINT if features.geom_type.str.contains("Point").all() else POLYGON

    @staticmethod
    def _source_hash(source: NoiseSourceConfig) -> str:
        identity = json.dumps(
            [source.url, source.layer, source.value_field, source.cql_filter,
             source.crs, list(source.value_map)],
        )
        return hashlib.sha1(identity.encode("utf-8")).hexdigest()[:8]

    def _get_json(self, url: str, params: dict) -> dict:
        for attempt in range(4):
            try:
                response = requests.get(url, params=params, timeout=self.timeout)
                response.raise_for_status()
                return response.json()
            except (requests.exceptions.RequestException, ValueError) as exc:
                print(f"Attempt {attempt + 1} failed: {exc}")
                wait = min(60, 2 ** attempt)
                print(f"Retrying in {wait}s...")
                time.sleep(wait)
        raise RuntimeError(f"Download of noise data from {url} failed")
