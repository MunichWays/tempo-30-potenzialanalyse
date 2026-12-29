"""
Scenario helpers for tests of the full potential calculation pipeline.

``PipelineEndToEndTestCase`` lets a test describe a small scenario ("a tempo-50
street with a school next to it"), serves it through a mocked Overpass API and
runs ``run_potential_calculation`` from retrieval to GeoJSON export. All
assertions are made on the exported GeoJSON files.

The OSM cache is disabled (never read, never written) and the pipeline runs
inside a temporary working directory, so neither local cache files influence
the tests nor do the tests leave files behind.

This file is protected, see tests/verified/README.md. Every distance and size
a scenario relies on is listed under "Assumptions of the scenarios".
"""

import contextlib
import io
import json
import os
import tempfile
import unittest
from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import patch

import geopandas as gpd
from shapely.geometry import Point, box, shape

from DataRetrieval.OSMDataCache import OSMDataCache
from PotentialCalculationPipeline import BUILDING_CONFIGS, run_potential_calculation
from Model.NoiseSourceConfig import NoiseSourceConfig
from Model.NoiseThresholds import NoiseThresholds
from NoiseSourceStorage import NoiseSourceStorage
from RegionStorage import RegionStorage

from .overpass_mock import OverpassApiMock, OverpassWorld, offset
from .unfallatlas_mock import UnfallatlasServerMock


# Expected "feature_type" values in potential_streets.geojson
ZEBRA_POTENTIAL = "Potenzial durch Zebrastreifen"
GAP_POTENTIAL = "Potenzial durch Lückenschluss"
SCHOOL_POTENTIAL = "Potenzial durch Bildungseinrichtung"
HOSPITAL_POTENTIAL = "Potenzial durch Krankenhaus"
ELDERLY_HOME_POTENTIAL = "Potenzial durch Seniorenwohnheim"
PLAYGROUND_POTENTIAL = "Potenzial durch Spielplatz"
DISABILITY_FACILITY_POTENTIAL = "Potenzial durch Behinderteneinrichtung"
MULTIFACTOR_POTENTIAL = "Potenzial durch mehrere Faktoren"
NOISE_POTENTIAL = "Potenzial durch Lärmbelastung"


# ----------------------------------------------------------------------
# Assumptions of the scenarios
# ----------------------------------------------------------------------
# Every test builds a small artificial map (not to scale):
#
#   north ^                              o  o  o   unrelated school, zebra, ...
#                                                  (500 m north of their street)
#                                        *======== unrelated street
#                                        ^ UNRELATED_STREET_WEST_END
#   *======== 2nd test street
#   |
#   |  DISTANCE_BETWEEN_STREETS_M
#   |
#   |  [] [] []    houses, schools, ... every DISTANCE_BETWEEN_OBJECTS_M
#   *============  1st test street (STREET_LENGTH_M)
#   ^ FIRST_STREET_WEST_END
#
# The unrelated street exists in every test and must never get potential.

# All scenarios lie in the bounding box of config/regions/olching.yaml
REGION_NAME = "Olching"
REGION_BBOX_FILTER = "(48.14,11.25,48.28,11.41)"

# Streets: straight, running east, far enough apart not to influence each other.
# Positions are (longitude, latitude).
STREET_LENGTH_M = 150
DISTANCE_BETWEEN_STREETS_M = 1000
FIRST_STREET_WEST_END = (11.30, 48.16)
UNRELATED_STREET_WEST_END = (11.36, 48.26)

# Objects (houses, schools, zebra crossings, ...) are lined up along their street:
# the first one 20 m from its west end, the next one at 40 m, ...
DISTANCE_BETWEEN_OBJECTS_M = 20.0

# Facilities (schools, hospitals, playgrounds, ...): north of the centre line,
# within the 20 m the pipeline searches. OSM has them as an area (outline) or only
# as a point; scenarios use areas unless a test asks for a point.
# Zebra crossings lie on the centre line.
AREA = "area"
POINT = "point"
DISTANCE_TO_STREET_M = 10       # of the point, or of the nearest edge of the area
FACILITY_EDGE_LENGTH_M = 10     # areas are squares

