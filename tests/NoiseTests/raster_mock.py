"""Test helpers for raster noise sources: a known noise world written as GeoTIFF."""

from pathlib import Path

import geopandas as gpd
import numpy as np
from shapely.geometry import box

from Model.NoiseLayer import METRIC_CRS
from Model.NoiseSourceConfig import NoiseSourceConfig

from tests.verified.support.geotiff_mock import NODATA, write_geotiff

# Region: a 1 km square (EPSG:25832) given to the retrieval in WGS84
REGION_METRIC = box(690_000, 5_330_000, 691_000, 5_331_000)
REGION_POLYGON = gpd.GeoSeries([REGION_METRIC], crs=METRIC_CRS).to_crs("EPSG:4326").iloc[0]


def noise_world(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Level of every point: 75 dB west of x=690200, 65 dB up to 690500, 55 dB up to 690800, else none."""
    level = np.full(np.shape(x), np.nan)
    level[x < 690_800] = 55.0
    level[x < 690_500] = 65.0
    level[x < 690_200] = 75.0
    return level


def cell_centres(raster) -> tuple[np.ndarray, np.ndarray]:
    height, width = raster.levels.shape
    xs = raster.x0 + (np.arange(width) + 0.5) * raster.resolution_m
    ys = raster.y0 - (np.arange(height) + 0.5) * raster.resolution_m
    return np.meshgrid(xs, ys)


def write_noise_world(path: Path) -> Path:
    """``noise_world`` on a 10 m grid covering 3 x 3 km around the region."""
    x, y = np.meshgrid(689_000 + (np.arange(300) + 0.5) * 10, 5_332_000 - (np.arange(300) + 0.5) * 10)
    write_geotiff(path, noise_world(x, y), west=689_000, north=5_332_000)
    return path


def geotiff_source(path: Path, indicator: str = "lden") -> NoiseSourceConfig:
    return NoiseSourceConfig(indicator=indicator, type="geotiff", path=str(path), attribution="LfU-Test")
