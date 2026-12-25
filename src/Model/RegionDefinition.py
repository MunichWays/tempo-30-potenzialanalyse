from dataclasses import dataclass

from Model.NoiseThresholds import DEFAULT_NOISE_THRESHOLDS, NoiseThresholds


@dataclass(frozen=True)
class RegionDefinition:
    key: str
    display_name: str
    osm_relation_id: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    # Names of noise source definitions in config/non_osm_sources/noise/ (see NoiseSourceStorage)
    noise_sources: tuple[str, ...] = ()
    # Levels from which residential buildings count as loud / prioritised
    noise_thresholds: NoiseThresholds = DEFAULT_NOISE_THRESHOLDS
