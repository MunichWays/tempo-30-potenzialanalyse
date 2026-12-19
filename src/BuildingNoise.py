"""
Step 1 of the noise evaluation: noise levels at residential buildings.

What counts is the noise at residential facades, not on the carriageway (on
the carriageway every main road is loud). Streets play no role in this step.
Per indicator (lden / lnight):

* area-based maps (contour polygons, rasters) are read along the outline of
  every residential building (its facades): the loudest value becomes the
  building's level, located at its loudest facade. The maps also carry
  values inside building outlines (an empty raster cell means "below the
  lowest mapped band", not "building"), so no distance to the wall is
  needed; reading further out would reach into the street space and
  overstate the facade level;
* facade level points (e.g. Berlin) are bundled onto the residential building
  they lie at: its loudest point becomes the building's level and location.

The result has one row per residential building with data (see
``from_layers``). Step 2 (``SegmentNoise``) assigns the buildings to street
segments.
"""

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from Model.NoiseLayer import METRIC_CRS, POINT, NoiseLayer

# Spacing of the sample points along the facades
FACADE_STEP_M = 5.0
# Maximum distance of a facade level point from the outline of its building
POINT_BUILDING_DISTANCE_M = 5.0


class BuildingNoise:
    @staticmethod
    def from_layers(
        noise_layers: dict[str, NoiseLayer] | None,
        buildings_gdf: gpd.GeoDataFrame | None,
    ) -> gpd.GeoDataFrame | None:
        """
        One row per residential building with data in at least one indicator:

        * ``osm_id`` and address (``street``, ``housenumber``) of the building,
        * ``noise_<ind>_db``: level at its loudest facade (NaN = no data: not
          mapped, or below the lowest mapped band / pre-filtered value),
        * ``facade_<ind>``: location of that facade (shapely point, EPSG:25832),
        * geometry: the building outline (EPSG:25832).

        None without noise layers or without residential buildings.
        """
        if not noise_layers:
            return None
        if buildings_gdf is None:
            print("WARNING: No residential buildings, noise criterion skipped")
            return None

        outlines = BuildingNoise.building_polygons(buildings_gdf)
        per_indicator = []
        for indicator, layer in noise_layers.items():
            if layer.kind == POINT:
                levels = BuildingNoise.bundle_points(outlines, layer)
            else:
                levels = BuildingNoise.facade_levels(outlines, layer)
            per_indicator.append(
                pd.DataFrame({
                    f"noise_{indicator}_db": levels["level_db"].to_numpy(),
                    f"facade_{indicator}": levels.geometry.to_numpy(),
                }, index=levels["building_id"].to_numpy())
            )

        table = pd.concat(per_indicator, axis=1)        # outer join on building_id
        positions = table.index.to_numpy(dtype=np.int64)
        for position, column in enumerate(("osm_id", "street", "housenumber")):
            table.insert(position, column, buildings_gdf[column].to_numpy()[positions]
                         if column in buildings_gdf.columns else None)
        geometry = gpd.GeoSeries(buildings_gdf.geometry.to_numpy()[positions], crs=buildings_gdf.crs)
        return gpd.GeoDataFrame(
            table.reset_index(drop=True), geometry=geometry.to_crs(METRIC_CRS).to_numpy(), crs=METRIC_CRS
        )

    # ------------------------------------------------------------------
    # Area-based maps: sample along the facades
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

        rings = shapely.get_exterior_ring(buildings.geometry.to_numpy())
        owner, points = BuildingNoise._sample_along(rings, FACADE_STEP_M)
        owner = buildings["building_id"].to_numpy()[owner]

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

    # ------------------------------------------------------------------
    # Facade level points: bundle onto their building
    # ------------------------------------------------------------------
    @staticmethod
    def bundle_points(buildings: gpd.GeoDataFrame, layer: NoiseLayer) -> gpd.GeoDataFrame:
        """
        The loudest facade level point of every building (within
        ``POINT_BUILDING_DISTANCE_M`` of its outline): ``building_id``,
        ``level_db`` and the point. Points at no residential building are
        left out.
        """
        points = layer.features.reset_index(drop=True)
        empty = gpd.GeoDataFrame({"building_id": [], "level_db": []}, geometry=[], crs=METRIC_CRS)
        if buildings.empty or points.empty:
            return empty

        joined = gpd.sjoin_nearest(
            points[["level_db", "geometry"]].to_crs(METRIC_CRS), buildings[["building_id", "geometry"]],
            how="inner", max_distance=POINT_BUILDING_DISTANCE_M,
        )
        # A point equally close to two buildings is returned twice; keep one
        joined = joined[~joined.index.duplicated(keep="first")]
        unmatched = len(points) - len(joined)
        if unmatched:
            print(f"Noise {layer.indicator}: {unmatched:,} of {len(points):,} facade points are at no residential building")
        if joined.empty:
            return empty

        loudest = joined.loc[joined.groupby("building_id")["level_db"].idxmax()]
        return gpd.GeoDataFrame(
            loudest[["building_id", "level_db"]].reset_index(drop=True),
            geometry=loudest.geometry.to_numpy(),
            crs=METRIC_CRS,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def building_polygons(buildings_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        """Single polygons in EPSG:25832, with the position of their building as building_id."""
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
