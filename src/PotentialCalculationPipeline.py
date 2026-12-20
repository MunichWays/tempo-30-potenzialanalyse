from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt

from DataOutput.GeoJsonCreator import GeoJsonCreator
from DataOutput.PrintOutput import PrintOutput
from DataOutput.StreetPlot import StreetPlot
from CrashStatistic.CrashClassification import CrashClassification
from DataRetrieval.CrashDataRetrieval import CrashDataRetrieval
from DataRetrieval.Noise.NoiseDataRetrieval import NoiseDataRetrieval
from Model.NoiseLayer import NoiseLayer
from Model.NoiseThresholds import DEFAULT_NOISE_THRESHOLDS, NoiseThresholds
from DataRetrieval.ResidentialBuildingRetrieval import ResidentialBuildingRetrieval
from DataRetrieval.RegionBoundaryRetrieval import RegionBoundaryRetrieval
from DataRetrieval.SegmentRetrieval import SegmentRetrieval
from DataRetrieval.SpecificBuildingRetrieval import SpecificBuildingRetrieval
from DataRetrieval.ZebraCrossingRetrieval import ZebraCrossingRetrieval
from NoiseSourceStorage import NoiseSourceStorage
from BuildingNoise import BuildingNoise
from PotentialCalculation.GapPotential import Tempo50GapPotential
from PotentialCalculation.NoisePotential import NoisePotential
from Model.PotentialCalculationResult import PotentialCalculationResult
from PotentialCalculation.ProximityPotential import ProximityPotential
from PotentialCalculation.ZebraPotential import ZebraPotential
from Model.RegionDefinition import RegionDefinition
from RegionStorage import RegionStorage
from SegmentNoise import SegmentNoise
from SpeedAnnotationUpdater import SpeedAnnotationUpdater


BUILDING_CONFIGS = {
    "educational_buildings": {
        "tags": {"amenity": ["school", "kindergarten"]},
        "regex": r"(kindergarten|grundschule|hauptschule|realschule|mittelschule|gymnasium|gesamtschule|sonderpädagogisches|berufschul|berufoberschule|montessori|japanische|simmernschule)",
        "speed_annotation": "T30_Potenzial_Schule"
    },
    "hospitals": {
        "tags": {"amenity": ["hospital"]},
        "regex": r"(krankenhaus|klinikum)",
        "speed_annotation": "T30_Potenzial_Krankenhaus"
    },
    "elderly_homes": {
        "tags": {
            "amenity": ["nursing_home", "retirement_home", "care_home"],
            "social_facility": ["nursing_home", "assisted_living"]
        },
        "regex": r"(pflegeheim|pflege-heim|senior|alten|residenz|stift)",
        "speed_annotation": "T30_Potenzial_Altenheim"
    },
    "playgrounds": {
        "tags": {
            "amenity": ["playground"],
            "leisure": ["playground"]
        },
        "regex": None,
        "speed_annotation": "T30_Potenzial_Spielplatz"
    },
    "disability_facilities": {
        "tags": {
            "amenity": ["social_facility", "clinic", "craft"],
            "social_facility": [
                "assisted_living",
                "group_home",
                "workshop",
                "rehabilitation",
                "day_care"
            ],
            "healthcare": ["rehabilitation", "physiotherapy"]
        },
        "regex": r"(behinderung|behindert|lebenshilfe|inklusion|förderstätte|werkstatt|werkstätten)",
        "speed_annotation": "T30_Potenzial_Behinderteneinrichtung"
    }
}


@dataclass
class RetrievedData:
    streets: gpd.GeoDataFrame
    zebras: gpd.GeoDataFrame
    buildings: dict[str, gpd.GeoDataFrame]
    crashes: dict[int, gpd.GeoDataFrame] | None = None
    noise: dict[str, NoiseLayer] | None = None
    residential_buildings: gpd.GeoDataFrame | None = None
    # Noise level per residential building (BuildingNoise), assigned to the
    # street segments (SegmentNoise); marked in annotate_potential
    building_noise: gpd.GeoDataFrame | None = None
    # Levels from which buildings count as loud / prioritised (per region)
    noise_thresholds: NoiseThresholds = DEFAULT_NOISE_THRESHOLDS


