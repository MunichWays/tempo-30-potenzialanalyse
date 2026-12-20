import geopandas as gpd
import pandas as pd

from Model.PotentialCalculationResult import PotentialCalculationResult


# Levels in dB(A) from which a segment counts as loud. 65 / 55 are the usual
# trigger values of the noise action planning. Note: the guide values of the
# Lärmschutz-Richtlinien-StV refer to assessment levels (RLS-19) at residential
# buildings, not to Lden / Lnight; adjust the values here if needed.
NOISE_THRESHOLDS_DB = {
    "lden": 65.0,
    "lnight": 55.0,
}

# Minimum number of residential buildings next to a segment whose level is at
# or above the threshold. One is enough: a single affected residential
# building already justifies examining a speed limit, and counting more per
# segment would depend on how OpenStreetMap splits a street into ways (short
# pieces at junctions rarely get two buildings). Every potential can be
# traced to its buildings in the noise_buildings layer.
MIN_LOUD_BUILDINGS = 1


class NoisePotential:
    @staticmethod
    def find_tempo50_segments_with_high_noise(
        streets_gdf: gpd.GeoDataFrame,
        building_noise: gpd.GeoDataFrame | None = None,
        min_buildings: int = MIN_LOUD_BUILDINGS,
    ) -> PotentialCalculationResult:
        """
        OSM IDs of tempo-50/60 segments with enough loud buildings according
        to the noise columns of ``SegmentNoise.assign`` (any indicator
        suffices), and the rows of ``building_noise`` that make them loud.
        """
        if streets_gdf is None or streets_gdf.empty:
            return PotentialCalculationResult([], [])

        loud = pd.Series(False, index=streets_gdf.index)
        for qualifying in NoisePotential.loud_segments(streets_gdf, min_buildings).values():
            loud |= qualifying

        street_ids = streets_gdf.loc[loud, "osm_id"].drop_duplicates().tolist()
        source_ids = []
        if building_noise is not None and not building_noise.empty:
            candidate, _ = NoisePotential.candidates(streets_gdf, building_noise, min_buildings)
            source_ids = building_noise.index[candidate].tolist()
        return PotentialCalculationResult(street_ids=street_ids, opt_source_ids=source_ids)

    @staticmethod
    def loud_segments(
        streets_gdf: gpd.GeoDataFrame,
        min_buildings: int = MIN_LOUD_BUILDINGS,
    ) -> dict[str, pd.Series]:
        """Per indicator: which tempo-50/60 segments have at least ``min_buildings`` loud buildings."""
        tempo50_or_60 = (
            streets_gdf["maxspeed_class"].isin({"50", "60"})
            & (streets_gdf["conditional_speed"] != "30")
        )
        result = {}
        for indicator in NOISE_THRESHOLDS_DB:
            column = f"noise_{indicator}_loud_buildings"
            enough = (
                streets_gdf[column].fillna(0) >= min_buildings if column in streets_gdf.columns
                else pd.Series(False, index=streets_gdf.index)
            )
            result[indicator] = tempo50_or_60 & enough
        return result

    @staticmethod
    def loud(building_noise: gpd.GeoDataFrame) -> pd.Series:
        """Buildings at or above the threshold of at least one indicator and assigned to a segment there."""
        loud = pd.Series(False, index=building_noise.index)
        for indicator, threshold in NOISE_THRESHOLDS_DB.items():
            level, row = f"noise_{indicator}_db", f"segment_{indicator}"
            if level in building_noise.columns and row in building_noise.columns:
                loud |= (building_noise[level] >= threshold).fillna(False) & building_noise[row].notna()
        return loud

    @staticmethod
    def candidates(
        streets_gdf: gpd.GeoDataFrame,
        building_noise: gpd.GeoDataFrame,
        min_buildings: int = MIN_LOUD_BUILDINGS,
    ) -> tuple[pd.Series, pd.Series]:
        """
        For every building: whether it is loud in an indicator for which its
        segment has noise potential, and the row of the segment it belongs to
        (the one it makes loud, otherwise the one of its first loud indicator).
        """
        qualifying = NoisePotential.loud_segments(streets_gdf, min_buildings)
        candidate = pd.Series(False, index=building_noise.index)
        segment = pd.Series(pd.NA, index=building_noise.index, dtype="Int64")
        fallback = pd.Series(pd.NA, index=building_noise.index, dtype="Int64")
        for indicator, threshold in NOISE_THRESHOLDS_DB.items():
            level, row = f"noise_{indicator}_db", f"segment_{indicator}"
            if level not in building_noise.columns or row not in building_noise.columns:
                continue
            rows = building_noise[row].astype("Int64")
            is_loud = (building_noise[level] >= threshold).fillna(False) & rows.notna()
            makes_loud = is_loud & rows.map(qualifying[indicator]).eq(True)
            segment = segment.mask(segment.isna() & makes_loud, rows)
            fallback = fallback.mask(fallback.isna() & is_loud, rows)
            candidate |= makes_loud
        return candidate, segment.fillna(fallback)

    @staticmethod
    def mark_sources(
        streets_gdf: gpd.GeoDataFrame,
        building_noise: gpd.GeoDataFrame | None,
    ) -> gpd.GeoDataFrame | None:
        """The buildings with ``potential_candidate`` and the name of the segment they belong to (``noise_street``)."""
        if building_noise is None:
            return None
        marked = building_noise.copy()
        candidate, segment = NoisePotential.candidates(streets_gdf, marked)
        marked["potential_candidate"] = candidate.astype(bool)
        names = streets_gdf["name"] if "name" in streets_gdf.columns else pd.Series(None, index=streets_gdf.index)
        marked["noise_street"] = segment.map(names).astype(object).where(segment.notna(), None)
        return marked
