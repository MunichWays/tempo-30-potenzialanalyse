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

# Area-based maps: minimum number of residential buildings next to the segment
# whose facade level is at or above the threshold
MIN_LOUD_BUILDINGS = 2
# Facade level points: minimum number of loud facade points next to the segment
MIN_LOUD_POINTS = 3


class NoisePotential:
    @staticmethod
    def find_tempo50_segments_with_high_noise(
        streets_gdf: gpd.GeoDataFrame,
        loud_sources: gpd.GeoDataFrame | None = None,
        min_buildings: int = MIN_LOUD_BUILDINGS,
        min_points: int = MIN_LOUD_POINTS,
    ) -> PotentialCalculationResult:
        """
        OSM IDs of tempo-50/60 segments that are loud according to the noise
        columns added by ``NoiseAnnotation.annotate`` (any indicator suffices),
        and the row numbers of the ``loud_sources`` that make them loud.
        """
        if streets_gdf is None or streets_gdf.empty:
            return PotentialCalculationResult([], [])

        loud = pd.Series(False, index=streets_gdf.index)
        for qualifying in NoisePotential.loud_segments(streets_gdf, min_buildings, min_points).values():
            loud |= qualifying

        street_ids = streets_gdf.loc[loud, "osm_id"].drop_duplicates().tolist()
        source_ids = []
        if loud_sources is not None and not loud_sources.empty:
            candidate, _ = NoisePotential.candidates(streets_gdf, loud_sources, min_buildings, min_points)
            source_ids = loud_sources.index[candidate].tolist()
        return PotentialCalculationResult(street_ids=street_ids, opt_source_ids=source_ids)

    @staticmethod
    def loud_segments(
        streets_gdf: gpd.GeoDataFrame,
        min_buildings: int = MIN_LOUD_BUILDINGS,
        min_points: int = MIN_LOUD_POINTS,
    ) -> dict[str, pd.Series]:
        """Per indicator: which tempo-50/60 segments reach the minimum number of loud buildings / points."""
        tempo50_or_60 = (
            streets_gdf["maxspeed_class"].isin({"50", "60"})
            & (streets_gdf["conditional_speed"] != "30")
        )
        result = {}
        for indicator in NOISE_THRESHOLDS_DB:
            enough = pd.Series(False, index=streets_gdf.index)
            buildings = f"noise_{indicator}_loud_buildings"
            points = f"noise_{indicator}_loud_points"
            if buildings in streets_gdf.columns:
                enough |= streets_gdf[buildings].fillna(0) >= min_buildings
            if points in streets_gdf.columns:
                enough |= streets_gdf[points].fillna(0) >= min_points
            result[indicator] = tempo50_or_60 & enough
        return result

    @staticmethod
    def candidates(
        streets_gdf: gpd.GeoDataFrame,
        loud_sources: gpd.GeoDataFrame,
        min_buildings: int = MIN_LOUD_BUILDINGS,
        min_points: int = MIN_LOUD_POINTS,
    ) -> tuple[pd.Series, pd.Series]:
        """
        For every loud source (``NoiseAnnotation.loud_sources``): whether it
        is loud in an indicator for which its segment has noise potential, and
        the row of the segment it belongs to (the one it makes loud, otherwise
        the one of its first loud indicator).
        """
        qualifying = NoisePotential.loud_segments(streets_gdf, min_buildings, min_points)
        candidate = pd.Series(False, index=loud_sources.index)
        segment = pd.Series(pd.NA, index=loud_sources.index, dtype="Int64")
        fallback = pd.Series(pd.NA, index=loud_sources.index, dtype="Int64")
        for indicator, threshold in NOISE_THRESHOLDS_DB.items():
            level, row = f"noise_{indicator}_db", f"segment_{indicator}"
            if level not in loud_sources.columns or row not in loud_sources.columns:
                continue
            rows = loud_sources[row].astype("Int64")
            is_loud = (loud_sources[level] >= threshold).fillna(False) & rows.notna()
            makes_loud = is_loud & rows.map(qualifying[indicator]).eq(True)
            segment = segment.mask(segment.isna() & makes_loud, rows)
            fallback = fallback.mask(fallback.isna() & is_loud, rows)
            candidate |= makes_loud
        return candidate, segment.fillna(fallback)

    @staticmethod
    def mark_sources(
        streets_gdf: gpd.GeoDataFrame,
        loud_sources: gpd.GeoDataFrame | None,
    ) -> gpd.GeoDataFrame | None:
        """The loud sources with ``potential_candidate`` and the name of their street (``street``)."""
        if loud_sources is None:
            return None
        marked = loud_sources.copy()
        candidate, segment = NoisePotential.candidates(streets_gdf, marked)
        marked["potential_candidate"] = candidate.astype(bool)
        names = streets_gdf["name"] if "name" in streets_gdf.columns else pd.Series(None, index=streets_gdf.index)
        marked["street"] = segment.map(names).astype(object).where(segment.notna(), None)
        return marked
