import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import numpy as np

from DataRetrieval.Noise.GeoTiffNoiseLoader import GeoTiffNoiseLoader
from Model.NoiseSourceConfig import NoiseSourceConfig

from .raster_mock import NODATA, REGION_POLYGON, cell_centres, write_geotiff

class GeoTiffNoiseLoaderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        # 3 x 3 km around the 1 km region square (690000-691000 / 5330000-5331000)
        x, y = np.meshgrid(689_000 + (np.arange(300) + 0.5) * 10, 5_332_000 - (np.arange(300) + 0.5) * 10)
        self.levels = np.where(x < 690_500, 55.0 + (x - 689_000) / 100, NODATA)

    def load(self, **kwargs):
        path = self.directory / "laerm.tif"
        write_geotiff(path, self.levels, west=689_000, north=5_332_000, **kwargs)
        source = NoiseSourceConfig(indicator="lden", type="geotiff", path=str(path))
        return GeoTiffNoiseLoader().load(source, REGION_POLYGON)

    def test_region_is_cut_out_with_exact_levels(self):
        raster = self.load()

        self.assertEqual(raster.resolution_m, 10.0)
        west, east, south, north = raster.extent
        self.assertLessEqual(west, 690_000)
        self.assertGreaterEqual(east, 691_000)
        self.assertLess(east - west, 1_200)          # cut out, not the whole file
        self.assertLess(north - south, 1_200)
        x, y = cell_centres(raster)
        expected = np.where(x < 690_500, 55.0 + (x - 689_000) / 100, np.nan)
        np.testing.assert_allclose(raster.levels, expected, rtol=1e-6)
        self.assertTrue(np.isnan(raster.levels).any())   # no-data cells are NaN

    def test_pixel_is_point_shifts_the_grid_by_half_a_cell(self):
        area = self.load()
        point = self.load(pixel_is_point=True)
        self.assertEqual((point.x0 - area.x0, point.y0 - area.y0), (-5.0, 5.0))

    def test_other_crs_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "EPSG:25833"):
            self.load(epsg=25833)

    def test_file_outside_the_region_is_rejected(self):
        path = self.directory / "weit.tif"
        write_geotiff(path, self.levels, west=600_000, north=5_500_000)
        source = NoiseSourceConfig(indicator="lden", type="geotiff", path=str(path))
        with self.assertRaisesRegex(ValueError, "does not cover"):
            GeoTiffNoiseLoader().load(source, REGION_POLYGON)


if __name__ == "__main__":
    unittest.main()
