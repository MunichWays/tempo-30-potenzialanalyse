"""
Step 2 of the noise evaluation: from buildings to street segments.

Every residential building with a noise level (step 1, ``BuildingNoise``) is
assigned to the street segment nearest to its loudest facade (within
``MAX_DISTANCE_M``), separately per indicator: the noise usually comes from
the street the loudest facade faces. Only roads that carry the traffic are
considered (``NOISE_SOURCE_ROADS``): a driveway, bus bay or footway in front
of the house would otherwise take the building away from the main road.
Every segment then gets per indicator:

* ``noise_<ind>_max``: highest building level next to the segment in dB(A),
* ``noise_<ind>_loud_buildings``: how many of these buildings are at or above
  the base threshold of the region (``NoiseThresholds``).

Segments without any building with data next to them get NaN: no residential
building there, not mapped (strategic noise maps only cover major roads and
agglomerations) or below the lowest mapped band. NaN does not mean "quiet".
"""

import geopandas as gpd
import numpy as np
import pandas as pd

from Model.NoiseLayer import METRIC_CRS
from Model.NoiseThresholds import DEFAULT_NOISE_THRESHOLDS, NoiseThresholds

# Maximum distance from the loudest facade of a building to its segment
MAX_DISTANCE_M = 40.0

# highway=* values of roads that buildings are assigned to. Not included:
# service (driveways, parking aisles, courtyards), bus_stop / platform,
# track, pedestrian, footway, cycleway, path, steps, construction, ...
NOISE_SOURCE_ROADS = frozenset({
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link", "unclassified",
    "residential", "living_street", "road", "busway",
})


class SegmentNoise:
    @staticmethod
    def assign(
        streets_gdf: gpd.GeoDataFrame,
        building_noise: gpd.GeoDataFrame | None,
        *,
        max_distance_m: float = MAX_DISTANCE_M,
        thresholds: NoiseThresholds = DEFAULT_NOISE_THRESHOLDS,
    ) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame | None]:
        """
        The street segments (index reset to 0..n-1) with the noise columns,
        and ``building_noise`` with ``segment_<ind>``: the row of the segment
        each building is assigned to per indicator (NA if none is near).
        """
        if building_noise is None or streets_gdf is None or streets_gdf.empty:
            return streets_gdf, building_noise

        streets = streets_gdf.reset_index(drop=True).copy()
        lines = SegmentNoise.noise_source_roads(streets)[["geometry"]].to_crs(METRIC_CRS)
        buildings = building_noise.copy()

        for indicator, threshold in thresholds.base_db.items():
            level_column = f"noise_{indicator}_db"
            if level_column not in buildings.columns:
                continue
            segment = SegmentNoise.nearest_segment(lines, buildings[f"facade_{indicator}"], max_distance_m)
            buildings[f"segment_{indicator}"] = segment.astype("Int64")

            assigned = pd.DataFrame({"segment": segment, "level_db": buildings[level_column]}).dropna()
            maximum = assigned.groupby("segment")["level_db"].max().reindex(streets.index)
            loud = (
                assigned[assigned["level_db"] >= threshold].groupby("segment").size()
                .reindex(streets.index)
            )
            streets[f"noise_{indicator}_max"] = np.round(maximum.to_numpy(), 1)
            streets[f"noise_{indicator}_loud_buildings"] = loud.where(maximum.isna(), loud.fillna(0)).to_numpy()

        return streets, buildings

    @staticmethod
    def noise_source_roads(streets: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        """The segments buildings can be assigned to (all of them if the road type is unknown)."""
        if "highway" not in streets.columns:
            return streets
        return streets[streets["highway"].isin(NOISE_SOURCE_ROADS)]

    @staticmethod
    def nearest_segment(lines: gpd.GeoDataFrame, facades: pd.Series, max_distance_m: float) -> pd.Series:
        """Row of the nearest segment within ``max_distance_m`` per facade point (NaN if none or no point)."""
        has_point = facades.notna()
        result = pd.Series(np.nan, index=facades.index)
        if not has_point.any():
            return result
        points = gpd.GeoDataFrame(geometry=facades[has_point].to_numpy(), crs=METRIC_CRS, index=facades.index[has_point])
        joined = gpd.sjoin_nearest(points, lines, how="inner", max_distance=max_distance_m)
        # A point equally close to two segments (e.g. at a junction) is returned
        # twice; assign it to one segment only so it is not counted twice
        joined = joined[~joined.index.duplicated(keep="first")]
        result.loc[joined.index] = joined["index_right"].to_numpy()
        return result
