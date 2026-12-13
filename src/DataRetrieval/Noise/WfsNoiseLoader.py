import geopandas as gpd
from shapely.geometry.base import BaseGeometry

from DataRetrieval.Noise.HttpRetry import get_with_retry
from Model.NoiseSourceConfig import NoiseSourceConfig


class WfsNoiseLoader:
    """Noise contours or facade points from an OGC WFS 2.0 (GeoJSON output, paged)."""

    returns_raster = False
    cached = True

    def __init__(self, timeout: int = 120, page_size: int = 10_000):
        self.timeout = timeout
        self.page_size = page_size

    def load(self, source: NoiseSourceConfig, region_polygon: BaseGeometry) -> gpd.GeoDataFrame:
        """Raw features of the layer inside the bounds of the region (WGS84 polygon), in ``source.crs``."""
        minx, miny, maxx, maxy = (
            gpd.GeoSeries([region_polygon], crs="EPSG:4326").to_crs(source.crs).total_bounds
        )
        params = {
            "SERVICE": "WFS",
            "VERSION": "2.0.0",
            "REQUEST": "GetFeature",
            "TYPENAMES": source.layer,
            "OUTPUTFORMAT": "application/json",
            "SRSNAME": source.crs,
            "COUNT": self.page_size,
        }
        if source.geometry_field:
            params["PROPERTYNAME"] = f"{source.value_field},{source.geometry_field}"

        if source.cql_filter:
            # BBOX and CQL_FILTER are mutually exclusive in GeoServer
            spatial = (
                f"BBOX({source.geometry_field},{minx},{miny},{maxx},{maxy}) AND "
                if source.geometry_field else ""
            )
            params["CQL_FILTER"] = f"{spatial}({source.cql_filter})"
        else:
            epsg = source.crs.split(":")[-1]
            params["BBOX"] = f"{minx},{miny},{maxx},{maxy},urn:ogc:def:crs:EPSG::{epsg}"

        print(f"Downloading noise data {source.layer} ...")
        features = []
        start = 0
        while True:
            page = get_with_retry(
                source.url, {**params, "STARTINDEX": start}, lambda response: response.json(), self.timeout
            )
            page_features = page.get("features", [])
            features.extend(page_features)
            start += len(page_features)
            matched = page.get("numberMatched")
            if len(page_features) < self.page_size or (
                isinstance(matched, int) and start >= matched
            ):
                break
            print(f"  {start:,} / {matched if isinstance(matched, int) else '?'} features")

        if not features:
            return gpd.GeoDataFrame({source.value_field: []}, geometry=[], crs=source.crs)
        return gpd.GeoDataFrame.from_features(features, crs=source.crs)
