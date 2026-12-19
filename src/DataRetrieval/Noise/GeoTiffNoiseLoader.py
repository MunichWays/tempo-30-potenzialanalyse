"""
Noise rasters from a local GeoTIFF with the level in dB(A) per cell (e.g. the
LfU Bayern agglomeration maps on request): one float band in EPSG:25832,
north-up, no-data cells marked by the GDAL no-data tag.

Read with Pillow, so no GDAL / rasterio is needed. Pillow decodes the whole
file (about 1.3 GB for all Bavarian agglomerations); the cut-out for the
region is cached by ``NoiseDataRetrieval``, so that happens only once.
"""

import math
from pathlib import Path

import geopandas as gpd
import numpy as np
from PIL import Image
from shapely.geometry.base import BaseGeometry

from Model.NoiseLayer import METRIC_CRS
from Model.NoiseRaster import NoiseRaster
from Model.NoiseSourceConfig import NoiseSourceConfig

REPO_ROOT = Path(__file__).resolve().parents[3]

# GeoTIFF tags (OGC GeoTIFF 1.1) and the GDAL no-data tag
MODEL_PIXEL_SCALE = 33550
MODEL_TIEPOINT = 33922
GEO_KEY_DIRECTORY = 34735
GDAL_NODATA = 42113
# GeoKeys
RASTER_TYPE = 1025           # 1 = PixelIsArea, 2 = PixelIsPoint
PROJECTED_CRS = 3072         # EPSG code of the projected CRS


class GeoTiffNoiseLoader:
    returns_raster = True
    cached = True       # cut-out per region, decoding the whole file is slow

    def load(self, source: NoiseSourceConfig, region_polygon: BaseGeometry) -> NoiseRaster:
        """Cells of the file inside the bounds of the region (WGS84 polygon)."""
        path = Path(source.path)
        if not path.is_absolute():
            path = REPO_ROOT / path
        print(f"Reading noise raster {path.name} ...")

        Image.MAX_IMAGE_PIXELS = None   # the files are large but trusted local data
        with Image.open(path) as image:
            if image.mode != "F":
                raise ValueError(f"{path.name}: expected one float band, got image mode {image.mode}")
            tags = image.tag_v2
            x_origin, y_origin, resolution = self.georeference(tags, path.name)
            nodata = tags.get(GDAL_NODATA)
            levels = np.asarray(image, dtype=np.float32)

        minx, miny, maxx, maxy = (
            gpd.GeoSeries([region_polygon], crs="EPSG:4326").to_crs(METRIC_CRS).total_bounds
        )
        height, width = levels.shape
        col0 = max(0, math.floor((minx - x_origin) / resolution))
        col1 = min(width, math.ceil((maxx - x_origin) / resolution))
        row0 = max(0, math.floor((y_origin - maxy) / resolution))
        row1 = min(height, math.ceil((y_origin - miny) / resolution))
        if col0 >= col1 or row0 >= row1:
            raise ValueError(f"{path.name} does not cover the region")

        cut = levels[row0:row1, col0:col1].copy()
        del levels
        if nodata is not None:
            cut[np.isclose(cut, float(str(nodata).strip("\x00 ")), rtol=1e-6)] = np.nan
        cut[~np.isfinite(cut) | (cut < 0)] = np.nan
        return NoiseRaster(cut, x_origin + col0 * resolution, y_origin - row0 * resolution, resolution)

    @staticmethod
    def georeference(tags, name: str) -> tuple[float, float, float]:
        """Western / northern edge and cell size of a north-up GeoTIFF in EPSG:25832."""
        scale, tiepoint, keys = tags.get(MODEL_PIXEL_SCALE), tags.get(MODEL_TIEPOINT), tags.get(GEO_KEY_DIRECTORY)
        if not scale or not tiepoint or not keys:
            raise ValueError(f"{name} is not a GeoTIFF (georeference tags missing)")
        if abs(scale[0] - scale[1]) > 1e-9:
            raise ValueError(f"{name}: cells must be square, got {scale[0]} x {scale[1]}")

        geo_keys = {keys[i]: keys[i + 3] for i in range(4, 4 + 4 * keys[3], 4) if keys[i + 1] == 0}
        epsg = geo_keys.get(PROJECTED_CRS)
        if f"EPSG:{epsg}" != METRIC_CRS:
            raise ValueError(f"{name}: expected {METRIC_CRS}, got EPSG:{epsg}; reproject the file first")

        resolution = float(scale[0])
        col, row, _, x, y, _ = tiepoint[:6]
        x_origin, y_origin = x - col * resolution, y + row * resolution
        if geo_keys.get(RASTER_TYPE) == 2:   # PixelIsPoint: tiepoint is the centre of the cell
            x_origin, y_origin = x_origin - resolution / 2, y_origin + resolution / 2
        return x_origin, y_origin, resolution