# Residential buildings: squares north of the centre line, walls at 10 m and 18 m
HOUSE_CENTRE_TO_STREET_M = 14
HOUSE_EDGE_LENGTH_M = 8

# Noise band: covers the street and its houses with one level
NOISE_BAND_BEYOND_STREET_ENDS_M = 10
NOISE_BAND_EACH_SIDE_M = 20
NOISE_BAND_WIDTH_DB = 5     # level 70 is written as the band "70-75"

# Unfallatlas years that exist unless a test replaces them
CRASH_YEARS = [2023, 2024, 2025]

# Tolerance (degrees, ~1 cm) when locating exported features by position
COORD_TOLERANCE = 1e-7


# ----------------------------------------------------------------------
# Scenario building blocks
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Source:
    """A feature that can cause potential (zebra crossing, school, ...)."""
    layer: str              # name of the GeoJSON layer the source is exported to
    position: tuple[float, float]


class Street:
    """A straight street of STREET_LENGTH_M running east from ``west_end``."""

    def __init__(self, world: OverpassWorld, west_end, **street_tags):
        self.start = west_end
        self.end = offset(*west_end, east_m=STREET_LENGTH_M)
        self.osm_id = world.add_street([self.start, self.end], **street_tags)
        self._sources_placed = 0

    def next_free_spot(self) -> float:
        """Distance from the street start for the next source, so sources do not overlap."""
        self._sources_placed += 1
        distance_m = DISTANCE_BETWEEN_OBJECTS_M * self._sources_placed
        if distance_m > STREET_LENGTH_M:
            raise ValueError(f"No space for object {self._sources_placed} on a street of {STREET_LENGTH_M} m")
        return distance_m


