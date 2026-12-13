from dataclasses import dataclass

import numpy as np
import shapely
from shapely.geometry.base import BaseGeometry


@dataclass
class NoiseRaster:
    """
    Noise levels on a regular grid in EPSG:25832: ``levels[row, col]`` is the
    lower bound of the band in dB(A) (NaN = no data); row 0 is the northern
    edge ``y0``, column 0 the western edge ``x0``.
    """
    levels: np.ndarray
    x0: float
    y0: float
    resolution_m: float

    @property
    def extent(self) -> tuple[float, float, float, float]:
        """(west, east, south, north), as used by matplotlib's imshow."""
        height, width = self.levels.shape
        return (
            self.x0, self.x0 + width * self.resolution_m,
            self.y0 - height * self.resolution_m, self.y0,
        )

    @property
    def cell_count(self) -> int:
        return int(np.count_nonzero(~np.isnan(self.levels)))

    def cell_indices(self, x, y) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Row / column of the cells containing (x, y), and which points are on the grid."""
        col = np.floor((np.asarray(x) - self.x0) / self.resolution_m).astype(np.int64)
        row = np.floor((self.y0 - np.asarray(y)) / self.resolution_m).astype(np.int64)
        height, width = self.levels.shape
        inside = (row >= 0) & (row < height) & (col >= 0) & (col < width)
        return row, col, inside

    def levels_at(self, x, y) -> np.ndarray:
        """Level of the cell containing each point (x, y); NaN off the grid or without data."""
        row, col, inside = self.cell_indices(x, y)
        values = np.full(len(row), np.nan)
        values[inside] = self.levels[row[inside], col[inside]]
        return values

    def clipped_to(self, polygon: BaseGeometry) -> "NoiseRaster":
        """Copy with every cell whose centre lies outside ``polygon`` set to NaN."""
        height, width = self.levels.shape
        xs = self.x0 + (np.arange(width) + 0.5) * self.resolution_m
        ys = self.y0 - (np.arange(height) + 0.5) * self.resolution_m
        shapely.prepare(polygon)
        levels = self.levels.copy()
        for row, y in enumerate(ys):
            outside = ~shapely.contains_xy(polygon, xs, np.full(width, y))
            levels[row, outside] = np.nan
        return NoiseRaster(levels, self.x0, self.y0, self.resolution_m)

    def combined_with(self, other: "NoiseRaster") -> "NoiseRaster":
        """Cell-wise maximum of two rasters on the same grid."""
        if (self.levels.shape, self.x0, self.y0, self.resolution_m) != (
            other.levels.shape, other.x0, other.y0, other.resolution_m
        ):
            raise ValueError("Noise rasters of one indicator must use the same grid")
        return NoiseRaster(np.fmax(self.levels, other.levels), self.x0, self.y0, self.resolution_m)
