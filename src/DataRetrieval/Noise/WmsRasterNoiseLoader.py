"""
Classified noise rasters that are only published as WMS map images (e.g. LfU
Bayern). The images are requested in EPSG:25832 and every legend colour is
translated back to its band; the map is a grid with exactly one colour per
band, so nothing is lost.
"""

import io
import math

import geopandas as gpd
import numpy as np
from PIL import Image
from shapely.geometry.base import BaseGeometry

from DataRetrieval.Noise.HttpRetry import get_with_retry
from Model.NoiseLayer import METRIC_CRS
from Model.NoiseRaster import NoiseRaster
from Model.NoiseSourceConfig import NoiseSourceConfig

# Maximum width / height of one WMS GetMap request in pixels
WMS_TILE_PX = 2000


class WmsRasterNoiseLoader:
    returns_raster = True
    cached = True

    def __init__(self, timeout: int = 120):
        self.timeout = timeout

    def load(self, source: NoiseSourceConfig, region_polygon: BaseGeometry) -> NoiseRaster:
        """
        Raster covering the bounds of the region (WGS84 polygon): PNG tiles in
        EPSG:25832 on a grid snapped to ``resolution_m``, legend colours
        decoded to dB(A) bands.
        """
        res = source.resolution_m
        minx, miny, maxx, maxy = (
            gpd.GeoSeries([region_polygon], crs="EPSG:4326").to_crs(METRIC_CRS).total_bounds
        )
        x0 = math.floor(minx / res) * res
        y0 = math.ceil(maxy / res) * res
        width = math.ceil((maxx - x0) / res)
        height = math.ceil((y0 - miny) / res)
        levels = np.full((height, width), np.nan, dtype=np.float32)
        colors = {int(color[1:], 16): level for color, level in source.color_map}

        tiles = [
            (row, col)
            for row in range(0, height, WMS_TILE_PX)
            for col in range(0, width, WMS_TILE_PX)
        ]
        print(f"Downloading noise raster {source.layer} ({width} x {height} px, {len(tiles)} tiles) ...")
        unknown = opaque = 0
        for row, col in tiles:
            tile_h = min(WMS_TILE_PX, height - row)
            tile_w = min(WMS_TILE_PX, width - col)
            west, north = x0 + col * res, y0 - row * res
            params = {
                "SERVICE": "WMS",
                "VERSION": "1.3.0",
                "REQUEST": "GetMap",
                "LAYERS": source.layer,
                "STYLES": "",
                "CRS": METRIC_CRS,
                "BBOX": f"{west},{north - tile_h * res},{west + tile_w * res},{north}",
                "WIDTH": tile_w,
                "HEIGHT": tile_h,
                "FORMAT": "image/png",
                "TRANSPARENT": "TRUE",
            }
            content = get_with_retry(source.url, params, self._image_content, self.timeout)
            tile, tile_unknown, tile_opaque = self.decode_classified_image(content, colors)
            if tile.shape != (tile_h, tile_w):
                raise ValueError(f"WMS returned {tile.shape[::-1]} px instead of {(tile_w, tile_h)}")
            levels[row:row + tile_h, col:col + tile_w] = tile
            unknown += tile_unknown
            opaque += tile_opaque

        if opaque and unknown / opaque > 0.01:
            print(
                f"WARNING: {unknown / opaque:.1%} of the coloured pixels of {source.layer} "
                "match no colour of color_map; check the legend"
            )
        return NoiseRaster(levels, x0, y0, res)

    @staticmethod
    def decode_classified_image(
        content: bytes,
        colors: dict[int, float],
    ) -> tuple[np.ndarray, int, int]:
        """
        Levels of a classified map image (colour 0xRRGGBB -> dB(A)); transparent
        and unknown colours become NaN. Also returns the number of unknown and
        of opaque pixels.
        """
        rgba = np.asarray(Image.open(io.BytesIO(content)).convert("RGBA"))
        key = (
            (rgba[..., 0].astype(np.int32) << 16)
            | (rgba[..., 1].astype(np.int32) << 8)
            | rgba[..., 2].astype(np.int32)
        )
        opaque = rgba[..., 3] > 0
        levels = np.full(key.shape, np.nan, dtype=np.float32)
        for color, level in colors.items():
            levels[opaque & (key == color)] = level
        unknown = int(np.count_nonzero(opaque & np.isnan(levels)))
        return levels, unknown, int(np.count_nonzero(opaque))

    @staticmethod
    def _image_content(response) -> bytes:
        content_type = response.headers.get("Content-Type", "")
        if not content_type.startswith("image/"):
            # WMS errors come back as XML service exceptions with status 200
            raise ValueError(f"WMS answered with {content_type or 'no image'}: {response.text[:200]}")
        return response.content
