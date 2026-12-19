"""Shared helpers for the two noise steps: streets, buildings and noise layers in EPSG:25832."""

import geopandas as gpd
import numpy as np
from shapely.geometry import LineString, Point, box

from BuildingNoise import BuildingNoise
from Model.NoiseLayer import METRIC_CRS, POINT, POLYGON, RASTER, NoiseLayer
from Model.NoiseRaster import NoiseRaster
from SegmentNoise import SegmentNoise


def streets(*lines) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {"osm_id": list(range(1, len(lines) + 1)), "name": [f"Straße {i + 1}" for i in range(len(lines))]},
        geometry=list(lines), crs=METRIC_CRS,
    )


def buildings(*polygons) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({"osm_id": range(len(polygons))}, geometry=list(polygons), crs=METRIC_CRS)


def contours(*bands, indicator="lden") -> NoiseLayer:
    """bands: (level_db, polygon)"""
    features = gpd.GeoDataFrame(
        {"level_db": [level for level, _ in bands]},
        geometry=[polygon for _, polygon in bands],
        crs=METRIC_CRS,
    )
    return NoiseLayer(indicator, features, POLYGON)


def facade_points(indicator, *points) -> NoiseLayer:
    """points: (level_db, x, y)"""
    features = gpd.GeoDataFrame(
        {"level_db": [level for level, _, _ in points]},
        geometry=[Point(x, y) for _, x, y in points],
        crs=METRIC_CRS,
    )
    return NoiseLayer(indicator, features, POINT)


def raster_layer(indicator="lnight") -> NoiseLayer:
    """10 m grid x 0..200, y -50..100: 70 dB up to 20 m north of the street, 60 dB up to 40 m;
    the cells at x 100..120 / y 20..40 carry no value."""
    levels = np.full((15, 20), np.nan, dtype=np.float32)
    y_centres = 100 - (np.arange(15) + 0.5) * 10
    levels[(y_centres > -20) & (y_centres < 20)] = 70.0
    levels[(y_centres > 20) & (y_centres < 40)] = 60.0
    levels[(y_centres > 20) & (y_centres < 40), 10:12] = np.nan
    return NoiseLayer(indicator, kind=RASTER, raster=NoiseRaster(levels, 0.0, 100.0, 10.0))


def evaluate(street_gdf, layers, building_gdf):
    """Both steps: levels per building, then assigned to the segments."""
    return SegmentNoise.assign(street_gdf, BuildingNoise.from_layers(layers, building_gdf))


# A street along y=0 from x=0 to x=200. Its loud zone reaches 25 m to the north;
# beyond that a quieter band, and nothing behind the first row of houses.
STREET = LineString([(0, 0), (200, 0)])
LOUD_ZONE = contours(
    (70.0, box(-50, -25, 250, 25)),
    (60.0, box(-50, 25, 250, 45)),
)
