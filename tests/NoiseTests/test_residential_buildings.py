import contextlib
import io
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from shapely.geometry import box

from DataRetrieval.OSMDataCache import OSMDataCache
from DataRetrieval.RegionBoundaryRetrieval import RegionBoundaryRetrieval
from DataRetrieval.ResidentialBuildingRetrieval import ResidentialBuildingRetrieval
from Model.RegionDefinition import RegionDefinition

M = 1 / 111_000   # ~1 m in degrees (latitude)


def way(osm_id, west, south, size_m, building="house"):
    east, north = west + size_m * M * 1.5, south + size_m * M
    corners = [(west, south), (east, south), (east, north), (west, north), (west, south)]
    return {
        "type": "way", "id": osm_id, "tags": {"building": building},
        "geometry": [{"lon": lon, "lat": lat} for lon, lat in corners],
    }


def relation(osm_id, west, south, size_m):
    outer = way(0, west, south, size_m)["geometry"]
    return {
        "type": "relation", "id": osm_id, "tags": {"building": "apartments", "type": "multipolygon"},
        "members": [{"type": "way", "role": "outer", "geometry": outer}],
    }


class ResidentialBuildingRetrievalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache_dir = Path(tmp.name)
        cache = OSMDataCache("residential_buildings", cache_dir=self.cache_dir)
        self.retrieval = ResidentialBuildingRetrieval()
        self.retrieval.datacache = cache
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_ways_and_relations_are_parsed_and_small_outlines_dropped(self):
        buildings = ResidentialBuildingRetrieval.parse({"elements": [
            way(1, 11.30, 48.16, 12),
            way(2, 11.31, 48.16, 4),          # ~24 m², a shed
            relation(3, 11.32, 48.16, 20),
            {"type": "node", "id": 4, "lat": 48.1, "lon": 11.3},
        ]})

        self.assertEqual(sorted(buildings["osm_id"]), [1, 3])
        self.assertTrue((buildings.geom_type == "Polygon").all())

    def test_the_address_mapped_on_the_building_is_kept(self):
        with_address = way(1, 11.30, 48.16, 12)
        with_address["tags"].update({"addr:street": "Lindwurmstraße", "addr:housenumber": "12a"})

        buildings = ResidentialBuildingRetrieval.parse({"elements": [with_address, way(2, 11.31, 48.16, 12)]})

        address = buildings[["street", "housenumber"]]
        self.assertEqual(address.loc[0].tolist(), ["Lindwurmstraße", "12a"])
        self.assertTrue(address.loc[1].isna().all())   # no address mapped

    def test_small_regions_are_queried_at_once(self):
        self.assertEqual(ResidentialBuildingRetrieval.tiles(box(11.25, 48.14, 11.41, 48.28)), [])

    def test_large_regions_are_split_into_tiles_inside_the_region(self):
        # L-shaped region: the upper right corner of its bounds is outside
        region = box(11.36, 48.06, 11.72, 48.12).union(box(11.36, 48.06, 11.46, 48.25))

        tiles = ResidentialBuildingRetrieval.tiles(region)

        self.assertGreater(len(tiles), 1)
        for south, west, north, east in tiles:
            self.assertLessEqual(north - south, 0.08 + 1e-9)
            self.assertLessEqual(east - west, 0.08 + 1e-9)
            self.assertTrue(box(west, south, east, north).intersects(region))
        covered = box(*[min(t[1] for t in tiles), min(t[0] for t in tiles),
                        max(t[3] for t in tiles), max(t[2] for t in tiles)])
        self.assertTrue(covered.buffer(1e-9).contains(region))

    def test_tiles_are_merged_without_duplicates_and_clipped_to_the_region(self):
        region_polygon = box(11.30, 48.00, 11.60, 48.10)
        inside, on_tile_border, outside = way(1, 11.35, 48.05, 12), way(2, 11.40, 48.05, 12), way(3, 11.70, 48.05, 12)
        queries = []

        def overpass(query):
            queries.append(query)
            return {"elements": [inside, on_tile_border, outside]}

        region = RegionDefinition(key="grossstadt", display_name="Großstadt", osm_relation_id=1)
        with patch.object(RegionBoundaryRetrieval, "_fetch_raw", side_effect=overpass):
            buildings = self.retrieval.fetch(region, region_polygon)
            cached = self.retrieval.fetch(region, region_polygon)

        tile_count = len(ResidentialBuildingRetrieval.tiles(region_polygon))
        self.assertGreater(tile_count, 1)
        self.assertEqual(len(queries), tile_count)       # second fetch comes from the cache
        self.assertTrue(all("area.searchArea" not in query for query in queries))
        self.assertEqual(sorted(buildings["osm_id"]), [1, 2])
        self.assertEqual(sorted(cached["osm_id"]), [1, 2])


    def test_failed_tiles_keep_the_others_and_are_retried_alone(self):
        region_polygon = box(11.30, 48.00, 11.60, 48.10)
        region = RegionDefinition(key="grossstadt", display_name="Großstadt", osm_relation_id=1)
        tile_count = len(ResidentialBuildingRetrieval.tiles(region_polygon))
        queries = []

        def flaky(query):
            queries.append(query)
            if len(queries) == 2:
                raise RuntimeError("Overpass failed on all servers")
            return {"elements": [way(len(queries), 11.35, 48.05, 12)]}

        with patch.object(RegionBoundaryRetrieval, "_fetch_raw", side_effect=flaky):
            with self.assertRaisesRegex(RuntimeError, f"1 of {tile_count} tiles failed"):
                self.retrieval.fetch(region, region_polygon)
            # All other tiles were queried and kept
            self.assertEqual(len(queries), tile_count)
            tile_dir = self.cache_dir / "residential_buildings_grossstadt_tiles"
            self.assertEqual(len(list(tile_dir.glob("*.json"))), tile_count - 1)

            buildings = self.retrieval.fetch(region, region_polygon)

        # The second run only queried the missing tile, then merged and cleaned up
        self.assertEqual(len(queries), tile_count + 1)
        self.assertEqual(len(buildings), tile_count)
        self.assertFalse(tile_dir.exists())
        self.assertTrue((self.cache_dir / "residential_buildings_grossstadt.json").exists())

