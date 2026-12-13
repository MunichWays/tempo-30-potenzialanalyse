"""
Noise exposure of one indicator in a region: what the retrieval delivers and
the annotation, export and map read, independent of where the data comes from
(see ``DataRetrieval.Noise.NoiseDataRetrieval``).

All geometries and grids are in EPSG:25832; levels are in dB(A), the lower
bound of the 5 dB band for banded data.
"""

from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
import shapely

from Model.NoiseRaster import NoiseRaster

METRIC_CRS = "EPSG:25832"

# Kinds of noise data (NoiseLayer.kind)
POLYGON = "polygon"     # contour polygons (isophone bands)
POINT = "point"         # facade level points
RASTER = "raster"       # classified grid (NoiseRaster)


def _empty_features() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({"level_db": []}, geometry=[], crs=METRIC_CRS)


@dataclass
class NoiseLayer:
    """All noise data of one indicator (lden / lnight) inside a region."""
    indicator: str
    features: gpd.GeoDataFrame = field(default_factory=_empty_features)  # level_db, geometry
    kind: str = POLYGON             # POLYGON | POINT | RASTER
    attribution: str | None = None
    raster: NoiseRaster | None = None   # only for RASTER

    @property
    def size(self) -> int:
        """Number of features, or of raster cells with data."""
        return self.raster.cell_count if self.raster is not None else len(self.features)

    def levels_at(self, points: np.ndarray) -> np.ndarray:
        """
        Level in dB(A) at each point (array of shapely Points, EPSG:25832):
        the raster cell or the loudest contour containing it; NaN where the
        map has no value. Only area-based data (RASTER, POLYGON) covers
        arbitrary points; facade level points do not.
        """
        if self.kind == RASTER:
            return self.raster.levels_at(shapely.get_x(points), shapely.get_y(points))
        if self.kind == POLYGON:
            samples = gpd.GeoDataFrame(geometry=points, crs=METRIC_CRS)
            joined = gpd.sjoin(samples, self.features[["level_db", "geometry"]], predicate="within")
            return joined.groupby(level=0)["level_db"].max().reindex(samples.index).to_numpy()
        raise ValueError(f"Noise levels can only be read from area-based data, not from {self.kind} data")
