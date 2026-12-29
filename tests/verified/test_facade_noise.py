"""
Which noise level a house gets and which street it belongs to, end to end.

Uses the thresholds and the noise source of München (loud from 64 dB Lden) with
artificial GeoTIFF files, like test_munich_noise.py.

Known gap: a house is assigned to the street nearest to the single loudest point
of its facade. If that point is the corner of the house, it can be the wrong
street. These tests are marked as expected failures and report when it is fixed.

Verified: Marius, 2026-12-29
"""

import unittest

from dataclasses import dataclass, replace

import geopandas as gpd
import numpy as np
import shapely

from NoiseSourceStorage import NoiseSourceStorage
from RegionStorage import RegionStorage

from .support.geotiff_mock import write_geotiff
from .support.overpass_mock import offset
from .support.pipeline_scenario import (
    NOISE_POTENTIAL,
    STREET_LENGTH_M,
    PipelineEndToEndTestCase,
)

METRIC_CRS = "EPSG:25832"
CELL_SIZE_M = 10            # like the files of the LfU
MAP_SIZE_CELLS = 20         # 200 m in every direction from the west end of the main street

QUIET = 50
LOUD = 66


@dataclass(frozen=True)
class SideStreet:
    osm_id: int


class FacadeNoiseTestCase(PipelineEndToEndTestCase):
    """
    One house at the corner of two streets. Houses and noise areas are both
    given by their four edges, in metres east and north of the corner:

        north
          ^
       45 |  +-------+
          |  | house |      west=5, east=35, south=15, north=45
       15 |  +-------+
          |
        0 *==================> east      main street
          0  5       35

    The side street, if any, runs north from the corner.
    """

    def setUp(self):
        super().setUp()
        self.munich = RegionStorage.get("München")
        self._noise_thresholds = self.munich.noise_thresholds
        self.main_street = self.a_tempo50_street(name="Hauptstraße")
        self._noise_areas = []      # (level, west, east, south, north)

    # ------------------------------------------------------------------
    # Given
    # ------------------------------------------------------------------
    def a_side_street(self, maxspeed="50"):
        """Runs north from the west end of the main street."""
        start = self.main_street.start
        end = offset(*start, north_m=STREET_LENGTH_M)
        return SideStreet(self.world.add_street([start, end], maxspeed=maxspeed, name="Seitenstraße"))

    def a_house(self, west, east, south, north):
        """A square house with its walls at these positions."""
        edge_length_m = east - west
        if north - south != edge_length_m:
            raise ValueError("The house must be square")
        centre = offset(*self.main_street.start, east_m=(west + east) / 2, north_m=(south + north) / 2)
        self.world.add_residential_building(centre, edge_length_m=edge_length_m)

    def a_noise_area(self, level, west, east, south, north):
        """
        Lden level of the 10 m cells between these positions. Everything else is
        quiet (50 dB). Where areas overlap, the later one counts.
        """
        self._noise_areas.append((level, west, east, south, north))

    # ------------------------------------------------------------------
    # Then
    # ------------------------------------------------------------------
    def the_loud_house(self):
        houses = self.geojson["noise_buildings"]["features"]
        self.assertEqual(len(houses), 1, "Expected exactly one loud house")
        return houses[0]["properties"]

    # ------------------------------------------------------------------
    # Noise map files
    # ------------------------------------------------------------------
    def _noise_sources(self):
        sources = []
        for name in self.munich.noise_sources:
            for source in NoiseSourceStorage.get(name):
                path = self.tmp_dir / f"{source.indicator}.tif"
                self._write_noise_map(path, source.indicator)
                sources.append(replace(source, path=str(path)))
        return tuple(sources)

    def _write_noise_map(self, path, indicator):
        origin = gpd.GeoSeries([shapely.Point(self.main_street.start)], crs="EPSG:4326").to_crs(METRIC_CRS).iloc[0]
        half_size_m = MAP_SIZE_CELLS * CELL_SIZE_M
        centres = np.arange(-half_size_m + CELL_SIZE_M / 2, half_size_m, CELL_SIZE_M)
        east, north = np.meshgrid(centres, centres[::-1])

        levels = np.full(east.shape, float(QUIET))
        if indicator == "lden":
            for level, west_edge, east_edge, south_edge, north_edge in self._noise_areas:
                inside = (east > west_edge) & (east < east_edge) & (north > south_edge) & (north < north_edge)
                levels[inside] = level
        write_geotiff(path, levels, west=origin.x - half_size_m, north=origin.y + half_size_m, resolution=CELL_SIZE_M)


