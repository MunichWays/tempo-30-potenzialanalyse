import unittest

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, Point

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

    def test_any_indicator_and_both_data_kinds_count(self):
        gdf = streets(
            osm_id=[1, 2, 3, 4],
            noise_lden_loud_buildings=[0, 0, 2, 0],
            noise_lnight_loud_points=[3, 2, 0, float("nan")],
        )

        result = NoisePotential.find_tempo50_segments_with_high_noise(gdf, min_buildings=2, min_points=3)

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
        # Segment 0: loud by day (2 buildings); 1: one loud building only;
        # 2: loud by night only; 3: tempo 30
        self.streets = streets(
            osm_id=[1, 2, 3, 4],
            name=["A", "B", "C", "D"],
            maxspeed_class=["50", "50", "50", "30"],
            noise_lden_loud_buildings=[2, 1, 0, 5],
            noise_lnight_loud_buildings=[0, 0, 2, 5],
        )
        self.sources = sources([
            (70.0, 0, 50.0, 0),     # 0: makes segment 0 loud
            (66.0, 1, nan, pd.NA),  # 1: loud, but segment 1 lacks a second building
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
        self.assertEqual(marked["street"].tolist(), ["A", "B", "C", "D", "A"])

    def test_no_sources(self):
        self.assertIsNone(NoisePotential.mark_sources(self.streets, None))


if __name__ == "__main__":
    unittest.main()
