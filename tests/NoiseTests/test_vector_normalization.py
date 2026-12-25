import math
import unittest

import geopandas as gpd
from shapely.geometry import Point, box

from DataRetrieval.Noise.VectorNormalization import normalize, parse_level, vector_kind
from Model.NoiseLayer import METRIC_CRS, POINT, POLYGON
from Model.NoiseSourceConfig import NoiseSourceConfig


class ParseLevelTests(unittest.TestCase):
    def test_numbers_and_band_labels(self):
        self.assertEqual(parse_level(67.4), 67.4)
        self.assertEqual(parse_level("65-70"), 65.0)
        self.assertEqual(parse_level(">= 75"), 75.0)
        self.assertEqual(parse_level("55 - 60 dB(A)"), 55.0)
        self.assertEqual(parse_level("62,5"), 62.5)
        self.assertEqual(parse_level("< 55"), 50.0)

    def test_missing_or_unparsable_values_are_nan(self):
        self.assertTrue(math.isnan(parse_level(None)))
        self.assertTrue(math.isnan(parse_level(float("nan"))))
        self.assertTrue(math.isnan(parse_level("keine Angabe")))

    def test_value_map_translates_class_codes(self):
        value_map = {"1": 55.0, "3": 65.0}
        self.assertEqual(parse_level(3, value_map), 65.0)
        self.assertEqual(parse_level(3.0, value_map), 65.0)
        self.assertEqual(parse_level("1", value_map), 55.0)
        self.assertTrue(math.isnan(parse_level(2, value_map)))


class NormalizeTests(unittest.TestCase):
    def source(self, value_field="band") -> NoiseSourceConfig:
        return NoiseSourceConfig(indicator="lden", type="file", value_field=value_field, path="x.gpkg")

    def test_contours_are_dissolved_per_band(self):
        raw = gpd.GeoDataFrame(
            {"band": ["65-70", "65-70", "55-60", None]},
            geometry=[box(0, 0, 50, 50), box(50, 0, 100, 50), box(-50, 0, 0, 50), box(0, 60, 10, 70)],
            crs=METRIC_CRS,
        )

        features = normalize(raw, self.source())

        self.assertEqual(list(features.columns), ["level_db", "geometry"])
        self.assertEqual(sorted(features["level_db"]), [55.0, 65.0])
        loud = features.set_index("level_db").geometry[65.0]
        self.assertAlmostEqual(loud.area, 100 * 50, delta=1)

    def test_points_are_kept_one_by_one_and_reprojected(self):
        raw = gpd.GeoDataFrame({"band": [66.0, 66.0]}, geometry=[Point(390_000, 5_820_000), Point(390_005, 5_820_000)],
                               crs="EPSG:25833")
        features = normalize(raw, self.source())
        self.assertEqual(features.crs, METRIC_CRS)
        self.assertEqual(len(features), 2)
        self.assertEqual(vector_kind(features), POINT)

    def test_missing_value_field_raises(self):
        raw = gpd.GeoDataFrame({"db": [66.0]}, geometry=[Point(0, 0)], crs=METRIC_CRS)
        with self.assertRaises(ValueError):
            normalize(raw, self.source(value_field="does_not_exist"))

    def test_kind_of_empty_data_is_polygon(self):
        empty = gpd.GeoDataFrame({"level_db": []}, geometry=[], crs=METRIC_CRS)
        self.assertEqual(vector_kind(empty), POLYGON)


if __name__ == "__main__":
    unittest.main()