@dataclass
class AnnotatedData:
    streets: gpd.GeoDataFrame
    potential_streets: gpd.GeoDataFrame


def retrieve_data(region: RegionDefinition) -> RetrievedData:
    """Fetch streets, crossings, and configured building features."""
    streets = SegmentRetrieval().fetch_as_geodataframe(region_definition=region)
    zebras = ZebraCrossingRetrieval(timeout=120).fetch_zebra_crossings(
        region_definition=region
    )
    buildings = SpecificBuildingRetrieval.retrieve_building_data(
        region_definition=region,
        building_configs=BUILDING_CONFIGS
    )
    return RetrievedData(streets=streets, zebras=zebras, buildings=buildings)


def retrieve_crashes(
    region: RegionDefinition,
    crash_years: int
) -> dict[int, gpd.GeoDataFrame] | None:
    """
    Fetch the raw Unfallatlas crashes of the last ``crash_years`` years inside
    the region, per year. Failures only skip the crash statistic.
    """
    try:
        region_polygon = RegionBoundaryRetrieval().fetch_region_polygon(region)
        return CrashDataRetrieval(years_back=crash_years).fetch_for_region(region_polygon)
    except Exception as exc:
        print(f"WARNING: Crash statistic skipped, Unfallatlas data not available: {exc}")
        return None


def retrieve_noise(region: RegionDefinition) -> dict[str, NoiseLayer] | None:
    """
    Fetch the strategic noise maps the region references (``noise:`` in its
    YAML, defined in config/non_osm_sources/noise/). Regions without noise
    sources and download failures skip the noise criterion; an invalid source
    definition is an error.
    """
    if not region.noise_sources:
        print("No noise sources configured for this region, noise criterion skipped")
        return None
    sources = NoiseSourceStorage.for_region(region)
    try:
        region_polygon = RegionBoundaryRetrieval().fetch_region_polygon(region)
        return NoiseDataRetrieval().fetch_for_region(region, region_polygon, sources)
    except Exception as exc:
        print(f"WARNING: Noise criterion skipped, noise data not available: {exc}")
        return None


def retrieve_residential_buildings(
    region: RegionDefinition,
    noise: dict[str, NoiseLayer] | None,
) -> gpd.GeoDataFrame | None:
    """
    Residential building outlines: noise is evaluated per residential
    building (area-based maps are read at their facades, facade level points
    are bundled per building). Failures skip the noise criterion.
    """
    if not noise:
        return None
    try:
        region_polygon = RegionBoundaryRetrieval().fetch_region_polygon(region)
        return ResidentialBuildingRetrieval().fetch(region, region_polygon)
    except Exception as exc:
        print(f"WARNING: Residential buildings not available, noise criterion skipped: {exc}")
        return None


def annotate_noise(data: RetrievedData) -> None:
    """
    Noise evaluation in two steps: the level at every residential building
    (BuildingNoise), then the buildings assigned to the street segments with
    the per-segment columns noise_<indicator>_* (SegmentNoise).
    """
    data.building_noise = BuildingNoise.from_layers(data.noise, data.residential_buildings)
    data.streets, data.building_noise = SegmentNoise.assign(
        data.streets, data.building_noise, thresholds=data.noise_thresholds
    )


def calculate_potential(data: RetrievedData) -> dict[str, PotentialCalculationResult]:
    """Run each potential calculation against the retrieved GeoDataFrames."""
    results = {
        "zebra": ZebraPotential.find_tempo50_segments_near_zebra(
            streets_gdf=data.streets,
            zebras_gdf=data.zebras,
            search_distance_m=2
        )
    }

    for key, features in data.buildings.items():
        results[key] = ProximityPotential.find_tempo50_segments_near_features(
            streets_gdf=data.streets,
            features_gdf=features,
            search_distance_m=20
        )

    results["gap"] = Tempo50GapPotential.find_all_tempo_50_gaps(
        gdf=data.streets
    )

    if data.noise:
        results["noise"] = NoisePotential.find_tempo50_segments_with_high_noise(
            streets_gdf=data.streets,
            building_noise=data.building_noise,
            thresholds=data.noise_thresholds
        )
    return results


