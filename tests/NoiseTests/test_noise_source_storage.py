import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from NoiseSourceStorage import NoiseSourceStorage
from Model.RegionDefinition import RegionDefinition
from RegionStorage import RegionStorage


class NoiseSourceParsingTests(unittest.TestCase):
    def test_shared_settings_apply_to_every_indicator(self):
        lden, lnight = NoiseSourceStorage.parse("test", {
            "name": "Testquelle",
            "type": "wfs", "url": "https://x", "layer": "a:b", "crs": "EPSG:25833",
            "attribution": "Test",
            "indicators": {
                "Lden": {"value_field": "den", "cql_filter": "den >= 65"},
                "lnight": {"value_field": "n", "layer": "a:night"},
            },
        })

        self.assertEqual((lden.indicator, lden.layer, lden.value_field, lden.cql_filter),
                         ("lden", "a:b", "den", "den >= 65"))
        self.assertEqual((lnight.indicator, lnight.layer, lnight.value_field, lnight.cql_filter),
                         ("lnight", "a:night", "n", None))
        self.assertTrue(all(c.crs == "EPSG:25833" and c.attribution == "Test" for c in (lden, lnight)))

    def test_file_source_with_value_map(self):
        (lnight,) = NoiseSourceStorage.parse("test", {
            "type": "file", "path": "data/noise/x.gpkg", "value_field": "klasse",
            "indicators": {"lnight": {"value_map": {1: 55, 2: 60}}},
        })
        self.assertEqual(lnight.crs, "EPSG:25832")
        self.assertEqual(lnight.value_map, (("1", 55.0), ("2", 60.0)))

    def test_wms_raster_source(self):
        (lnight,) = NoiseSourceStorage.parse("test", {
            "type": "wms_raster", "url": "https://x", "resolution_m": 5,
            "indicators": {"lnight": {"layer": "l", "color_map": {"#B8D6D1": 50, "#e2f2bf": 55}}},
        })
        self.assertEqual(lnight.value_field, None)
        self.assertEqual(lnight.resolution_m, 5.0)
        self.assertEqual(lnight.color_map, (("#b8d6d1", 50.0), ("#e2f2bf", 55.0)))

    def test_invalid_definitions_are_rejected(self):
        wfs = {"type": "wfs", "url": "u", "layer": "l", "value_field": "v"}
        raster = {"type": "wms_raster", "url": "u", "layer": "l", "color_map": {"#e2f2bf": 55}}
        invalid = [
            "not an object",
            {**wfs},                                                         # no indicators
            {**wfs, "indicators": {}},
            {**wfs, "indicators": {"laeq": {}}},
            {**wfs, "indicators": {"lden": "not an object"}},
            {**wfs, "indicator": "lden", "indicators": {"lden": {}}},        # unknown shared key
            {**wfs, "indicators": {"lden": {"colour_map": {}}}},             # typo per indicator
            {**wfs, "type": "wms", "indicators": {"lden": {}}},
            {"type": "wfs", "url": "u", "value_field": "v", "indicators": {"lden": {}}},
            {"type": "file", "value_field": "v", "indicators": {"lden": {}}},
            {"type": "file", "path": "p", "indicators": {"lden": {}}},
            {"type": "file", "path": "p", "value_field": "v", "value_map": {1: "x"}, "indicators": {"lden": {}}},
            {**raster, "color_map": {}, "indicators": {"lden": {}}},
            {**raster, "color_map": {"green": 55}, "indicators": {"lden": {}}},
            {**raster, "url": None, "indicators": {"lden": {}}},
            {**raster, "resolution_m": 0, "indicators": {"lden": {}}},
        ]
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(ValueError):
                NoiseSourceStorage.parse("test", data)


class NoiseSourceFileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = Path(tmp.name)
        (directory / "quelle_a.yaml").write_text(
            "type: file\npath: a.gpkg\nvalue_field: db\nindicators:\n  lden:\n", encoding="utf-8"
        )
        (directory / "quelle_b.yaml").write_text(
            "type: file\npath: b.gpkg\nvalue_field: db\nindicators:\n  lden:\n  lnight:\n", encoding="utf-8"
        )
        self.enterContext(patch.object(NoiseSourceStorage, "directory", directory))

    def test_region_sources_are_resolved_in_order(self):
        region = RegionDefinition(key="r", display_name="R", noise_sources=("quelle_a", "quelle_b"))
        configs = NoiseSourceStorage.for_region(region)
        self.assertEqual([(c.path, c.indicator) for c in configs],
                         [("a.gpkg", "lden"), ("b.gpkg", "lden"), ("b.gpkg", "lnight")])

    def test_unknown_source_lists_the_available_ones(self):
        with self.assertRaisesRegex(ValueError, "quelle_a, quelle_b"):
            NoiseSourceStorage.get("quelle_c")

    def test_region_references_one_or_several_sources(self):
        def parse(noise):
            return RegionStorage._parse("test", {"display_name": "Test", "noise": noise}).noise_sources

        self.assertEqual(parse("quelle_a"), ("quelle_a",))
        self.assertEqual(parse(["quelle_a", " quelle_b "]), ("quelle_a", "quelle_b"))
        self.assertEqual(RegionStorage._parse("test", {"display_name": "Test"}).noise_sources, ())

    def test_invalid_region_references_are_rejected(self):
        for noise in ["quelle_c", ["quelle_a", "quelle_c"], [""], 5, {"type": "wfs"}]:
            with self.subTest(noise=noise), self.assertRaises(ValueError):
                RegionStorage._parse("test", {"display_name": "Test", "noise": noise})


class ShippedNoiseSourcesTests(unittest.TestCase):
    def test_every_shipped_source_is_valid(self):
        names = NoiseSourceStorage.available()
        self.assertIn("berlin_umweltatlas_2022", names)
        for name in names:
            with self.subTest(name=name):
                self.assertTrue(NoiseSourceStorage.get(name))

    def test_berlin_uses_the_facade_points_of_the_umweltatlas(self):
        region = RegionStorage.get("Berlin")
        configs = NoiseSourceStorage.for_region(region)
        self.assertEqual({c.indicator for c in configs}, {"lden", "lnight"})
        self.assertEqual({c.type for c in configs}, {"wfs"})

    def test_munich_uses_the_lfu_rasters(self):
        configs = NoiseSourceStorage.for_region(RegionStorage.get("München"))
        self.assertEqual([c.type for c in configs], ["wms_raster", "wms_raster"])
        self.assertEqual({c.indicator for c in configs}, {"lden", "lnight"})


if __name__ == "__main__":
    unittest.main()
