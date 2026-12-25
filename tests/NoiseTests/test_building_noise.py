"""Step 1: noise levels at residential buildings (no streets involved)."""

import contextlib
import io
import math
import unittest

from shapely.geometry import MultiPolygon, Point, box

from BuildingNoise import BuildingNoise
from Model.NoiseLayer import POLYGON, NoiseLayer

from .noise_fixtures import LOUD_ZONE, buildings, contours, facade_points, raster_layer


class FacadeLevelsFromContoursTests(unittest.TestCase):
    def test_buildings_take_the_loudest_band_at_their_facade(self):
        houses = buildings(
            box(10, 15, 30, 35),      # front facade in the 70 dB zone
            box(60, 35, 80, 40),      # in the 60 dB band
            box(110, 60, 130, 80),    # behind, no data
        )

        noise = BuildingNoise.from_layers({"lden": LOUD_ZONE}, houses).set_index("osm_id")

        self.assertEqual(noise["noise_lden_db"].to_dict(), {0: 70.0, 1: 60.0})
        # Located at the loudest facade: the front wall, facing the street
        self.assertEqual(noise.loc[0, "facade_lden"].y, 15)
        # The geometry is the building outline
        self.assertTrue(noise.geometry[0].equals(box(10, 15, 30, 35)))

    def test_both_indicators_end_up_in_one_row_per_building(self):
        houses = buildings(box(10, 15, 30, 35), box(110, 15, 130, 35))
        night = contours((60.0, box(-50, -25, 100, 25)), (50.0, box(-50, 25, 250, 45)), indicator="lnight")

        noise = BuildingNoise.from_layers({"lden": LOUD_ZONE, "lnight": night}, houses).set_index("osm_id")

        self.assertEqual(noise["noise_lden_db"].to_dict(), {0: 70.0, 1: 70.0})
        self.assertEqual(noise["noise_lnight_db"].to_dict(), {0: 60.0, 1: 50.0})

    def test_multipolygon_buildings_are_one_building(self):
        house = MultiPolygon([box(10, 15, 30, 35), box(40, 15, 60, 35)])
        noise = BuildingNoise.from_layers({"lden": LOUD_ZONE}, buildings(house))
        self.assertEqual(len(noise), 1)

    def test_without_buildings_there_is_no_result(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertIsNone(BuildingNoise.from_layers({"lden": LOUD_ZONE}, None))
        self.assertIn("WARNING", output.getvalue())

    def test_without_noise_layers_there_is_no_result(self):
        self.assertIsNone(BuildingNoise.from_layers(None, buildings(box(0, 0, 10, 10))))
        self.assertIsNone(BuildingNoise.from_layers({}, buildings(box(0, 0, 10, 10))))

    def test_wgs84_buildings_are_handled(self):
        houses = buildings(box(10, 15, 30, 35)).to_crs("EPSG:4326")
        noise = BuildingNoise.from_layers({"lden": LOUD_ZONE}, houses)
        self.assertEqual(noise["noise_lden_db"].tolist(), [70.0])
        self.assertEqual(noise.crs, "EPSG:25832")


class FacadeLevelsFromRasterTests(unittest.TestCase):
    def test_facades_read_the_raster_next_to_the_outline(self):
        houses = buildings(
            box(20, 15, 40, 35),      # front facade reaches the 70 dB cells
            box(100, 30, 120, 38),    # empty cells inside, 60 dB cells at its side walls
            box(160, 70, 180, 90),    # outside the mapped area
        )

        noise = BuildingNoise.from_layers({"lnight": raster_layer()}, houses).set_index("osm_id")

        self.assertEqual(noise["noise_lnight_db"].to_dict(), {0: 70.0, 1: 60.0})


class FacadePointBundlingTests(unittest.TestCase):
    def test_points_are_bundled_onto_their_building(self):
        houses = buildings(box(10, 15, 30, 35), box(60, 15, 80, 35))
        layer = facade_points(
            "lnight",
            (56.0, 20, 14),       # house 0, front
            (58.0, 31, 25),       # house 0, side: louder
            (52.0, 70, 13),       # house 1
            (70.0, 200, 200),     # at no building
        )

        with contextlib.redirect_stdout(io.StringIO()) as output:
            noise = BuildingNoise.from_layers({"lnight": layer}, houses).set_index("osm_id")

        self.assertEqual(noise["noise_lnight_db"].to_dict(), {0: 58.0, 1: 52.0})
        self.assertEqual(noise.loc[0, "facade_lnight"], Point(31, 25))   # its loudest point
        self.assertIn("1 of 4 facade points", output.getvalue())

    def test_point_and_area_indicators_are_combined(self):
        houses = buildings(box(10, 15, 30, 35))
        night = facade_points("lnight", (57.0, 20, 14))

        noise = BuildingNoise.from_layers({"lden": LOUD_ZONE, "lnight": night}, houses)

        self.assertEqual(noise[["noise_lden_db", "noise_lnight_db"]].values.tolist(), [[70.0, 57.0]])

    def test_buildings_without_any_point_have_no_row(self):
        houses = buildings(box(10, 15, 30, 35), box(110, 15, 130, 35))
        noise = BuildingNoise.from_layers({"lden": facade_points("lden", (66.0, 20, 14))}, houses)
        self.assertEqual(noise["osm_id"].tolist(), [0])
        self.assertFalse(math.isnan(noise["noise_lden_db"][0]))


if __name__ == "__main__":
    unittest.main()
