import contextlib
import io
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import geopandas as gpd
import requests
from shapely.geometry import Point, box

from DataRetrieval.NoiseDataRetrieval import (
    METRIC_CRS,
    POINT,
    POLYGON,
    NoiseDataRetrieval,
    parse_level,
)
from RegionDefinition import NoiseSourceConfig, RegionDefinition
from RegionStorage import RegionStorage

# Region polygon in WGS84 and the same area in EPSG:25832
REGION_POLYGON = box(11.30, 48.16, 11.32, 48.17)
REGION_METRIC = gpd.GeoSeries([REGION_POLYGON], crs="EPSG:4326").to_crs(METRIC_CRS).iloc[0]
INSIDE = REGION_METRIC.centroid
OUTSIDE = Point(INSIDE.x + 5_000, INSIDE.y)


def wfs_source(**overrides) -> NoiseSourceConfig:
    values = dict(
        indicator="lden", type="wfs", value_field="db", url="https://wfs.test/noise",
        layer="noise:lden", crs=METRIC_CRS, attribution="Testquelle",
    )
    values.update(overrides)
    return NoiseSourceConfig(**values)


def region_with(*sources) -> RegionDefinition:
    return RegionDefinition(key="testregion", display_name="Testregion", noise=tuple(sources))


def point_feature(point: Point, level) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [point.x, point.y]},
        "properties": {"db": level},
    }


class WfsMock:
    """Serves a list of GeoJSON features page by page, like a WFS 2.0 GetFeature."""

    def __init__(self, features):
        self.features = features
        self.requests = []

    def __call__(self, url, params=None, timeout=None, **kwargs):
        self.requests.append(params)
        start, count = params["STARTINDEX"], params["COUNT"]
        page = self.features[start:start + count]
        response = Mock()
        response.raise_for_status = Mock()
        response.json.return_value = {
            "type": "FeatureCollection",
            "features": page,
            "numberMatched": len(self.features),
        }
        return response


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


class NoiseRetrievalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_dir = Path(tmp.name)
        self.retrieval = NoiseDataRetrieval(cache_dir=self.tmp_dir / "cache", page_size=2)
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def fetch(self, region, wfs=None):
        with patch("requests.get", side_effect=wfs or WfsMock([])), patch("time.sleep"):
            return self.retrieval.fetch_for_region(region, REGION_POLYGON)

    def test_wfs_points_are_paged_parsed_and_clipped(self):
        wfs = WfsMock([
            point_feature(INSIDE, 66.2),
            point_feature(Point(INSIDE.x + 10, INSIDE.y), "70-75"),
            point_feature(OUTSIDE, 80),
            point_feature(Point(INSIDE.x + 20, INSIDE.y), None),
        ])

        layers = self.fetch(region_with(wfs_source()), wfs)

        self.assertEqual(len(wfs.requests), 2)
        self.assertEqual([r["STARTINDEX"] for r in wfs.requests], [0, 2])
        layer = layers["lden"]
        self.assertEqual(layer.kind, POINT)
        self.assertEqual(layer.attribution, "Testquelle")
        self.assertEqual(layer.features.crs, METRIC_CRS)
        self.assertEqual(sorted(layer.features["level_db"]), [66.2, 70.0])

    def test_bbox_parameter_without_filter_and_cql_bbox_with_filter(self):
        self.fetch(region_with(wfs_source()), wfs := WfsMock([]))
        self.assertIn("BBOX", wfs.requests[0])
        self.assertTrue(wfs.requests[0]["BBOX"].endswith("urn:ogc:def:crs:EPSG::25832"))
        self.assertNotIn("CQL_FILTER", wfs.requests[0])

        source = wfs_source(cql_filter="db >= 65", geometry_field="geom", layer="noise:other")
        self.fetch(region_with(source), wfs := WfsMock([]))
        self.assertNotIn("BBOX", wfs.requests[0])
        self.assertRegex(wfs.requests[0]["CQL_FILTER"], r"^BBOX\(geom,.*\) AND \(db >= 65\)$")
        self.assertEqual(wfs.requests[0]["PROPERTYNAME"], "db,geom")

    def test_downloads_are_cached(self):
        wfs = WfsMock([point_feature(INSIDE, 66.0)])
        first = self.fetch(region_with(wfs_source()), wfs)
        second = self.fetch(region_with(wfs_source()), offline := Mock(side_effect=AssertionError))

        self.assertEqual(len(wfs.requests), 1)
        offline.assert_not_called()
        self.assertEqual(list(second["lden"].features["level_db"]), list(first["lden"].features["level_db"]))
        self.assertEqual(len(list((self.tmp_dir / "cache").glob("testregion_lden_*.gpkg"))), 1)

    def test_unreachable_service_raises_after_retries(self):
        failing = Mock(side_effect=requests.exceptions.ConnectionError("offline"))
        with self.assertRaises(RuntimeError):
            self.fetch(region_with(wfs_source()), failing)
        self.assertEqual(failing.call_count, 4)

    def test_file_with_contour_polygons_is_dissolved_per_band(self):
        x, y = INSIDE.x, INSIDE.y
        contours = gpd.GeoDataFrame(
            {"band": ["65-70", "65-70", "55-60"]},
            geometry=[box(x, y, x + 50, y + 50), box(x + 50, y, x + 100, y + 50), box(x - 50, y, x, y + 50)],
            crs=METRIC_CRS,
        ).to_crs("EPSG:4326")
        path = self.tmp_dir / "contours.gpkg"
        contours.to_file(path, driver="GPKG")

        source = NoiseSourceConfig(indicator="lnight", type="file", value_field="band", path=str(path))
        layers = self.fetch(region_with(source))

        layer = layers["lnight"]
        self.assertEqual(layer.kind, POLYGON)
        self.assertEqual(sorted(layer.features["level_db"]), [55.0, 65.0])
        loud = layer.features.set_index("level_db").geometry[65.0]
        self.assertAlmostEqual(loud.area, 100 * 50, delta=1)

    def test_missing_value_field_raises(self):
        wfs = WfsMock([point_feature(INSIDE, 66.0)])
        with self.assertRaises(ValueError):
            self.fetch(region_with(wfs_source(value_field="does_not_exist")), wfs)


