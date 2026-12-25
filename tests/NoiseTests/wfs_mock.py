"""Test helpers for WFS noise sources: a paging WFS mock and a test region."""

from unittest.mock import Mock

import geopandas as gpd
from shapely.geometry import Point, box

from Model.NoiseLayer import METRIC_CRS
from Model.NoiseSourceConfig import NoiseSourceConfig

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