class PipelineEndToEndTestCase(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_dir = Path(tmp.name)

        self.world = OverpassWorld(BUILDING_CONFIGS)
        self.unfallatlas = UnfallatlasServerMock(years=CRASH_YEARS)
        self._street_count = 0
        self._noise_bands = []      # (level_db, WGS84 polygon) of the Lden contour file
        self._noise_thresholds = None  # NoiseThresholds of the region (default if None)
        self._add_unrelated_background()

    # ------------------------------------------------------------------
    # Given: streets
    # ------------------------------------------------------------------
    def a_tempo50_street(self, name="Teststraße", **tags) -> Street:
        return self._a_street(maxspeed="50", name=name, **tags)

    def a_tempo30_street(self, name="Tempo-30-Straße", **tags) -> Street:
        return self._a_street(maxspeed="30", name=name, **tags)

    def _a_street(self, **tags) -> Street:
        lon, lat = FIRST_STREET_WEST_END
        west_end = offset(lon, lat, north_m=self._street_count * DISTANCE_BETWEEN_STREETS_M)
        self._street_count += 1
        return Street(self.world, west_end, **tags)

    def a_tempo50_street_between_tempo30_streets(self) -> tuple[Street, Street, Street]:
        """Tempo 30 - Tempo 50 - Tempo 30 in a straight line: a gap to close."""
        street = self.a_tempo50_street(name="Lückenstraße")
        # The west part ends where the street starts, the east part starts where it ends
        west_end_of_west_part = offset(*street.start, east_m=-STREET_LENGTH_M)
        west = Street(self.world, west_end_of_west_part, maxspeed="30", name="Tempo-30-Straße West")
        east = Street(self.world, street.end, maxspeed="30", name="Tempo-30-Straße Ost")
        return street, west, east

    def a_street_with_tempo30_during_school_hours(self) -> Street:
        return self.a_tempo50_street(
            name="Schulweg",
            extra_tags={"maxspeed:conditional": "30 @ (Mo-Fr 07:00-17:00)"},
        )

    # ------------------------------------------------------------------
    # Given: potential sources
    # ------------------------------------------------------------------
    def a_zebra_crossing_on(self, street: Street) -> Source:
        position = offset(*street.start, east_m=street.next_free_spot())
        self.world.add_zebra(position)
        return Source("zebra", position)

    def a_school_next_to(self, street: Street, mapped_as: str = AREA) -> Source:
        return self._facility_next_to(street, "educational_buildings", "Grundschule am Test", mapped_as)

    def a_hospital_next_to(self, street: Street, mapped_as: str = AREA) -> Source:
        return self._facility_next_to(street, "hospitals", "Klinikum Test", mapped_as)

    def an_elderly_home_next_to(self, street: Street, mapped_as: str = AREA) -> Source:
        return self._facility_next_to(street, "elderly_homes", "Seniorenresidenz Test", mapped_as)

    def a_playground_next_to(self, street: Street, mapped_as: str = AREA) -> Source:
        return self._facility_next_to(street, "playgrounds", None, mapped_as)

    def a_disability_facility_next_to(self, street: Street, mapped_as: str = AREA) -> Source:
        return self._facility_next_to(street, "disability_facilities", "Lebenshilfe Werkstatt Test", mapped_as)

    def noise_thresholds_of_the_region(self, base: tuple[float, float], priority: tuple[float, float]):
        """Region specific (lden, lnight) levels, like the noise action plan of München."""
        self._noise_thresholds = NoiseThresholds(
            base=(("lden", base[0]), ("lnight", base[1])),
            priority=(("lden", priority[0]), ("lnight", priority[1])),
        )

    def a_noise_band_along(self, street: Street, level_db: float):
        """An Lden contour band covering the whole street (from the region's noise map file)."""
        south_west = offset(*street.start, east_m=-NOISE_BAND_BEYOND_STREET_ENDS_M, north_m=-NOISE_BAND_EACH_SIDE_M)
        north_east = offset(*street.end, east_m=NOISE_BAND_BEYOND_STREET_ENDS_M, north_m=NOISE_BAND_EACH_SIDE_M)
        self._noise_bands.append((level_db, box(*south_west, *north_east)))

    def houses_next_to(self, street: Street, count: int = 2, addresses: list[tuple[str, str]] | None = None):
        """Residential buildings along the north side of the street."""
        for number in range(count):
            self.world.add_residential_building(
                offset(*street.start, east_m=street.next_free_spot(), north_m=HOUSE_CENTRE_TO_STREET_M),
                edge_length_m=HOUSE_EDGE_LENGTH_M,
                address=addresses[number] if addresses else None,
            )

    def _noise_sources(self) -> tuple[NoiseSourceConfig, ...]:
        """Write the noise bands of the scenario to a map file and describe it like a region does."""
        if not self._noise_bands:
            return ()
        labels = []
        areas = []
        for level_db, area in self._noise_bands:
            labels.append(f"{level_db:g}-{level_db + NOISE_BAND_WIDTH_DB:g}")   # e.g. "70-75"
            areas.append(area)

        path = self.tmp_dir / "lden_contours.gpkg"
        gpd.GeoDataFrame({"band": labels}, geometry=areas, crs="EPSG:4326").to_file(path, driver="GPKG")
        return (NoiseSourceConfig(
            indicator="lden", type="file", path=str(path), value_field="band",
            attribution="Testlärmkarte",
        ),)

    def _facility_next_to(self, street: Street, layer: str, name: str | None, mapped_as: str) -> Source:
        north_m = DISTANCE_TO_STREET_M
        if mapped_as == AREA:
            north_m += FACILITY_EDGE_LENGTH_M / 2   # from the nearest edge to the centre
        centre = offset(*street.start, east_m=street.next_free_spot(), north_m=north_m)
        return self._add_facility(layer, centre, name, mapped_as)

    def _add_facility(self, layer: str, centre: tuple[float, float], name: str | None, mapped_as: str) -> Source:
        edge_length_m = {AREA: FACILITY_EDGE_LENGTH_M, POINT: None}[mapped_as]
        self.world.add_building(layer, centre, name=name, edge_length_m=edge_length_m)
        return Source(layer, centre)

    def _add_unrelated_background(self):
        """
        A tempo-50 street plus a zebra crossing and every type of facility (as
        area and as point), all far away from each other and from the streets.
        None of them may ever be marked as potential. This also makes sure
        every GeoJSON layer exists.
        """
        Street(self.world, UNRELATED_STREET_WEST_END, maxspeed="50", name="Hintergrundstraße")

        zebra_position = self._unrelated_spot(0)
        self.world.add_zebra(zebra_position)
        self.background_sources = [Source("zebra", zebra_position)]

        names = {
            "educational_buildings": "Grundschule am Test",
            "hospitals": "Klinikum Test",
            "elderly_homes": "Seniorenresidenz Test",
            "playgrounds": None,
            "disability_facilities": "Lebenshilfe Werkstatt Test",
        }
        for layer in BUILDING_CONFIGS:
            for mapped_as in (AREA, POINT):
                spot = self._unrelated_spot(len(self.background_sources))
                facility = self._add_facility(layer, spot, names[layer], mapped_as)
                self.background_sources.append(facility)

    def _unrelated_spot(self, number: int) -> tuple[float, float]:
        """Spots 500 m north of the unrelated street, one every 200 m."""
        return offset(*UNRELATED_STREET_WEST_END, east_m=200 * number, north_m=500)

    # ------------------------------------------------------------------
    # When
    # ------------------------------------------------------------------
    def run_pipeline(self):
        overpass = OverpassApiMock(self.world, expected_region_filter=REGION_BBOX_FILTER)
        export_root = self.tmp_dir / "GEOJSON_EXPORT"

        # The region references the noise map file of the scenario (if any)
        noise_sources = self._noise_sources()
        get_region = RegionStorage.get
        source_names = ("e2e_laermkarte",) if noise_sources else ()
        # Only noise bands are exported as a layer, rasters (GeoTIFF) are not
        expected_noise_layers = ["noise_lden"] if self._noise_bands else []

        cwd = os.getcwd()
        os.chdir(self.tmp_dir)  # any accidental cache dir ends up in the temp dir
        self.addCleanup(os.chdir, cwd)

        with patch("requests.post", side_effect=overpass) as post, \
             patch("requests.get", side_effect=self.unfallatlas), \
             patch.object(OSMDataCache, "load_file_from_cache", return_value=None) as load_cache, \
             patch.object(OSMDataCache, "store_data") as store_cache, \
             patch.object(
                 RegionStorage, "get",
                 side_effect=lambda name: replace(
                     get_region(name), noise_sources=source_names,
                     noise_thresholds=self._noise_thresholds or get_region(name).noise_thresholds,
                 ),
             ), \
             patch.object(NoiseSourceStorage, "get", return_value=noise_sources), \
             contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()):
            run_potential_calculation(
                REGION_NAME,
                export_root=export_root,
                render_plots=False,
                show_plot=False,
            )

        # Every data set must come from the (mocked) API, never from the cache.
        # Residential buildings are only needed to read area-based noise maps.
        expected_datasets = [OverpassWorld.STREETS, OverpassWorld.ZEBRAS, *BUILDING_CONFIGS.keys()]
        if noise_sources:
            expected_datasets.append(OverpassWorld.RESIDENTIAL)
        number_of_datasets = len(expected_datasets)
        self.assertCountEqual(overpass.requested, expected_datasets)
        self.assertEqual(post.call_count, number_of_datasets)
        self.assertEqual(load_cache.call_count, number_of_datasets)
        # Fetched data is handed to the (patched) cache but never written to disk
        self.assertEqual(store_cache.call_count, number_of_datasets)
        self.assertFalse(any((self.tmp_dir / "overpass_cache").glob("*")))

        self.geojson = {
            path.stem: json.loads(path.read_text(encoding="utf-8"))
            for path in (export_root / REGION_NAME).glob("*.geojson")
        }
        self.crash_layers = {
            name: layer for name, layer in self.geojson.items() if name.startswith("crashes_")
        }
        # Every selected year (default: the latest three) gets its own layer, even without crashes
        self.assertCountEqual(
            self.crash_layers.keys(),
            [f"crashes_{year}" for year in sorted(self.unfallatlas.crashes)[-3:]],
        )
        # noise_buildings only exists when there are loud buildings (checked per scenario)
        self.assertCountEqual(
            self.geojson.keys() - self.crash_layers.keys() - {"noise_buildings"},
            ["potential_streets", "streets_and_limit", "zebra", *BUILDING_CONFIGS.keys(),
             *expected_noise_layers],
        )
        # Unfallatlas zips are cached in the working directory, never next to the sources
        self.assertTrue(any((self.tmp_dir / "unfallatlas_cache").glob("*.zip")))

        # The unrelated background must never be affected by any scenario
        self.assert_not_marked_as_source(*self.background_sources)

    # ------------------------------------------------------------------
    # Then
    # ------------------------------------------------------------------
    def assert_potential_streets_are(self, expected: dict[Street, str]):
        """Exactly these streets (and no others) are exported with these potential types."""
        expected_by_id = {}
        for street, potential in expected.items():
            expected_by_id[street.osm_id] = potential

        exported_by_id = self._exported_street_values("potential_streets", "feature_type")
        self.assertEqual(exported_by_id, expected_by_id)

    def assert_marked_as_source(self, *sources: Source):
        """
        Exactly these zebra crossings and facilities (and no others) are marked
        as potential source. Loud houses are not included, they have their own
        layer (noise_buildings).
        """
        for source in sources:
            self.assertIs(
                self._exported(source)["properties"]["potential_candidate"], True,
                f"{source} should be marked as potential source",
            )

        unexpected = self._marked_but_not_listed(sources)
        self.assertEqual(unexpected, [], "Marked as potential source, but not expected")

    def assert_not_marked_as_source(self, *sources: Source):
        for source in sources:
            self.assertIs(
                self._exported(source)["properties"]["potential_candidate"], False,
                f"{source} should not be marked as potential source",
            )

    def assert_speed_class(self, street_id: int, expected: str):
        speed_class_by_id = self._exported_street_values("streets_and_limit", "maxspeed_class")
        self.assertEqual(speed_class_by_id[street_id], expected)

    def _exported_street_values(self, layer: str, property_name: str) -> dict[int, str]:
        """One property of every street in the layer, by the OSM ID of the street."""
        values = {}
        for feature in self.geojson[layer]["features"]:
            street = feature["properties"]
            values[street["osm_id"]] = street[property_name]
        return values

    def _marked_but_not_listed(self, sources: tuple[Source, ...]) -> list[tuple[str, dict]]:
        """Layer and geometry of every marked feature that is not one of ``sources``."""
        unexpected = []
        for layer in ("zebra", *BUILDING_CONFIGS):
            for feature in self.geojson[layer]["features"]:
                is_marked = feature["properties"]["potential_candidate"]
                if is_marked and not self._is_listed(layer, feature, sources):
                    unexpected.append((layer, feature["geometry"]))
        return unexpected

    def _is_listed(self, layer: str, feature: dict, sources: tuple[Source, ...]) -> bool:
        for source in sources:
            if source.layer == layer and self._is_at(feature, source):
                return True
        return False

    def _exported(self, source: Source) -> dict:
        """The one exported feature at the position of the source."""
        matches = []
        for feature in self.geojson[source.layer]["features"]:
            if self._is_at(feature, source):
                matches.append(feature)
        self.assertEqual(len(matches), 1, f"Expected exactly one exported feature for {source}")
        return matches[0]

    @staticmethod
    def _is_at(feature: dict, source: Source) -> bool:
        return shape(feature["geometry"]).distance(Point(source.position)) < COORD_TOLERANCE