class CacheAgeTests(unittest.TestCase):
    REGION = RegionDefinition(key="kleinstadt", display_name="Kleinstadt", osm_relation_id=1)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = OSMDataCache("residential_buildings", cache_dir=Path(tmp.name))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def retrieval(self, max_age_days=90):
        retrieval = ResidentialBuildingRetrieval(max_age_days=max_age_days)
        retrieval.datacache = self.cache
        return retrieval

    def cache_buildings(self, days_old, *elements):
        fetched = datetime.now(timezone.utc) - timedelta(days=days_old)
        self.cache.store_data({"elements": list(elements), "fetched_at": fetched.isoformat()}, self.REGION)

    def test_recent_cache_is_used_without_querying(self):
        self.cache_buildings(30, way(1, 11.35, 48.05, 12))
        with patch.object(RegionBoundaryRetrieval, "_fetch_raw") as overpass:
            buildings = self.retrieval().fetch(self.REGION)
        overpass.assert_not_called()
        self.assertEqual(buildings["osm_id"].tolist(), [1])

    def test_old_cache_is_queried_again_and_replaced(self):
        self.cache_buildings(100, way(1, 11.35, 48.05, 12))
        with patch.object(RegionBoundaryRetrieval, "_fetch_raw", return_value={"elements": [way(2, 11.35, 48.05, 12)]}):
            buildings = self.retrieval().fetch(self.REGION)

        self.assertEqual(buildings["osm_id"].tolist(), [2])
        stored = self.cache.load_file_from_cache(self.REGION)
        self.assertLess(self.cache.age_days(stored, self.REGION), 1)

    def test_failed_update_falls_back_to_the_old_cache(self):
        self.cache_buildings(100, way(1, 11.35, 48.05, 12))
        with patch.object(RegionBoundaryRetrieval, "_fetch_raw", side_effect=RuntimeError("Overpass down")):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                buildings = self.retrieval().fetch(self.REGION)

        self.assertEqual(buildings["osm_id"].tolist(), [1])
        self.assertIn("WARNING", output.getvalue())

    def test_without_any_cache_a_failure_is_raised(self):
        with patch.object(RegionBoundaryRetrieval, "_fetch_raw", side_effect=RuntimeError("Overpass down")):
            with self.assertRaises(RuntimeError):
                self.retrieval().fetch(self.REGION)

    def test_cache_without_fetch_time_counts_from_the_file_date(self):
        self.cache.store_data({"elements": [way(1, 11.35, 48.05, 12)]}, self.REGION)
        old = (datetime.now() - timedelta(days=100)).timestamp()
        os.utime(self.cache._cache_path(self.REGION), (old, old))
        with patch.object(RegionBoundaryRetrieval, "_fetch_raw", return_value={"elements": []}) as overpass:
            self.retrieval().fetch(self.REGION)
        overpass.assert_called_once()

    def test_old_tiles_are_queried_again(self):
        tile = (48.0, 11.3, 48.08, 11.38)
        self.cache.store_tile({"elements": []}, self.REGION, tile)
        old = (datetime.now() - timedelta(days=100)).timestamp()
        os.utime(self.cache._tile_path(self.REGION, tile), (old, old))

        self.assertIsNone(self.cache.load_tile(self.REGION, tile, max_age_days=90))
        self.assertEqual(self.cache.load_tile(self.REGION, tile), {"elements": []})


if __name__ == "__main__":
    unittest.main()
