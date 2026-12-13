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
        min_buildings: int = MIN_LOUD_BUILDINGS,
        min_points: int = MIN_LOUD_POINTS,
    ) -> PotentialCalculationResult:
        """
        OSM IDs of tempo-50/60 segments that are loud according to the noise
        columns added by ``NoiseAnnotation.annotate`` (any indicator suffices).
        """
        if streets_gdf is None or streets_gdf.empty:
            return PotentialCalculationResult([], [])

        tempo50_or_60 = streets_gdf[
            streets_gdf["maxspeed_class"].isin({"50", "60"})
            & (streets_gdf["conditional_speed"] != "30")
        ]

        loud = pd.Series(False, index=tempo50_or_60.index)
        for indicator in NOISE_THRESHOLDS_DB:
            buildings = f"noise_{indicator}_loud_buildings"
            points = f"noise_{indicator}_loud_points"
            if buildings in tempo50_or_60.columns:
                loud |= tempo50_or_60[buildings].fillna(0) >= min_buildings
            if points in tempo50_or_60.columns:
                loud |= tempo50_or_60[points].fillna(0) >= min_points

        street_ids = tempo50_or_60.loc[loud, "osm_id"].drop_duplicates().tolist()
        return PotentialCalculationResult(street_ids=street_ids, opt_source_ids=[])
