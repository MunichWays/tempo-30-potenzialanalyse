"""
Normalisation of vector noise data (WFS, files) to the common format:
``level_db`` (lower bound of the band, or the point level) + geometry in
EPSG:25832, contour polygons dissolved per band.
"""

import math
import re

import geopandas as gpd

from Model.NoiseLayer import METRIC_CRS, POINT, POLYGON
from Model.NoiseSourceConfig import NoiseSourceConfig

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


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


def vector_kind(features: gpd.GeoDataFrame) -> str:
    """POINT for facade level points, otherwise POLYGON (contours)."""
    if features.empty:
        return POLYGON
    return POINT if features.geom_type.str.contains("Point").all() else POLYGON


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

    if vector_kind(features) == POLYGON:
        features["geometry"] = features.geometry.make_valid()
        features = features.dissolve(by="level_db", as_index=False)

    return features[["level_db", "geometry"]].reset_index(drop=True)
