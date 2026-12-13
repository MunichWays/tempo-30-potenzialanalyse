import unittest

import geopandas as gpd
from shapely.geometry import LineString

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


if __name__ == "__main__":
    unittest.main()
