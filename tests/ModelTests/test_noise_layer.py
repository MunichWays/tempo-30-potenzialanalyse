import math
import unittest

import geopandas as gpd
import numpy as np
from shapely.geometry import Point, box

from Model.NoiseLayer import METRIC_CRS, POINT, POLYGON, RASTER, NoiseLayer
from Model.NoiseRaster import NoiseRaster


def points(*coords) -> np.ndarray:
    return np.array([Point(x, y) for x, y in coords], dtype=object)


class LevelsAtTests(unittest.TestCase):
    def test_raster_returns_the_level_of_the_containing_cell(self):
        # 2 x 2 cells of 10 m, north-west corner at (0, 20)
        levels = np.array([[55.0, np.nan], [65.0, 75.0]], dtype=np.float32)
        layer = NoiseLayer("lden", kind=RASTER, raster=NoiseRaster(levels, 0.0, 20.0, 10.0))

        values = layer.levels_at(points((5, 15), (15, 15), (5, 5), (15, 5), (25, 5)))

        self.assertEqual(values[[0, 2, 3]].tolist(), [55.0, 65.0, 75.0])
        self.assertTrue(math.isnan(values[1]))      # cell without data
        self.assertTrue(math.isnan(values[4]))      # off the grid

    def test_contours_return_the_loudest_containing_band(self):
        contours = gpd.GeoDataFrame(
            {"level_db": [55.0, 65.0]}, geometry=[box(0, 0, 100, 100), box(0, 0, 50, 50)], crs=METRIC_CRS,
        )
        layer = NoiseLayer("lden", contours, POLYGON)

        values = layer.levels_at(points((25, 25), (75, 75), (200, 200)))

        self.assertEqual(values[:2].tolist(), [65.0, 55.0])
        self.assertTrue(math.isnan(values[2]))

    def test_facade_points_cannot_be_read_at_arbitrary_points(self):
        facades = gpd.GeoDataFrame({"level_db": [70.0]}, geometry=[Point(0, 0)], crs=METRIC_CRS)
        with self.assertRaises(ValueError):
            NoiseLayer("lden", facades, POINT).levels_at(points((0, 0)))


if __name__ == "__main__":
    unittest.main()
