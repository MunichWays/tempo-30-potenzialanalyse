import math
import unittest

import geopandas as gpd
from shapely.geometry import LineString, Point, box

from DataRetrieval.NoiseDataRetrieval import METRIC_CRS, POINT, POLYGON, NoiseLayer
from NoiseAnnotation import NoiseAnnotation


def streets(*lines) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {"osm_id": list(range(1, len(lines) + 1))}, geometry=list(lines), crs=METRIC_CRS
    )


def contours(*bands) -> NoiseLayer:
    """bands: (level_db, polygon)"""
    features = gpd.GeoDataFrame(
        {"level_db": [level for level, _ in bands]},
        geometry=[polygon for _, polygon in bands],
        crs=METRIC_CRS,
    )
    return NoiseLayer("lden", features, POLYGON)


def facade_points(indicator, *points) -> NoiseLayer:
    """points: (level_db, x, y)"""
    features = gpd.GeoDataFrame(
        {"level_db": [level for level, _, _ in points]},
        geometry=[Point(x, y) for _, x, y in points],
        crs=METRIC_CRS,
    )
    return NoiseLayer(indicator, features, POINT)


class ContourAnnotationTests(unittest.TestCase):
    def test_max_level_and_share_of_length_in_loud_bands(self):
        segments = streets(
            LineString([(0, 0), (100, 0)]),        # half inside the 70 dB band
            LineString([(0, 500), (100, 500)]),    # only in the quiet band
            LineString([(0, 2000), (100, 2000)]),  # not mapped at all
        )
        layer = contours(
            (70.0, box(-10, -30, 50, 30)),
            (55.0, box(-10, 470, 110, 530)),
        )

        result = NoiseAnnotation.annotate(segments, {"lden": layer}, buffer_m=0)

        self.assertEqual(list(result["noise_lden_max"][:2]), [70.0, 55.0])
        self.assertTrue(math.isnan(result["noise_lden_max"][2]))
        self.assertAlmostEqual(result["noise_lden_share"][0], 0.5, places=2)
        self.assertEqual(result["noise_lden_share"][1], 0.0)
        self.assertTrue(math.isnan(result["noise_lden_share"][2]))

    def test_buffer_finds_bands_next_to_the_centre_line(self):
        segments = streets(LineString([(0, 0), (100, 0)]))
        layer = contours((65.0, box(0, 5, 100, 40)))   # starts 5 m north of the centre line

        without_buffer = NoiseAnnotation.annotate(segments, {"lden": layer}, buffer_m=0)
        with_buffer = NoiseAnnotation.annotate(segments, {"lden": layer}, buffer_m=10)

        self.assertTrue(math.isnan(without_buffer["noise_lden_max"][0]))
        self.assertEqual(with_buffer["noise_lden_max"][0], 65.0)
        self.assertAlmostEqual(with_buffer["noise_lden_share"][0], 1.0, places=2)

    def test_works_with_wgs84_streets_and_keeps_their_crs(self):
        segments = streets(LineString([(0, 0), (100, 0)]))
        segments.index = [42]   # non-default index
        layer = contours((70.0, box(-10, -30, 110, 30)))

        result = NoiseAnnotation.annotate(segments.to_crs("EPSG:4326"), {"lden": layer})

        self.assertEqual(result.crs, "EPSG:4326")
        self.assertEqual(result["noise_lden_max"].tolist(), [70.0])
        self.assertAlmostEqual(result["noise_lden_share"].iloc[0], 1.0, places=2)

    def test_without_noise_layers_the_streets_are_unchanged(self):
        segments = streets(LineString([(0, 0), (100, 0)]))
        self.assertIs(NoiseAnnotation.annotate(segments, None), segments)
        self.assertIs(NoiseAnnotation.annotate(segments, {}), segments)


class FacadePointAnnotationTests(unittest.TestCase):
    def test_points_are_assigned_to_their_nearest_segment(self):
        segments = streets(
            LineString([(0, 0), (100, 0)]),
            LineString([(0, 60), (100, 60)]),
            LineString([(0, 1000), (100, 1000)]),
        )
        layer = facade_points(
            "lnight",
            (58.0, 10, 15), (61.0, 50, 15), (52.0, 90, 15),  # facades of segment 1
            (56.0, 50, 45),                                    # closer to segment 2
            (70.0, 50, 300),                                   # too far from every segment
        )

        result = NoiseAnnotation.annotate(segments, {"lnight": layer}, point_max_distance_m=40)

        self.assertEqual(result["noise_lnight_max"][0], 61.0)
        self.assertEqual(result["noise_lnight_loud_points"][0], 2)   # >= 55 dB
        self.assertEqual(result["noise_lnight_max"][1], 56.0)
        self.assertEqual(result["noise_lnight_loud_points"][1], 1)
        self.assertTrue(math.isnan(result["noise_lnight_max"][2]))
        self.assertTrue(math.isnan(result["noise_lnight_loud_points"][2]))

    def test_point_equally_close_to_two_segments_is_counted_once(self):
        segments = streets(
            LineString([(0, 0), (100, 0)]),
            LineString([(0, 20), (100, 20)]),
        )
        layer = facade_points("lden", (70.0, 50, 10))

        result = NoiseAnnotation.annotate(segments, {"lden": layer})

        self.assertEqual(result["noise_lden_loud_points"].fillna(0).sum(), 1)


if __name__ == "__main__":
    unittest.main()