class FacadeAcrossSeveralLevelsTests(FacadeNoiseTestCase):
    """The loudest part of the facade decides."""

    def test_house_gets_the_level_of_its_loudest_facade(self):
        self.a_house(west=5, east=35, south=15, north=45)
        self.a_noise_area(60, west=0, east=150, south=0, north=20)      # south facade
        self.a_noise_area(LOUD, west=20, east=30, south=0, north=20)    # a part of it is louder

        self.run_pipeline()

        self.assert_potential_streets_are({self.main_street: NOISE_POTENTIAL})
        self.assertEqual(self.the_loud_house()["noise_lden_db"], LOUD)

    def test_house_with_all_facade_parts_below_the_threshold_is_not_loud(self):
        self.a_house(west=5, east=35, south=15, north=45)
        self.a_noise_area(60, west=0, east=150, south=0, north=20)
        self.a_noise_area(63.9, west=20, east=30, south=0, north=20)

        self.run_pipeline()

        self.assert_potential_streets_are({})
        self.assertNotIn("noise_buildings", self.geojson)


class CornerHouseTests(FacadeNoiseTestCase):
    """A corner house belongs to the street its loudest facade faces."""

    def test_middle_of_the_facade_at_the_main_street_is_loudest(self):
        self.a_side_street()
        self.a_house(west=5, east=35, south=15, north=45)      # nearer to the side street
        self.a_noise_area(LOUD, west=20, east=30, south=0, north=20)

        self.run_pipeline()

        self.assert_potential_streets_are({self.main_street: NOISE_POTENTIAL})
        self.assertEqual(self.the_loud_house()["noise_street"], "Hauptstraße")

    def test_middle_of_the_facade_at_the_side_street_is_loudest(self):
        side_street = self.a_side_street()
        self.a_house(west=15, east=45, south=5, north=35)      # nearer to the main street
        self.a_noise_area(LOUD, west=0, east=20, south=20, north=30)

        self.run_pipeline()

        self.assert_potential_streets_are({side_street: NOISE_POTENTIAL})
        self.assertEqual(self.the_loud_house()["noise_street"], "Seitenstraße")

    @unittest.expectedFailure   # known gap, see the note at the top
    def test_whole_facade_at_the_main_street_is_equally_loud(self):
        self.a_side_street()
        self.a_house(west=5, east=35, south=15, north=45)      # nearer to the side street
        self.a_noise_area(LOUD, west=-100, east=150, south=0, north=20)

        self.run_pipeline()

        self.assert_potential_streets_are({self.main_street: NOISE_POTENTIAL})
        self.assertEqual(self.the_loud_house()["noise_street"], "Hauptstraße")

    @unittest.expectedFailure   # known gap: the potential of the main street is lost
    def test_loudest_at_the_corner_with_a_tempo30_side_street(self):
        self.a_side_street(maxspeed="30")
        self.a_house(west=5, east=35, south=15, north=45)      # nearer to the side street
        self.a_noise_area(LOUD, west=10, east=150, south=0, north=20)
        self.a_noise_area(LOUD + 1, west=-10, east=10, south=0, north=20)      # both streets add up

        self.run_pipeline()

        self.assert_potential_streets_are({self.main_street: NOISE_POTENTIAL})
        self.assertEqual(self.the_loud_house()["noise_street"], "Hauptstraße")
