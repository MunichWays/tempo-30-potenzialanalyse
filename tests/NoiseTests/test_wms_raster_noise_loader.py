import contextlib
import io
import unittest
from unittest.mock import Mock, patch

import numpy as np

from DataRetrieval.Noise import WmsRasterNoiseLoader as loader_module
from DataRetrieval.Noise.WmsRasterNoiseLoader import WmsRasterNoiseLoader
from Model.NoiseLayer import METRIC_CRS

from .wms_mock import REGION_POLYGON, WmsMock, cell_centres, noise_world, wms_source


class WmsRasterNoiseLoaderTests(unittest.TestCase):
    def setUp(self):
        self.loader = WmsRasterNoiseLoader()
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))
        self.enterContext(patch.object(loader_module, "WMS_TILE_PX", 40))

    def load(self, wms):
        with patch("requests.get", side_effect=wms), patch("time.sleep"):
            return self.loader.load(wms_source(), REGION_POLYGON)

    def test_tiles_on_a_snapped_grid_are_decoded_to_bands(self):
        wms = WmsMock()

        raster = self.load(wms)

        self.assertGreater(len(wms.requests), 1)
        self.assertTrue(all(r["CRS"] == METRIC_CRS for r in wms.requests))
        self.assertEqual(raster.resolution_m, 10.0)
        self.assertEqual((raster.x0 % 10, raster.y0 % 10), (0, 0))
        # Not clipped: every cell of the bounds carries the band of the world
        np.testing.assert_array_equal(raster.levels, noise_world(*cell_centres(raster)))

    def test_unknown_colours_are_reported(self):
        raster = self.load(WmsMock(extra_color=(1, 2, 3)))

        self.assertIn("match no colour of color_map", self.output.getvalue())
        self.assertGreater(raster.cell_count, 0)

    def test_service_exception_is_an_error(self):
        def exception(url, params=None, timeout=None, **kwargs):
            response = Mock()
            response.raise_for_status = Mock()
            response.headers = {"Content-Type": "text/xml"}
            response.text = "<ServiceExceptionReport>Layer not defined</ServiceExceptionReport>"
            return response

        with self.assertRaises(RuntimeError):
            self.load(exception)


if __name__ == "__main__":
    unittest.main()
