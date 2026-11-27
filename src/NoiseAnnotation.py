"""
Attach noise exposure to street segments.

Per indicator (lden / lnight) every segment gets:

* ``noise_<ind>_max``: highest level next to the segment in dB(A), and
* for contour polygons ``noise_<ind>_share``: share of the segment length
  inside bands at or above the threshold (``NOISE_THRESHOLDS_DB``), or
* for facade points ``noise_<ind>_loud_points``: number of facade points at or
  above the threshold whose nearest segment is this one.

Segments without any noise data next to them get NaN: they were either not
mapped (strategic noise maps only cover major roads and agglomerations) or are
below the lowest mapped band. NaN does not mean "quiet".
"""

import geopandas as gpd
import numpy as np

from DataRetrieval.NoiseDataRetrieval import METRIC_CRS, POINT, NoiseLayer
from PotentialCalculation.NoisePotential import NOISE_THRESHOLDS_DB

# Contour polygons: search distance around the segment centre line
BUFFER_M = 10.0
# Facade points: maximum distance from a facade point to its nearest segment
POINT_MAX_DISTANCE_M = 40.0


class NoiseAnnotation:
    @staticmethod
    def annotate(
        streets_gdf: gpd.GeoDataFrame,
        noise_layers: dict[str, NoiseLayer] | None,
        *,
        buffer_m: float = BUFFER_M,
        point_max_distance_m: float = POINT_MAX_DISTANCE_M,
    ) -> gpd.GeoDataFrame:
        if not noise_layers or streets_gdf is None or streets_gdf.empty:
            return streets_gdf

        streets = streets_gdf.reset_index(drop=True).copy()
        lines = streets[["geometry"]].to_crs(METRIC_CRS)

        for indicator, layer in noise_layers.items():
            threshold = NOISE_THRESHOLDS_DB[indicator]
            if layer.kind == POINT:
                maximum, extra = NoiseAnnotation._from_points(
                    lines, layer.features, threshold, point_max_distance_m
                )
                extra_name = f"noise_{indicator}_loud_points"
            else:
                maximum, extra = NoiseAnnotation._from_polygons(
                    lines, layer.features, threshold, buffer_m
                )
                extra_name = f"noise_{indicator}_share"

            streets[f"noise_{indicator}_max"] = maximum.round(1)
            streets[extra_name] = extra

        return streets

    @staticmethod
    def _from_polygons(lines, contours, threshold, buffer_m):
        nan = np.full(len(lines), np.nan)
        if contours.empty:
            return nan, nan

        # buffer(0) of a line is empty, so without buffer the line itself is used
        search_area = lines.geometry.buffer(buffer_m) if buffer_m > 0 else lines.geometry
        buffered = gpd.GeoDataFrame(geometry=search_area, crs=METRIC_CRS)
        joined = gpd.sjoin(buffered, contours[["level_db", "geometry"]], predicate="intersects")
        maximum = joined.groupby(level=0)["level_db"].max().reindex(lines.index)

        share = np.where(maximum.notna(), 0.0, np.nan)
        loud = contours[contours["level_db"] >= threshold]
        candidates = maximum.index[maximum >= threshold]
        if not loud.empty and len(candidates):
            loud_area = loud.geometry.union_all().buffer(buffer_m)
            segment = lines.geometry.loc[candidates]
            length = segment.length
            inside = segment.intersection(loud_area).length
            share[candidates] = np.where(length > 0, inside / length.where(length > 0, 1), 1.0)

        return maximum.to_numpy(), np.round(share, 2)

    @staticmethod
    def _from_points(lines, points, threshold, max_distance_m):
        nan = np.full(len(lines), np.nan)
        if points.empty:
            return nan, nan

        joined = gpd.sjoin_nearest(
            points[["level_db", "geometry"]],
            lines,
            how="inner",
            max_distance=max_distance_m,
        )
        # A point equally close to two segments (e.g. at a junction) is returned
        # twice; assign it to one segment only so it is not counted twice
        joined = joined[~joined.index.duplicated(keep="first")]
        grouped = joined.groupby("index_right")["level_db"]
        maximum = grouped.max().reindex(lines.index)
        loud_points = (
            joined[joined["level_db"] >= threshold].groupby("index_right").size()
            .reindex(lines.index)
        )
        loud_points = loud_points.where(maximum.isna(), loud_points.fillna(0))
        return maximum.to_numpy(), loud_points.to_numpy()
