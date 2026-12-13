"""Test helpers for WMS raster noise sources: a WMS rendering a known noise world."""

import io
from unittest.mock import Mock

import geopandas as gpd
import numpy as np
from PIL import Image
from shapely.geometry import box

from Model.NoiseLayer import METRIC_CRS
from Model.NoiseSourceConfig import NoiseSourceConfig

COLOR_MAP = (("#e2f2bf", 55.0), ("#cd463e", 65.0), ("#430a4a", 75.0))
RGB = {55.0: (226, 242, 191), 65.0: (205, 70, 62), 75.0: (67, 10, 74)}

# Region: a 1 km square (EPSG:25832) given to the retrieval in WGS84
REGION_METRIC = box(690_000, 5_330_000, 691_000, 5_331_000)
REGION_POLYGON = gpd.GeoSeries([REGION_METRIC], crs=METRIC_CRS).to_crs("EPSG:4326").iloc[0]


def noise_world(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Band of every point: 75 dB west of x=690200, 65 dB up to 690500, 55 dB up to 690800, else none."""
    level = np.full(x.shape, np.nan)
    level[x < 690_800] = 55.0
    level[x < 690_500] = 65.0
    level[x < 690_200] = 75.0
    return level


def cell_centres(raster) -> tuple[np.ndarray, np.ndarray]:
    height, width = raster.levels.shape
    xs = raster.x0 + (np.arange(width) + 0.5) * raster.resolution_m
    ys = raster.y0 - (np.arange(height) + 0.5) * raster.resolution_m
    return np.meshgrid(xs, ys)


def wms_source(indicator="lden") -> NoiseSourceConfig:
    return NoiseSourceConfig(
        indicator=indicator, type="wms_raster", url="https://wms.test/laerm",
        layer="roadlden", color_map=COLOR_MAP, resolution_m=10.0, attribution="LfU-Test",
    )


class WmsMock:
    """Renders ``noise_world`` as a classified PNG for every GetMap request."""

    def __init__(self, extra_color=None):
        self.requests = []
        self.extra_color = extra_color

    def __call__(self, url, params=None, timeout=None, **kwargs):
        self.requests.append(params)
        west, south, east, north = map(float, params["BBOX"].split(","))
        width, height = params["WIDTH"], params["HEIGHT"]
        xs = west + (np.arange(width) + 0.5) * (east - west) / width
        ys = north - (np.arange(height) + 0.5) * (north - south) / height
        levels = noise_world(*np.meshgrid(xs, ys))

        rgba = np.zeros((height, width, 4), dtype=np.uint8)
        for level, rgb in RGB.items():
            rgba[levels == level] = (*rgb, 255)
        if self.extra_color is not None:
            rgba[0, :] = (*self.extra_color, 255)

        buffer = io.BytesIO()
        Image.fromarray(rgba, "RGBA").save(buffer, format="PNG")
        response = Mock()
        response.raise_for_status = Mock()
        response.headers = {"Content-Type": "image/png"}
        response.content = buffer.getvalue()
        return response
