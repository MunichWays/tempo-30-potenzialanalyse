"""Test helpers for raster noise sources: a known noise world written as GeoTIFF."""

from pathlib import Path

import geopandas as gpd
import numpy as np
from PIL import Image
from PIL.TiffImagePlugin import ImageFileDirectory_v2
from shapely.geometry import box

from Model.NoiseLayer import METRIC_CRS
from Model.NoiseSourceConfig import NoiseSourceConfig

NODATA = -9999.0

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


def write_geotiff(path: Path, levels: np.ndarray, west: float, north: float, resolution: float = 10.0,
                  epsg: int = 25832, pixel_is_point: bool = False) -> None:
    """Float GeoTIFF with the georeference tags GDAL / ArcGIS write; NaN becomes the no-data value."""
    tags = ImageFileDirectory_v2()
    tags[33550] = (resolution, resolution, 0.0)
    tags.tagtype[33550] = 12                         # DOUBLE
    tags[33922] = (0.0, 0.0, 0.0, west, north, 0.0)
    tags.tagtype[33922] = 12
    tags[34735] = (1, 1, 0, 2, 1025, 0, 1, 2 if pixel_is_point else 1, 3072, 0, 1, epsg)
    tags.tagtype[34735] = 3                          # SHORT
    tags[42113] = str(int(NODATA))
    tags.tagtype[42113] = 2                          # ASCII
    data = np.where(np.isnan(levels), NODATA, levels).astype(np.float32)
    Image.fromarray(data, mode="F").save(path, tiffinfo=tags)


def write_noise_world(path: Path) -> Path:
    """``noise_world`` on a 10 m grid covering 3 x 3 km around the region."""
    x, y = np.meshgrid(689_000 + (np.arange(300) + 0.5) * 10, 5_332_000 - (np.arange(300) + 0.5) * 10)
    write_geotiff(path, noise_world(x, y), west=689_000, north=5_332_000)
    return path


def geotiff_source(path: Path, indicator: str = "lden") -> NoiseSourceConfig:
    return NoiseSourceConfig(indicator=indicator, type="geotiff", path=str(path), attribution="LfU-Test")
