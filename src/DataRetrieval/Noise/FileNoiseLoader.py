from pathlib import Path

import geopandas as gpd
from shapely.geometry.base import BaseGeometry

from Model.NoiseSourceConfig import NoiseSourceConfig

REPO_ROOT = Path(__file__).resolve().parents[3]


class FileNoiseLoader:
    """Noise contours or facade points from a local file (Shapefile, GeoPackage, ...)."""

    returns_raster = False
    cached = False      # the file is already local

    def load(self, source: NoiseSourceConfig, region_polygon: BaseGeometry) -> gpd.GeoDataFrame:
        """Raw features of the file inside the bounds of the region (WGS84 polygon)."""
        path = Path(source.path)
        if not path.is_absolute():
            path = REPO_ROOT / path
        raw = gpd.read_file(path, bbox=gpd.GeoSeries([region_polygon], crs="EPSG:4326"))
        if raw.crs is None:
            raw = raw.set_crs(source.crs)
        return raw
