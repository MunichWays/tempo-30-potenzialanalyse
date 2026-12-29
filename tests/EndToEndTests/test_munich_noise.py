"""
Noise potential with the data format of München, end to end. Not verified by a human yet.

The thresholds and the noise source definition are the real ones from config/.
Only the two GeoTIFF files of the LfU are replaced by artificial ones.
"""

from dataclasses import replace

import geopandas as gpd
import numpy as np
import shapely

from NoiseSourceStorage import NoiseSourceStorage
from RegionStorage import RegionStorage

from tests.NoiseTests.raster_mock import write_geotiff
from tests.verified.support.pipeline_scenario import (
    NOISE_BAND_EACH_SIDE_M,
    NOISE_POTENTIAL,
    PipelineEndToEndTestCase,
)

METRIC_CRS = "EPSG:25832"
CELL_SIZE_M = 10            # like the files of the LfU
MAP_MARGIN_M = 100          # cells without data around the streets


class MunichNoiseTests(PipelineEndToEndTestCase):
    """München: loud from 64 dB (Lden) or 54 dB (Lnight), priority from 67 or 57 dB."""

    def setUp(self):
        super().setUp()
        self.munich = RegionStorage.get("München")
        self._noise_thresholds = self.munich.noise_thresholds
        self._noisy_streets = []    # (street, {"lden": level, "lnight": level})

    # ------------------------------------------------------------------
    # Tests
    # ------------------------------------------------------------------
    def test_street_that_is_only_loud_at_night_has_potential(self):
        street = self.a_street_with_a_house_and_noise(lden=60, lnight=55)

        self.run_pipeline()

        self.assert_potential_streets_are({street: NOISE_POTENTIAL})
        house = self.the_only_loud_house()
        self.assertEqual(house["noise_lden_db"], 60)
        self.assertEqual(house["noise_lnight_db"], 55)

    def test_street_that_is_only_loud_over_the_whole_day_has_potential(self):
        street = self.a_street_with_a_house_and_noise(lden=65, lnight=50)

        self.run_pipeline()

        self.assert_potential_streets_are({street: NOISE_POTENTIAL})

    def test_levels_exactly_at_the_threshold_count_but_not_just_below(self):
        at_day_threshold = self.a_street_with_a_house_and_noise(lden=64.0, lnight=53.9)
        at_night_threshold = self.a_street_with_a_house_and_noise(lden=63.9, lnight=54.0)
        self.a_street_with_a_house_and_noise(lden=63.9, lnight=53.9)

        self.run_pipeline()

        self.assert_potential_streets_are({
            at_day_threshold: NOISE_POTENTIAL,
            at_night_threshold: NOISE_POTENTIAL,
        })

    def test_house_has_priority_from_the_night_level_alone(self):
        self.a_street_with_a_house_and_noise(lden=60, lnight=57)

        self.run_pipeline()

        house = self.the_only_loud_house()
        self.assertTrue(house["noise_priority"])
        self.assertEqual(house["noise_category"], "Potenzial, priorisiert")

    def test_house_just_below_both_priority_levels_has_no_priority(self):
        self.a_street_with_a_house_and_noise(lden=66.9, lnight=56.9)

        self.run_pipeline()

        house = self.the_only_loud_house()
        self.assertFalse(house["noise_priority"])
        self.assertEqual(house["noise_category"], "Potenzial")

    # ------------------------------------------------------------------
    # Given
    # ------------------------------------------------------------------
    def a_street_with_a_house_and_noise(self, lden, lnight):
        street = self.a_tempo50_street()
        self.houses_next_to(street, count=1)
        self._noisy_streets.append((street, {"lden": lden, "lnight": lnight}))
        return street

    # ------------------------------------------------------------------
    # Then
    # ------------------------------------------------------------------
    def the_only_loud_house(self):
        houses = self.geojson["noise_buildings"]["features"]
        self.assertEqual(len(houses), 1, "Expected exactly one loud house")
        return houses[0]["properties"]

    # ------------------------------------------------------------------
    # Noise map files
    # ------------------------------------------------------------------
    def _noise_sources(self):
        """The noise sources of München, reading the artificial files instead of the real ones."""
        sources = []
        for name in self.munich.noise_sources:
            for source in NoiseSourceStorage.get(name):
                path = self.tmp_dir / f"{source.indicator}.tif"
                self._write_noise_map(path, source.indicator)
                sources.append(replace(source, path=str(path)))
        return tuple(sources)

    def _write_noise_map(self, path, indicator):
        """One level per cell: the level of the street within 20 m of it, otherwise no data."""
        lines = [shapely.LineString([street.start, street.end]) for street, _ in self._noisy_streets]
        areas = gpd.GeoSeries(lines, crs="EPSG:4326").to_crs(METRIC_CRS).buffer(NOISE_BAND_EACH_SIDE_M)

        west, south, east, north = areas.buffer(MAP_MARGIN_M).total_bounds
        west, north = np.floor(west / CELL_SIZE_M) * CELL_SIZE_M, np.ceil(north / CELL_SIZE_M) * CELL_SIZE_M
        x, y = np.meshgrid(
            np.arange(west + CELL_SIZE_M / 2, east, CELL_SIZE_M),
            np.arange(north - CELL_SIZE_M / 2, south, -CELL_SIZE_M),
        )

        levels = np.full(x.shape, np.nan)
        for area, (_, level_by_indicator) in zip(areas, self._noisy_streets):
            levels[shapely.contains_xy(area, x, y)] = level_by_indicator[indicator]
        write_geotiff(path, levels, west=west, north=north, resolution=CELL_SIZE_M)
