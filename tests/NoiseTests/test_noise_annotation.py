import contextlib
import io
import math
import unittest

import geopandas as gpd
import numpy as np
from shapely.geometry import LineString, MultiPolygon, Point, box

from Model.NoiseLayer import METRIC_CRS, POINT, POLYGON, RASTER, NoiseLayer
from Model.NoiseRaster import NoiseRaster
from NoiseAnnotation import NoiseAnnotation


def streets(*lines) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {"osm_id": list(range(1, len(lines) + 1))}, geometry=list(lines), crs=METRIC_CRS
    )


def buildings(*polygons) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({"osm_id": range(len(polygons))}, geometry=list(polygons), crs=METRIC_CRS)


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


# A street along y=0 from x=0 to x=200. Its loud zone reaches 25 m to the north;
# beyond that a quieter band, and nothing behind the first row of houses.
STREET = LineString([(0, 0), (200, 0)])
LOUD_ZONE = contours(
    (70.0, box(-50, -25, 250, 25)),
    (60.0, box(-50, 25, 250, 45)),
)


class FacadeLevelsFromContoursTests(unittest.TestCase):
    def test_buildings_take_the_loudest_band_at_their_facade(self):
        houses = buildings(
            box(10, 15, 30, 35),      # front facade in the 70 dB zone
            box(60, 35, 80, 40),      # in the 60 dB band
            box(110, 60, 130, 80),    # behind, no data
        )

        result = NoiseAnnotation.annotate(streets(STREET), {"lden": LOUD_ZONE}, houses)

        self.assertEqual(result["noise_lden_max"][0], 70.0)
        self.assertEqual(result["noise_lden_loud_buildings"][0], 1)

    def test_loud_carriageway_without_buildings_gives_no_data(self):
        lonely = LineString([(0, 1000), (200, 1000)])
        layer = contours((75.0, box(-50, 975, 250, 1025)))

        result = NoiseAnnotation.annotate(streets(lonely), {"lden": layer}, buildings(box(0, 0, 10, 10)))

        self.assertTrue(math.isnan(result["noise_lden_max"][0]))
        self.assertTrue(math.isnan(result["noise_lden_loud_buildings"][0]))

    def test_quiet_buildings_count_zero(self):
        houses = buildings(box(60, 35, 80, 40), box(100, 35, 120, 40))

        result = NoiseAnnotation.annotate(streets(STREET), {"lden": LOUD_ZONE}, houses)

        self.assertEqual(result["noise_lden_max"][0], 60.0)
        self.assertEqual(result["noise_lden_loud_buildings"][0], 0)

    def test_buildings_are_assigned_to_their_nearest_segment(self):
        side_street = LineString([(0, 300), (200, 300)])
        layer = contours((70.0, box(-50, -25, 250, 25)), (70.0, box(-50, 275, 250, 325)))
        houses = buildings(box(10, 15, 30, 35), box(50, 15, 70, 35), box(10, 285, 30, 295))

        result = NoiseAnnotation.annotate(streets(STREET, side_street), {"lden": layer}, houses)

        self.assertEqual(result["noise_lden_loud_buildings"].tolist(), [2, 1])

    def test_multipolygon_buildings_count_once(self):
        house = MultiPolygon([box(10, 15, 30, 35), box(40, 15, 60, 35)])

        result = NoiseAnnotation.annotate(streets(STREET), {"lden": LOUD_ZONE}, buildings(house))

        self.assertEqual(result["noise_lden_loud_buildings"][0], 1)

    def test_area_maps_without_buildings_are_skipped(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            result = NoiseAnnotation.annotate(streets(STREET), {"lden": LOUD_ZONE}, None)

        self.assertNotIn("noise_lden_max", result.columns)
        self.assertIn("WARNING", output.getvalue())

    def test_works_with_wgs84_input_and_keeps_the_crs(self):
        houses = buildings(box(10, 15, 30, 35)).to_crs("EPSG:4326")
        segments = streets(STREET).to_crs("EPSG:4326")
        segments.index = [42]

        result = NoiseAnnotation.annotate(segments, {"lden": LOUD_ZONE}, houses)

        self.assertEqual(result.crs, "EPSG:4326")
        self.assertEqual(result["noise_lden_max"].tolist(), [70.0])

    def test_without_noise_layers_the_streets_are_unchanged(self):
        segments = streets(STREET)
        self.assertIs(NoiseAnnotation.annotate(segments, None), segments)
        self.assertIs(NoiseAnnotation.annotate(segments, {}), segments)


class FacadeLevelsFromRasterTests(unittest.TestCase):
    def raster(self) -> NoiseLayer:
        # 10 m grid x 0..200, y -50..100: 70 dB up to 20 m north of the street,
        # 60 dB up to 40 m; the cells of the building at x 100..120 carry no value
        levels = np.full((15, 20), np.nan, dtype=np.float32)
        y_centres = 100 - (np.arange(15) + 0.5) * 10
        levels[(y_centres > -20) & (y_centres < 20)] = 70.0
        levels[(y_centres > 20) & (y_centres < 40)] = 60.0
        levels[(y_centres > 20) & (y_centres < 40), 10:12] = np.nan
        return NoiseLayer("lnight", kind=RASTER, raster=NoiseRaster(levels, 0.0, 100.0, 10.0))

    def test_facades_read_the_raster_next_to_the_outline(self):
        houses = buildings(
            box(20, 15, 40, 35),      # front facade reaches the 70 dB cells
            box(100, 30, 120, 38),    # its own cells are empty, the cells around are 60 dB
            box(160, 70, 180, 90),    # outside the mapped area
        )

        result = NoiseAnnotation.annotate(streets(STREET), {"lnight": self.raster()}, houses)

        self.assertEqual(result["noise_lnight_max"][0], 70.0)
        self.assertEqual(result["noise_lnight_loud_buildings"][0], 2)   # >= 55 dB at night

        facades = NoiseAnnotation.facade_levels(
            NoiseAnnotation._building_polygons(houses), self.raster()
        )
        self.assertEqual(sorted(facades["level_db"]), [60.0, 70.0])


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

    def test_facade_points_need_no_buildings(self):
        layer = facade_points("lden", (70.0, 50, 10))
        result = NoiseAnnotation.annotate(streets(STREET), {"lden": layer}, None)
        self.assertEqual(result["noise_lden_loud_points"][0], 1)

    def test_point_equally_close_to_two_segments_is_counted_once(self):
        segments = streets(
            LineString([(0, 0), (100, 0)]),
            LineString([(0, 20), (100, 20)]),
        )
        layer = facade_points("lden", (70.0, 50, 10))

        result = NoiseAnnotation.annotate(segments, {"lden": layer})

        self.assertEqual(result["noise_lden_loud_points"].fillna(0).sum(), 1)


class LoudSourcesTests(unittest.TestCase):
    def test_only_loud_buildings_next_to_a_segment_are_kept_with_both_indicators(self):
        houses = buildings(
            box(10, 15, 30, 35),      # loud by day (70) and by night (60)
            box(60, 35, 80, 40),      # 60 by day, 50 by night: quiet
            box(110, 15, 130, 35),    # loud by day only (50 at night)
        )
        night = contours((60.0, box(-50, -25, 100, 25)), (50.0, box(-50, 25, 250, 45)))
        night = NoiseLayer("lnight", night.features, POLYGON)

        result, sources = NoiseAnnotation.annotate_with_sources(
            streets(STREET), {"lden": LOUD_ZONE, "lnight": night}, houses
        )

        sources = sources.sort_values("osm_id").reset_index(drop=True)
        self.assertEqual(sources["osm_id"].tolist(), [0, 2])
        self.assertEqual(sources["kind"].tolist(), ["building", "building"])
        self.assertEqual(sources["noise_lden_db"].tolist(), [70.0, 70.0])
        # Both levels are kept, also the one below its threshold
        self.assertEqual(sources["noise_lnight_db"].tolist(), [60.0, 50.0])
        self.assertEqual(sources["segment_lden"].tolist(), [0, 0])
        # The building outline, not the facade sample point
        self.assertTrue(sources.geometry.iloc[0].equals(box(10, 15, 30, 35)))
        self.assertEqual(result["noise_lden_loud_buildings"][0], 2)

    def test_loud_buildings_without_a_segment_nearby_are_left_out(self):
        layer = contours((75.0, box(-50, 975, 250, 1025)))
        _, sources = NoiseAnnotation.annotate_with_sources(
            streets(STREET), {"lden": layer}, buildings(box(10, 990, 30, 1010))
        )
        self.assertTrue(sources.empty)

    def test_facade_points_of_both_indicators_are_merged(self):
        lden = facade_points("lden", (66.0, 50, 10), (60.0, 120, 10))
        lnight = facade_points("lnight", (58.0, 50, 10), (56.0, 120, 10))

        _, sources = NoiseAnnotation.annotate_with_sources(
            streets(STREET), {"lden": lden, "lnight": lnight}
        )

        sources = sources.sort_values("noise_lden_db").reset_index(drop=True)
        self.assertEqual(sources["kind"].tolist(), ["facade_point", "facade_point"])
        self.assertEqual(sources["noise_lden_db"].tolist(), [60.0, 66.0])
        self.assertEqual(sources["noise_lnight_db"].tolist(), [56.0, 58.0])
        self.assertTrue(sources["osm_id"].isna().all())
        self.assertEqual(sources.geometry.iloc[1], Point(50, 10))

    def test_without_noise_layers_there_are_no_sources(self):
        self.assertIsNone(NoiseAnnotation.annotate_with_sources(streets(STREET), None)[1])


class BundlingByBuildingTests(unittest.TestCase):
    def marked_points(self, *rows) -> gpd.GeoDataFrame:
        """rows: (x, y, lden_db, lnight_db, potential_candidate, street)"""
        return gpd.GeoDataFrame(
            {
                "kind": "facade_point",
                "osm_id": None,
                "noise_lden_db": [r[2] for r in rows],
                "noise_lnight_db": [r[3] for r in rows],
                "potential_candidate": [r[4] for r in rows],
                "street": [r[5] for r in rows],
            },
            geometry=[Point(r[0], r[1]) for r in rows],
            crs=METRIC_CRS,
        )

    def test_facade_points_are_bundled_onto_their_building(self):
        houses = buildings(box(10, 15, 30, 35), box(60, 15, 80, 35))
        points = self.marked_points(
            (20, 14, 66.0, 54.0, True, "Hauptstraße"),     # house 0, front
            (31, 25, 70.0, 56.0, False, "Seitenweg"),      # house 0, side: louder, no candidate
            (70, 13, 65.5, 50.0, False, "Hauptstraße"),    # house 1
            (200, 200, 75.0, 65.0, True, "Hauptstraße"),   # at no building
        )

        with contextlib.redirect_stdout(io.StringIO()) as output:
            bundled = NoiseAnnotation.by_building(points, houses)

        bundled = bundled.sort_values("osm_id").reset_index(drop=True)
        self.assertEqual(bundled["kind"].tolist(), ["building", "building"])
        self.assertEqual(bundled["osm_id"].tolist(), [0, 1])
        self.assertEqual(bundled["noise_lden_db"].tolist(), [70.0, 65.5])
        self.assertEqual(bundled["noise_lnight_db"].tolist(), [56.0, 50.0])
        self.assertEqual(bundled["potential_candidate"].tolist(), [True, False])
        # The street of the point that makes the building a candidate
        self.assertEqual(bundled["street"].tolist(), ["Hauptstraße", "Hauptstraße"])
        self.assertTrue(bundled.geometry.iloc[0].equals(box(10, 15, 30, 35)))
        self.assertIn("1 of 4 loud facade points", output.getvalue())

    def test_buildings_of_area_maps_are_kept_as_they_are(self):
        houses = buildings(box(10, 15, 30, 35))
        _, sources = NoiseAnnotation.annotate_with_sources(streets(STREET), {"lden": LOUD_ZONE}, houses)
        marked = sources.assign(potential_candidate=True, street="Hauptstraße")
        self.assertIs(NoiseAnnotation.by_building(marked, houses), marked)


if __name__ == "__main__":
    unittest.main()
