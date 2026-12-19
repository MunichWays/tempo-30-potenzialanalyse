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

``annotate_with_sources`` additionally returns the loud sources themselves:
every building / facade point at or above the threshold of at least one
indicator that is assigned to a segment (see ``loud_sources``). After they
are marked (``NoisePotential.mark_sources``), ``by_building`` bundles facade
points onto the residential building they belong to.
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
# Maximum distance of a facade level point from the outline of its building
POINT_BUILDING_DISTANCE_M = 5.0


BUILDING = "building"
FACADE_POINT = "facade_point"


class NoiseAnnotation:
    @staticmethod
    def annotate(
        streets_gdf: gpd.GeoDataFrame,
        noise_layers: dict[str, NoiseLayer] | None,
        buildings_gdf: gpd.GeoDataFrame | None = None,
        *,
        point_max_distance_m: float = POINT_MAX_DISTANCE_M,
    ) -> gpd.GeoDataFrame:
        return NoiseAnnotation.annotate_with_sources(
            streets_gdf, noise_layers, buildings_gdf, point_max_distance_m=point_max_distance_m
        )[0]

    @staticmethod
    def annotate_with_sources(
        streets_gdf: gpd.GeoDataFrame,
        noise_layers: dict[str, NoiseLayer] | None,
        buildings_gdf: gpd.GeoDataFrame | None = None,
        *,
        point_max_distance_m: float = POINT_MAX_DISTANCE_M,
    ) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame | None]:
        """
        The annotated street segments (index reset to 0..n-1) and the loud
        sources next to them (``loud_sources``; None without noise data).
        """
        if not noise_layers or streets_gdf is None or streets_gdf.empty:
            return streets_gdf, None

        streets = streets_gdf.reset_index(drop=True).copy()
        lines = streets[["geometry"]].to_crs(METRIC_CRS)
        buildings = None
        sources = []

        for indicator, layer in noise_layers.items():
            threshold = NOISE_THRESHOLDS_DB[indicator]
            if layer.kind == POINT:
                facades = layer.features
                count_name = f"noise_{indicator}_loud_points"
                keys = FACADE_POINT + ":" + facades.geometry.to_wkt().reset_index(drop=True)
            else:
                if buildings_gdf is None:
                    print(f"WARNING: No residential buildings, noise {indicator} skipped")
                    continue
                if buildings is None:
                    buildings = NoiseAnnotation._building_polygons(buildings_gdf)
                facades = NoiseAnnotation.facade_levels(buildings, layer)
                count_name = f"noise_{indicator}_loud_buildings"
                keys = BUILDING + ":" + facades["building_id"].astype(str).reset_index(drop=True)

            segment = NoiseAnnotation._nearest_segment(lines, facades, point_max_distance_m)
            maximum, loud = NoiseAnnotation._per_segment(lines, facades, segment, threshold)
            streets[f"noise_{indicator}_max"] = np.round(maximum, 1)
            streets[count_name] = loud
            sources.append(pd.DataFrame({
                "key": keys,
                "indicator": indicator,
                "level_db": facades["level_db"].to_numpy(),
                "segment": segment.to_numpy(),
                "geometry": facades.geometry.to_numpy(),
            }))

        return streets, NoiseAnnotation.loud_sources(sources, buildings_gdf)

    # ------------------------------------------------------------------
    # Loud sources
    # ------------------------------------------------------------------
    @staticmethod
    def loud_sources(sources: list[pd.DataFrame], buildings_gdf: gpd.GeoDataFrame | None) -> gpd.GeoDataFrame:
        """
        One row per building / facade point that is at or above the threshold
        of at least one indicator and assigned to a segment there:

        * ``kind``: ``building`` or ``facade_point``; ``osm_id`` of buildings,
        * ``noise_<ind>_db``: facade level per indicator (NaN = no data / not
          mapped, also for levels below the threshold of a pre-filtered source),
        * ``segment_<ind>``: row of the street segment it is assigned to,
        * geometry (EPSG:25832): building outline or facade point.
        """
        columns = ["kind", "osm_id"] + [
            column for indicator in NOISE_THRESHOLDS_DB
            for column in (f"noise_{indicator}_db", f"segment_{indicator}")
        ]
        long = pd.concat(sources, ignore_index=True) if sources else pd.DataFrame()
        if long.empty:
            return gpd.GeoDataFrame(columns=[*columns, "geometry"], geometry="geometry", crs=METRIC_CRS)

        long["loud"] = (
            long["level_db"] >= long["indicator"].map(NOISE_THRESHOLDS_DB)
        ) & long["segment"].notna()
        loud_keys = long.loc[long["loud"], "key"].unique()
        long = long[long["key"].isin(loud_keys)]

        wide = long.pivot_table(index="key", columns="indicator", values=["level_db", "segment"], aggfunc="first")
        table = pd.DataFrame(index=wide.index)
        table["kind"] = [key.split(":", 1)[0] for key in table.index]
        for indicator in NOISE_THRESHOLDS_DB:
            table[f"noise_{indicator}_db"] = (
                np.round(wide["level_db"][indicator], 1) if ("level_db", indicator) in wide else np.nan
            )
            table[f"segment_{indicator}"] = (
                wide["segment"][indicator].astype("Int64") if ("segment", indicator) in wide else pd.NA
            )

        geometry = long.drop_duplicates("key").set_index("key")["geometry"].reindex(table.index)
        table["osm_id"] = pd.NA
        is_building = table["kind"] == BUILDING
        if is_building.any() and buildings_gdf is not None:
            positions = np.array([int(key.split(":", 1)[1]) for key in table.index[is_building]])
            outlines = gpd.GeoSeries(buildings_gdf.geometry.to_numpy()[positions], crs=buildings_gdf.crs)
            geometry[is_building.to_numpy()] = outlines.to_crs(METRIC_CRS).to_numpy()
            if "osm_id" in buildings_gdf.columns:
                table.loc[is_building, "osm_id"] = buildings_gdf["osm_id"].to_numpy()[positions]

        return gpd.GeoDataFrame(
            table[columns].reset_index(drop=True),
            geometry=geometry.to_numpy(),
            crs=METRIC_CRS,
        )

    @staticmethod
    def by_building(sources: gpd.GeoDataFrame | None, buildings_gdf: gpd.GeoDataFrame | None) -> gpd.GeoDataFrame | None:
        """
        Marked loud sources (``potential_candidate``, ``street``) with every
        facade point bundled onto the residential building it lies at (within
        ``POINT_BUILDING_DISTANCE_M``): one row per building with the highest
        level per indicator, a candidate if any of its points is one, and the
        street of a candidate point (otherwise of its loudest point). Facade
        points at no residential building are left out.
        """
        if sources is None:
            return None
        is_point = sources["kind"] == FACADE_POINT
        if not is_point.any():
            return sources
        buildings = sources[~is_point]
        points = sources[is_point]
        if buildings_gdf is None or buildings_gdf.empty:
            print(f"WARNING: No residential buildings, {len(points):,} loud facade points not bundled")
            return buildings

        outlines = NoiseAnnotation._building_polygons(buildings_gdf)
        joined = gpd.sjoin_nearest(
            points[["geometry"]].to_crs(METRIC_CRS), outlines[["building_id", "geometry"]],
            how="inner", max_distance=POINT_BUILDING_DISTANCE_M,
        )
        joined = joined[~joined.index.duplicated(keep="first")]
        unmatched = len(points) - len(joined)
        if unmatched:
            print(f"Noise: {unmatched:,} of {len(points):,} loud facade points are at no residential building")
        points = points.loc[joined.index].assign(building_id=joined["building_id"].to_numpy())

        levels = [c for c in points.columns if c.startswith("noise_") and c.endswith("_db")]
        rank = points.assign(
            _rank=points["potential_candidate"].astype(int) * 1000 + points[levels].max(axis=1).fillna(0)
        ).sort_values("_rank", ascending=False)
        grouped = rank.groupby("building_id", sort=False)
        bundled = grouped[levels].max()
        bundled["potential_candidate"] = grouped["potential_candidate"].any()
        bundled["street"] = grouped["street"].first()
        positions = bundled.index.to_numpy()
        bundled["kind"] = BUILDING
        bundled["osm_id"] = (
            buildings_gdf["osm_id"].to_numpy()[positions] if "osm_id" in buildings_gdf.columns else pd.NA
        )
        geometry = gpd.GeoSeries(buildings_gdf.geometry.to_numpy()[positions], crs=buildings_gdf.crs).to_crs(sources.crs)
        bundled = gpd.GeoDataFrame(bundled.reset_index(drop=True), geometry=geometry.to_numpy(), crs=sources.crs)
        return gpd.GeoDataFrame(
            pd.concat([buildings, bundled[[c for c in buildings.columns if c in bundled.columns]]], ignore_index=True),
            geometry="geometry", crs=sources.crs,
        )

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
    def _nearest_segment(lines, points, max_distance_m) -> pd.Series:
        """Row of the nearest segment within ``max_distance_m`` per point (NaN if none), in point order."""
        points = points.reset_index(drop=True)
        if points.empty:
            return pd.Series(np.nan, index=points.index)
        joined = gpd.sjoin_nearest(points[["geometry"]], lines, how="inner", max_distance=max_distance_m)
        # A point equally close to two segments (e.g. at a junction) is returned
        # twice; assign it to one segment only so it is not counted twice
        joined = joined[~joined.index.duplicated(keep="first")]
        return joined["index_right"].reindex(points.index).astype(float)

    @staticmethod
    def _per_segment(lines, points, segment, threshold):
        nan = np.full(len(lines), np.nan)
        if points.empty:
            return nan, nan
        assigned = pd.DataFrame({"segment": segment.to_numpy(), "level_db": points["level_db"].to_numpy()})
        assigned = assigned.dropna(subset=["segment"])
        maximum = assigned.groupby("segment")["level_db"].max().reindex(lines.index)
        loud = (
            assigned[assigned["level_db"] >= threshold].groupby("segment").size()
            .reindex(lines.index)
        )
        loud = loud.where(maximum.isna(), loud.fillna(0))
        return maximum.to_numpy(), loud.to_numpy()