class NoiseRegionConfigTests(unittest.TestCase):
    def test_noise_section_is_parsed(self):
        region = RegionStorage._parse("test", {
            "display_name": "Test",
            "noise": [
                {"indicator": "Lden", "type": "wfs", "url": "https://x", "layer": "a:b",
                 "value_field": "db", "crs": "EPSG:25833", "cql_filter": "db >= 65"},
                {"indicator": "lnight", "type": "file", "path": "data/noise/x.gpkg",
                 "value_field": "klasse", "value_map": {1: 55, 2: 60}},
            ],
        })

        lden, lnight = region.noise
        self.assertEqual((lden.indicator, lden.crs, lden.cql_filter), ("lden", "EPSG:25833", "db >= 65"))
        self.assertEqual(lnight.crs, "EPSG:25832")
        self.assertEqual(lnight.value_map, (("1", 55.0), ("2", 60.0)))

    def test_regions_without_noise_section_have_no_sources(self):
        self.assertEqual(RegionStorage._parse("test", {"display_name": "Test"}).noise, ())

    def test_invalid_noise_sections_are_rejected(self):
        invalid = [
            "not a list",
            [{"indicator": "laeq", "type": "wfs", "url": "u", "layer": "l", "value_field": "v"}],
            [{"indicator": "lden", "type": "wms", "url": "u", "layer": "l", "value_field": "v"}],
            [{"indicator": "lden", "type": "wfs", "url": "u", "value_field": "v"}],
            [{"indicator": "lden", "type": "file", "value_field": "v"}],
            [{"indicator": "lden", "type": "file", "path": "p"}],
            [{"indicator": "lden", "type": "file", "path": "p", "value_field": "v", "value_map": {1: "x"}}],
        ]
        for noise in invalid:
            with self.subTest(noise=noise), self.assertRaises(ValueError):
                RegionStorage._parse("test", {"display_name": "Test", "noise": noise})

    def test_berlin_configuration_is_valid(self):
        region = RegionStorage.get("Berlin")
        self.assertEqual({source.indicator for source in region.noise}, {"lden", "lnight"})


if __name__ == "__main__":
    unittest.main()