def annotate_potential(
    data: RetrievedData,
    results: dict[str, PotentialCalculationResult]
) -> AnnotatedData:
    """Mark candidate source features and annotate streets with potential types."""
    data.zebras["potential_candidate"] = data.zebras["osm_id"].isin(
        results["zebra"].opt_source_ids
    )

    for key, features in data.buildings.items():
        features["potential_candidate"] = features["osm_id"].isin(
            results[key].opt_source_ids
        )

    # Buildings with noise data, marked like the other potential sources
    # (needs the segment rows of data.streets)
    data.building_noise = NoisePotential.mark_sources(
        data.streets, data.building_noise, data.noise_thresholds
    )

    streets = SpeedAnnotationUpdater.annotate_gdf_with_potential_type(
        data.streets,
        results,
        BUILDING_CONFIGS
    )
    potential_streets = streets[
        streets["feature_type"].str.startswith("T30_Potenzial", na=False)
    ]
    return AnnotatedData(streets=streets, potential_streets=potential_streets)


def classify_crashes(
    crashes: dict[int, gpd.GeoDataFrame] | None
) -> dict[int, gpd.GeoDataFrame] | None:
    """Classify the raw crashes of each year by involved road user types and severity."""
    if crashes is None:
        return None
    return {year: CrashClassification.classify(gdf) for year, gdf in crashes.items()}


def export_results(
    region_name: str,
    data: RetrievedData,
    annotated: AnnotatedData,
    crashes: dict[int, gpd.GeoDataFrame] | None = None,
    *,
    export_root: Path = Path("./GEOJSON_EXPORT"),
    render_plots: bool = True,
    show_plot: bool = True
) -> None:
    """Print and export calculated results, optionally rendering the maps."""
    PrintOutput.print_streets(annotated.potential_streets)
    if crashes is not None:
        PrintOutput.print_crash_summary(crashes)
    if data.noise:
        PrintOutput.print_noise_summary(annotated.streets, data.noise, data.noise_thresholds)
    GeoJsonCreator.create_geojson_layer_files(
        folder_name=region_name,
        streets_with_potential=annotated.potential_streets,
        streets_w_limit_gdf=data.streets,
        zebra_gdf=data.zebras,
        building_data=data.buildings,
        output_root=export_root,
        crash_data=crashes,
        noise_data=data.noise,
        building_noise=data.building_noise,
        noise_thresholds=data.noise_thresholds
    )

    if render_plots:
        StreetPlot.plot_map(
            streets_gdf=annotated.streets,
            zebra_gdf=data.zebras,
            bdg_data=data.buildings,
            noise_data=data.noise
        )
        if show_plot:
            plt.show()


def run_potential_calculation(
    region_name: str = "München",
    *,
    export_root: Path = Path("./GEOJSON_EXPORT"),
    render_plots: bool = True,
    show_plot: bool = True,
    include_crashes: bool = True,
    crash_years: int = 3,
    include_noise: bool = True
) -> dict[str, PotentialCalculationResult]:
    """Orchestrate retrieval, calculation, annotation, and export stages."""
    print(f"Calculating potential for: {region_name}")
    region = RegionStorage.get(region_name)

    print("Retrieving input data ...")
    data = retrieve_data(region)

    if include_crashes:
        print("Retrieving crash data ...")
        data.crashes = retrieve_crashes(region, crash_years)

    if include_noise:
        print("Retrieving noise data ...")
        data.noise_thresholds = region.noise_thresholds
        data.noise = retrieve_noise(region)
        data.residential_buildings = retrieve_residential_buildings(region, data.noise)
        annotate_noise(data)

    print("Calculating potential ...")
    results = calculate_potential(data)

    print("Annotating potential ...")
    annotated = annotate_potential(data, results)

    print("Classifying crashes ...")
    crashes = classify_crashes(data.crashes)

    print("Exporting results ...")
    export_results(
        region_name,
        data,
        annotated,
        crashes,
        export_root=export_root,
        render_plots=render_plots,
        show_plot=show_plot
    )
    return results
