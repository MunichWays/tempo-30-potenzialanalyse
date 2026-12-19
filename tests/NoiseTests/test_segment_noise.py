"""Step 2: buildings with noise levels assigned to street segments."""

import math
import unittest

from shapely.geometry import LineString, box

from SegmentNoise import SegmentNoise

from .noise_fixtures import LOUD_ZONE, STREET, buildings, contours, evaluate, facade_points, raster_layer, streets


class SegmentNoiseTests(unittest.TestCase):
    def test_segments_count_their_loud_buildings(self):
        houses = buildings(box(10, 15, 30, 35), box(60, 35, 80, 40), box(110, 60, 130, 80))

        result, noise = evaluate(streets(STREET), {"lden": LOUD_ZONE}, houses)

        self.assertEqual(result["noise_lden_max"][0], 70.0)
        self.assertEqual(result["noise_lden_loud_buildings"][0], 1)
        self.assertEqual(noise["segment_lden"].tolist(), [0, 0])

    def test_loud_carriageway_without_buildings_gives_no_data(self):
        lonely = LineString([(0, 1000), (200, 1000)])
        layer = contours((75.0, box(-50, 975, 250, 1025)))

        result, _ = evaluate(streets(lonely), {"lden": layer}, buildings(box(0, 0, 10, 10)))

        self.assertTrue(math.isnan(result["noise_lden_max"][0]))
        self.assertTrue(math.isnan(result["noise_lden_loud_buildings"][0]))

    def test_quiet_buildings_count_zero(self):
        result, _ = evaluate(streets(STREET), {"lden": LOUD_ZONE}, buildings(box(60, 35, 80, 40), box(100, 35, 120, 40)))

        self.assertEqual(result["noise_lden_max"][0], 60.0)
        self.assertEqual(result["noise_lden_loud_buildings"][0], 0)

    def test_buildings_are_assigned_to_the_segment_nearest_their_loudest_facade(self):
        side_street = LineString([(0, 300), (200, 300)])
        layer = contours((70.0, box(-50, -25, 250, 25)), (70.0, box(-50, 275, 250, 325)))
        houses = buildings(box(10, 15, 30, 35), box(50, 15, 70, 35), box(10, 285, 30, 295))

        result, noise = evaluate(streets(STREET, side_street), {"lden": layer}, houses)

        self.assertEqual(result["noise_lden_loud_buildings"].tolist(), [2, 1])
        self.assertEqual(noise["segment_lden"].tolist(), [0, 0, 1])

    def test_buildings_too_far_from_every_segment_are_not_assigned(self):
        layer = contours((75.0, box(-50, 975, 250, 1025)))
        result, noise = evaluate(streets(STREET), {"lden": layer}, buildings(box(10, 990, 30, 1010)))
        self.assertTrue(noise["segment_lden"].isna().all())
        self.assertTrue(math.isnan(result["noise_lden_max"][0]))

    def test_raster_levels_count_at_night(self):
        houses = buildings(box(20, 15, 40, 35), box(100, 30, 120, 38), box(160, 70, 180, 90))
        result, _ = evaluate(streets(STREET), {"lnight": raster_layer()}, houses)
        self.assertEqual(result["noise_lnight_max"][0], 70.0)
        self.assertEqual(result["noise_lnight_loud_buildings"][0], 2)   # >= 55 dB at night

    def test_bundled_facade_points_count_as_buildings(self):
        segments = streets(LineString([(0, 0), (100, 0)]), LineString([(0, 80), (100, 80)]))
        houses = buildings(box(10, 15, 30, 30), box(50, 15, 70, 30), box(40, 50, 60, 65))
        layer = facade_points(
            "lnight",
            (58.0, 20, 14), (54.0, 25, 14),   # house 0: 58
            (61.0, 60, 14),                   # house 1: 61
            (56.0, 50, 66),                   # house 2, facing the northern segment
        )

        result, _ = evaluate(segments, {"lnight": layer}, houses)

        self.assertEqual(result["noise_lnight_max"].tolist(), [61.0, 56.0])
        self.assertEqual(result["noise_lnight_loud_buildings"].tolist(), [2, 1])
        self.assertNotIn("noise_lnight_loud_points", result.columns)

    def test_building_equally_close_to_two_segments_is_counted_once(self):
        segments = streets(LineString([(0, 0), (100, 0)]), LineString([(0, 20), (100, 20)]))
        houses = buildings(box(45, 9, 55, 11))
        layer = facade_points("lden", (70.0, 50, 10))

        result, _ = evaluate(segments, {"lden": layer}, houses)

        self.assertEqual(result["noise_lden_loud_buildings"].fillna(0).sum(), 1)

    def test_driveways_and_bus_bays_do_not_take_buildings_from_the_main_road(self):
        main_road = LineString([(0, 0), (200, 0)])
        bus_bay = LineString([(0, 8), (60, 8)])          # between the houses and the road
        driveway = LineString([(80, 9), (120, 9)])
        segments = streets(main_road, bus_bay, driveway)
        segments["highway"] = ["secondary", "bus_stop", "service"]
        houses = buildings(box(10, 15, 30, 35), box(90, 15, 110, 35))

        result, noise = evaluate(segments, {"lden": LOUD_ZONE}, houses)

        self.assertEqual(noise["segment_lden"].tolist(), [0, 0])
        self.assertEqual(result["noise_lden_loud_buildings"][0], 2)
        self.assertTrue(math.isnan(result["noise_lden_max"][1]))
        self.assertTrue(math.isnan(result["noise_lden_max"][2]))

    def test_wgs84_streets_keep_their_crs(self):
        segments = streets(STREET).to_crs("EPSG:4326")
        segments.index = [42]
        result, _ = evaluate(segments, {"lden": LOUD_ZONE}, buildings(box(10, 15, 30, 35)))
        self.assertEqual(result.crs, "EPSG:4326")
        self.assertEqual(result["noise_lden_max"].tolist(), [70.0])

    def test_without_building_noise_the_streets_are_unchanged(self):
        segments = streets(STREET)
        result, noise = SegmentNoise.assign(segments, None)
        self.assertIs(result, segments)
        self.assertIsNone(noise)


if __name__ == "__main__":
    unittest.main()
