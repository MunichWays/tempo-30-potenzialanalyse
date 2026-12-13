import contextlib
import io
import unittest
from unittest.mock import Mock, patch

import requests
from shapely.geometry import Point

from DataRetrieval.Noise.WfsNoiseLoader import WfsNoiseLoader
from Model.NoiseLayer import METRIC_CRS

from .wfs_mock import INSIDE, REGION_POLYGON, WfsMock, point_feature, wfs_source


class WfsNoiseLoaderTests(unittest.TestCase):
    def setUp(self):
        self.loader = WfsNoiseLoader(page_size=2)
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def load(self, source, wfs):
        with patch("requests.get", side_effect=wfs), patch("time.sleep"):
            return self.loader.load(source, REGION_POLYGON)

    def test_all_pages_are_fetched_as_raw_features(self):
        wfs = WfsMock([
            point_feature(INSIDE, 66.2),
            point_feature(Point(INSIDE.x + 10, INSIDE.y), "70-75"),
            point_feature(Point(INSIDE.x + 20, INSIDE.y), None),
        ])

        raw = self.load(wfs_source(), wfs)

        self.assertEqual([r["STARTINDEX"] for r in wfs.requests], [0, 2])
        self.assertEqual(raw.crs, METRIC_CRS)
        self.assertEqual(list(raw["db"]), [66.2, "70-75", None])   # not normalised yet

    def test_bbox_parameter_without_filter_and_cql_bbox_with_filter(self):
        self.load(wfs_source(), wfs := WfsMock([]))
        self.assertIn("BBOX", wfs.requests[0])
        self.assertTrue(wfs.requests[0]["BBOX"].endswith("urn:ogc:def:crs:EPSG::25832"))
        self.assertNotIn("CQL_FILTER", wfs.requests[0])

        source = wfs_source(cql_filter="db >= 65", geometry_field="geom")
        self.load(source, wfs := WfsMock([]))
        self.assertNotIn("BBOX", wfs.requests[0])
        self.assertRegex(wfs.requests[0]["CQL_FILTER"], r"^BBOX\(geom,.*\) AND \(db >= 65\)$")
        self.assertEqual(wfs.requests[0]["PROPERTYNAME"], "db,geom")

    def test_empty_layer_keeps_the_value_field(self):
        raw = self.load(wfs_source(), WfsMock([]))
        self.assertTrue(raw.empty)
        self.assertIn("db", raw.columns)

    def test_unreachable_service_raises_after_retries(self):
        failing = Mock(side_effect=requests.exceptions.ConnectionError("offline"))
        with self.assertRaises(RuntimeError):
            self.load(wfs_source(), failing)
        self.assertEqual(failing.call_count, 4)


if __name__ == "__main__":
    unittest.main()
