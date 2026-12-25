import unittest

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, Point

from Model.NoiseThresholds import NoiseThresholds
from PotentialCalculation.NoisePotential import NoisePotential


def streets(**columns) -> gpd.GeoDataFrame:
    count = len(columns["osm_id"])
    columns.setdefault("maxspeed_class", ["50"] * count)
    columns.setdefault("conditional_speed", [None] * count)
    geometry = [LineString([(i * 100, 0), (i * 100 + 50, 0)]) for i in range(count)]
    return gpd.GeoDataFrame(columns, geometry=geometry, crs="EPSG:25832")


class NoisePotentialTests(unittest.TestCase):
    def test_loud_tempo50_and_tempo60_segments_have_potential(self):
        gdf = streets(
            osm_id=[1, 2, 3, 4, 5, 6],
            maxspeed_class=["50", "60", "30", "50", "50", "50"],
            conditional_speed=[None, None, None, "30", None, None],
            noise_lden_loud_buildings=[5, 2, 9, 9, 1, float("nan")],
        )

        result = NoisePotential.find_tempo50_segments_with_high_noise(gdf, min_buildings=2)

        self.assertEqual(result.street_ids, [1, 2])

    def test_any_indicator_counts(self):
        gdf = streets(
            osm_id=[1, 2, 3, 4],
            noise_lden_loud_buildings=[0, 0, 2, 0],
            noise_lnight_loud_buildings=[3, 1, 0, float("nan")],
        )

        result = NoisePotential.find_tempo50_segments_with_high_noise(gdf, min_buildings=2)

        self.assertEqual(sorted(result.street_ids), [1, 3])

    def test_without_noise_columns_there_is_no_potential(self):
        gdf = streets(osm_id=[1, 2])
        self.assertEqual(NoisePotential.find_tempo50_segments_with_high_noise(gdf).street_ids, [])

    def test_empty_input(self):
        self.assertEqual(NoisePotential.find_tempo50_segments_with_high_noise(None).street_ids, [])


def sources(rows) -> gpd.GeoDataFrame:
    """rows: (lden_db, segment_lden, lnight_db, segment_lnight)"""
    return gpd.GeoDataFrame(
        {
            "kind": "building",
            "noise_lden_db": [r[0] for r in rows],
            "segment_lden": pd.array([r[1] for r in rows], dtype="Int64"),
            "noise_lnight_db": [r[2] for r in rows],
            "segment_lnight": pd.array([r[3] for r in rows], dtype="Int64"),
        },
        geometry=[Point(i, 0) for i in range(len(rows))],
        crs="EPSG:25832",
    )


class LoudSourceCandidateTests(unittest.TestCase):
    def setUp(self):
        nan = float("nan")
        # Segment 0: loud by day; 1: 70 km/h; 2: loud by night only;
        # 3: tempo 30 (the counts are given directly)
        self.streets = streets(
            osm_id=[1, 2, 3, 4],
            name=["A", "B", "C", "D"],
            maxspeed_class=["50", "70", "50", "30"],
            noise_lden_loud_buildings=[2, 1, 0, 5],
            noise_lnight_loud_buildings=[0, 0, 2, 5],
        )
        self.sources = sources([
            (70.0, 0, 50.0, 0),     # 0: makes segment 0 loud
            (66.0, 1, nan, pd.NA),  # 1: loud, but segment 1 is not tempo 50/60
            (60.0, 2, 57.0, 2),     # 2: makes segment 2 loud at night
            (70.0, 3, 60.0, 3),     # 3: tempo 30 already
            (60.0, 0, 56.0, 0),     # 4: loud at night, but segment 0 only qualifies by day
        ])

    def test_only_sources_that_make_their_segment_loud_are_candidates(self):
        result = NoisePotential.find_tempo50_segments_with_high_noise(self.streets, self.sources)
        self.assertEqual(sorted(result.street_ids), [1, 3])
        self.assertEqual(result.opt_source_ids, [0, 2])

    def test_marked_sources_name_their_street(self):
        marked = NoisePotential.mark_sources(self.streets, self.sources)
        self.assertEqual(marked["potential_candidate"].tolist(), [True, False, True, False, False])
        self.assertEqual(marked["noise_street"].tolist(), ["A", "B", "C", "D", "A"])

    def test_without_priority_threshold_the_category_is_potential_only(self):
        marked = NoisePotential.mark_sources(self.streets, self.sources)
        self.assertNotIn("noise_priority", marked.columns)
        self.assertEqual(marked["noise_category"].tolist(),
                         ["Potenzial", "kein Potenzial", "Potenzial", "kein Potenzial", "kein Potenzial"])

    def test_priority_comes_from_the_building_level(self):
        thresholds = NoiseThresholds(priority=(("lden", 67.0), ("lnight", 57.0)))
        marked = NoisePotential.mark_sources(self.streets, self.sources, thresholds)
        self.assertEqual(marked["noise_priority"].tolist(), [True, False, True, True, False])
        self.assertEqual(marked["noise_category"].tolist(), [
            "Potenzial, priorisiert", "kein Potenzial", "Potenzial, priorisiert",
            "kein Potenzial, priorisiert", "kein Potenzial",
        ])

    def test_base_threshold_decides_which_buildings_are_loud(self):
        self.assertEqual(NoisePotential.loud(self.sources).tolist(), [True, True, True, True, True])
        higher = NoiseThresholds(base=(("lden", 68.0), ("lnight", 58.0)))
        self.assertEqual(NoisePotential.loud(self.sources, higher).tolist(), [True, False, False, True, False])

    def test_no_sources(self):
        self.assertIsNone(NoisePotential.mark_sources(self.streets, None))


if __name__ == "__main__":
    unittest.main()
