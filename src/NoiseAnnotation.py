"""
Attach noise exposure to street segments.

What counts is the noise at residential facades, not on the carriageway (on
the carriageway every main road is loud). Per indicator (lden / lnight):

* facade level points (e.g. Berlin) are used directly;
* area-based maps (contour polygons, rasters) are read just outside the
  outline of every residential building: the loudest value becomes the
  building's facade level, located at its loudest facade.

Every facade point / building is assigned to its nearest street segment
(within ``POINT_MAX_DISTANCE_M``). Every segment then gets:

* ``noise_<ind>_max``: highest facade level next to the segment in dB(A),
* ``noise_<ind>_loud_points`` (facade points) or
  ``noise_<ind>_loud_buildings`` (area-based maps): how many of them are at or
  above the threshold (``NOISE_THRESHOLDS_DB``).

Segments without any facade data next to them get NaN: no residential building
there, not mapped (strategic noise maps only cover major roads and
agglomerations) or below the lowest mapped band. NaN does not mean "quiet".
"""

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from Model.NoiseLayer import METRIC_CRS, POINT, NoiseLayer
from PotentialCalculation.NoisePotential import NOISE_THRESHOLDS_DB

# Maximum distance from a facade point / loudest facade to its nearest segment
POINT_MAX_DISTANCE_M = 40.0
# Distances outside the building outline at which area-based maps are read:
# close to the wall and one 10 m raster cell further out (the cells of the
# building itself may carry no value)
FACADE_OFFSETS_M = (2.0, 7.0)
# Spacing of the sample points along the facade
FACADE_STEP_M = 5.0


class NoiseAnnotation:
    @staticmethod
    def annotate(
        streets_gdf: gpd.GeoDataFrame,
        noise_layers: dict[str, NoiseLayer] | None,
        buildings_gdf: gpd.GeoDataFrame | None = None,
        *,
        point_max_distance_m: float = POINT_MAX_DISTANCE_M,
    ) -> gpd.GeoDataFrame:
        if not noise_layers or streets_gdf is None or streets_gdf.empty:
            return streets_gdf

        streets = streets_gdf.reset_index(drop=True).copy()
        lines = streets[["geometry"]].to_crs(METRIC_CRS)
        buildings = None

        for indicator, layer in noise_layers.items():
            threshold = NOISE_THRESHOLDS_DB[indicator]
            if layer.kind == POINT:
                facades = layer.features
                count_name = f"noise_{indicator}_loud_points"
            else:
                if buildings_gdf is None:
                    print(f"WARNING: No residential buildings, noise {indicator} skipped")
                    continue
                if buildings is None:
                    buildings = NoiseAnnotation._building_polygons(buildings_gdf)
                facades = NoiseAnnotation.facade_levels(buildings, layer)
                count_name = f"noise_{indicator}_loud_buildings"

            maximum, loud = NoiseAnnotation._from_points(
                lines, facades, threshold, point_max_distance_m
            )
            streets[f"noise_{indicator}_max"] = np.round(maximum, 1)
            streets[count_name] = loud

        return streets

    # ------------------------------------------------------------------
    # Facade levels of buildings
    # ------------------------------------------------------------------
    @staticmethod
    def facade_levels(buildings: gpd.GeoDataFrame, layer: NoiseLayer) -> gpd.GeoDataFrame:
        """
        One point per building with data: the location of its loudest facade
        sample and its level (``level_db``). ``buildings`` are polygons in
        EPSG:25832 with a ``building_id`` column.
        """
        empty = gpd.GeoDataFrame({"building_id": [], "level_db": []}, geometry=[], crs=METRIC_CRS)
        if buildings.empty or layer.size == 0:
            return empty

        rings = []
        owners = []
        for offset in FACADE_OFFSETS_M:
            rings.append(shapely.get_exterior_ring(shapely.buffer(buildings.geometry.to_numpy(), offset)))
            owners.append(buildings["building_id"].to_numpy())
        owner, points = NoiseAnnotation._sample_along(np.concatenate(rings), FACADE_STEP_M)
        owner = np.concatenate(owners)[owner]

        levels = layer.levels_at(points)

        samples = pd.DataFrame({"building_id": owner, "level_db": levels, "sample": np.arange(len(points))})
        samples = samples.dropna(subset=["level_db"])
        if samples.empty:
            return empty

        loudest = samples.loc[samples.groupby("building_id")["level_db"].idxmax()]
        return gpd.GeoDataFrame(
            loudest[["building_id", "level_db"]].reset_index(drop=True),
            geometry=points[loudest["sample"].to_numpy()],
            crs=METRIC_CRS,
        )

    @staticmethod
    def _building_polygons(buildings_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        """Single polygons in EPSG:25832, with the index of their building as building_id."""
        buildings = gpd.GeoDataFrame(
            {"building_id": np.arange(len(buildings_gdf))},
            geometry=buildings_gdf.geometry.to_numpy(),
            crs=buildings_gdf.crs,
        ).to_crs(METRIC_CRS)
        buildings = buildings.explode(index_parts=False)
        return buildings[buildings.geom_type == "Polygon"].reset_index(drop=True)

    @staticmethod
    def _sample_along(lines: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
        """Points every ``step`` metres along each line (at least two per line) and their line index."""
        counts = np.maximum(2, np.ceil(shapely.length(lines) / step).astype(np.int64) + 1)
        owner = np.repeat(np.arange(len(lines)), counts)
        starts = np.repeat(np.cumsum(counts) - counts, counts)
        fractions = (np.arange(len(owner)) - starts) / np.repeat(counts - 1, counts)
        return owner, shapely.line_interpolate_point(lines[owner], fractions, normalized=True)

    # ------------------------------------------------------------------
    # Facade points -> street segments
    # ------------------------------------------------------------------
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
        maximum = joined.groupby("index_right")["level_db"].max().reindex(lines.index)
        loud = (
            joined[joined["level_db"] >= threshold].groupby("index_right").size()
            .reindex(lines.index)
        )
        loud = loud.where(maximum.isna(), loud.fillna(0))
        return maximum.to_numpy(), loud.to_numpy()
