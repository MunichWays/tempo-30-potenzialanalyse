"""
NoiseDataRetrieval: loader choice, normalisation, cache, clipping and the
merging of sources per indicator. The loaders themselves are tested in
test_wfs_noise_loader / test_geotiff_noise_loader.
"""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import geopandas as gpd
import numpy as np
from shapely.geometry import Point, box

from DataRetrieval.Noise.FileNoiseLoader import FileNoiseLoader
from DataRetrieval.Noise.GeoTiffNoiseLoader import GeoTiffNoiseLoader
from DataRetrieval.Noise.NoiseDataRetrieval import NoiseDataRetrieval
from Model.NoiseLayer import METRIC_CRS, POINT, POLYGON, RASTER
from Model.NoiseSourceConfig import NoiseSourceConfig
from Model.RegionDefinition import RegionDefinition

from . import raster_mock, wfs_mock
from .wfs_mock import INSIDE, OUTSIDE, WfsMock, point_feature, wfs_source
from .raster_mock import cell_centres, geotiff_source, noise_world, write_noise_world

REGION = RegionDefinition(key="testregion", display_name="Testregion")


class NoiseRetrievalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_dir = Path(tmp.name)
        self.cache_dir = self.tmp_dir / "cache"
        self.retrieval = NoiseDataRetrieval(cache_dir=self.cache_dir, page_size=2)
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.noise_tif = write_noise_world(self.tmp_dir / "laerm.tif")

    def fetch(self, *sources, service=None, region_polygon=wfs_mock.REGION_POLYGON):
        with patch("requests.get", side_effect=service or WfsMock([])), patch("time.sleep"):
            return self.retrieval.fetch_for_region(REGION, region_polygon, sources)

    def fetch_raster(self, *sources):
        return self.fetch(*sources, region_polygon=raster_mock.REGION_POLYGON)

    # ------------------------------------------------------------------
    # Vector sources
    # ------------------------------------------------------------------
    def test_wfs_points_are_normalised_and_clipped(self):
        wfs = WfsMock([
            point_feature(INSIDE, 66.2),
            point_feature(Point(INSIDE.x + 10, INSIDE.y), "70-75"),
            point_feature(OUTSIDE, 80),
            point_feature(Point(INSIDE.x + 20, INSIDE.y), None),
        ])

        layer = self.fetch(wfs_source(), service=wfs)["lden"]

        self.assertEqual(layer.kind, POINT)
        self.assertEqual(layer.attribution, "Testquelle")
        self.assertEqual(layer.features.crs, METRIC_CRS)
        self.assertEqual(sorted(layer.features["level_db"]), [66.2, 70.0])

    def test_wfs_downloads_are_cached(self):
        wfs = WfsMock([point_feature(INSIDE, 66.0)])
        first = self.fetch(wfs_source(), service=wfs)
        second = self.fetch(wfs_source(), service=(offline := Mock(side_effect=AssertionError)))

        self.assertEqual(len(wfs.requests), 1)
        offline.assert_not_called()
        self.assertEqual(list(second["lden"].features["level_db"]), list(first["lden"].features["level_db"]))
        self.assertEqual(len(list(self.cache_dir.glob("testregion_lden_*.gpkg"))), 1)

    def test_file_contours_are_dissolved_per_band_and_not_cached(self):
        x, y = INSIDE.x, INSIDE.y
        path = self.tmp_dir / "contours.gpkg"
        gpd.GeoDataFrame(
            {"band": ["65-70", "65-70", "55-60"]},
            geometry=[box(x, y, x + 50, y + 50), box(x + 50, y, x + 100, y + 50), box(x - 50, y, x, y + 50)],
            crs=METRIC_CRS,
        ).to_crs("EPSG:4326").to_file(path, driver="GPKG")
        source = NoiseSourceConfig(indicator="lnight", type="file", value_field="band", path=str(path))

        layer = self.fetch(source)["lnight"]

        self.assertEqual(layer.kind, POLYGON)
        self.assertEqual(sorted(layer.features["level_db"]), [55.0, 65.0])
        self.assertAlmostEqual(layer.features.set_index("level_db").geometry[65.0].area, 100 * 50, delta=1)
        self.assertFalse(self.cache_dir.exists())

    def test_points_and_polygons_of_one_indicator_are_rejected(self):
        polygons = gpd.GeoDataFrame({"db": [70.0]}, geometry=[INSIDE.buffer(5)], crs=METRIC_CRS)
        file_source = NoiseSourceConfig(indicator="lden", type="file", value_field="db", path="x.gpkg")
        with patch.object(FileNoiseLoader, "load", return_value=polygons), self.assertRaises(ValueError):
            self.fetch(wfs_source(), file_source, service=WfsMock([point_feature(INSIDE, 66.0)]))

    # ------------------------------------------------------------------
    # Raster sources
    # ------------------------------------------------------------------
    def test_rasters_are_clipped_to_the_region(self):
        layer = self.fetch_raster(geotiff_source(self.noise_tif))["lden"]

        self.assertEqual((layer.kind, layer.attribution), (RASTER, "LfU-Test"))
        grid_x, grid_y = cell_centres(layer.raster)
        levels = layer.raster.levels
        inside = (690_010 < grid_x) & (grid_x < 690_990) & (5_330_010 < grid_y) & (grid_y < 5_330_990)
        np.testing.assert_array_equal(levels[inside], noise_world(grid_x, grid_y)[inside])
        outside = (grid_x < 689_980) | (grid_x > 691_020)
        self.assertTrue(np.isnan(levels[outside]).all())

    def test_rasters_are_cached(self):
        first = self.fetch_raster(geotiff_source(self.noise_tif))["lden"]
        with patch.object(GeoTiffNoiseLoader, "load", side_effect=AssertionError("no read expected")) as read:
            second = self.fetch_raster(geotiff_source(self.noise_tif))["lden"]

        read.assert_not_called()
        np.testing.assert_array_equal(first.raster.levels, second.raster.levels)
        self.assertEqual(len(list(self.cache_dir.glob("testregion_lden_*.npz"))), 1)

    def test_two_rasters_of_one_indicator_are_combined(self):
        layer = self.fetch_raster(geotiff_source(self.noise_tif), geotiff_source(self.noise_tif))["lden"]
        self.assertEqual(layer.kind, RASTER)

    def test_raster_and_vector_sources_of_one_indicator_are_rejected(self):
        polygons = gpd.GeoDataFrame({"db": [70.0]}, geometry=[raster_mock.REGION_METRIC.centroid.buffer(5)],
                                    crs=METRIC_CRS)
        file_source = NoiseSourceConfig(indicator="lden", type="file", value_field="db", path="x.gpkg")
        with patch.object(FileNoiseLoader, "load", return_value=polygons), self.assertRaises(ValueError):
            self.fetch_raster(geotiff_source(self.noise_tif), file_source)


if __name__ == "__main__":
    unittest.main()
