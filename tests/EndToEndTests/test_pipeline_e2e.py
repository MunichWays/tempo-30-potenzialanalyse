"""
End-to-end tests for the full potential calculation pipeline.

The scenario helpers (``self.a_tempo50_street()``, ...) are protected and live in
tests/verified/support. Tests here are not (yet) checked by a human, see
tests/verified/README.md.
"""

import unittest

from tests.verified.support.overpass_mock import offset
from tests.verified.support.pipeline_scenario import (
    AREA,
    DISABILITY_FACILITY_POTENTIAL,
    ELDERLY_HOME_POTENTIAL,
    FIRST_STREET_WEST_END,
    GAP_POTENTIAL,
    HOSPITAL_POTENTIAL,
    MULTIFACTOR_POTENTIAL,
    NOISE_POTENTIAL,
    PLAYGROUND_POTENTIAL,
    POINT,
    SCHOOL_POTENTIAL,
    ZEBRA_POTENTIAL,
    PipelineEndToEndTestCase,
)
from tests.verified.support.unfallatlas_mock import UnfallatlasServerMock


class SinglePotentialTypeTests(PipelineEndToEndTestCase):
    """One cause of potential on a street: the street gets exactly that potential type."""

    def test_zebra_crossing_gives_zebra_potential(self):
        street = self.a_tempo50_street()
        zebra = self.a_zebra_crossing_on(street)

        self.run_pipeline()

        self.assert_potential_streets_are({street: ZEBRA_POTENTIAL})
        self.assert_marked_as_source(zebra)

    def test_school_gives_school_potential(self):
        area_street = self.a_tempo50_street()
        school_area = self.a_school_next_to(area_street, mapped_as=AREA)
        point_street = self.a_tempo50_street()
        school_point = self.a_school_next_to(point_street, mapped_as=POINT)

        self.run_pipeline()

        self.assert_potential_streets_are({
            area_street: SCHOOL_POTENTIAL,
            point_street: SCHOOL_POTENTIAL,
        })
        self.assert_marked_as_source(school_area, school_point)

    def test_hospital_gives_hospital_potential(self):
        area_street = self.a_tempo50_street()
        hospital_area = self.a_hospital_next_to(area_street, mapped_as=AREA)
        point_street = self.a_tempo50_street()
        hospital_point = self.a_hospital_next_to(point_street, mapped_as=POINT)

        self.run_pipeline()

        self.assert_potential_streets_are({
            area_street: HOSPITAL_POTENTIAL,
            point_street: HOSPITAL_POTENTIAL,
        })
        self.assert_marked_as_source(hospital_area, hospital_point)

    def test_elderly_home_gives_elderly_home_potential(self):
        area_street = self.a_tempo50_street()
        elderly_home_area = self.an_elderly_home_next_to(area_street, mapped_as=AREA)
        point_street = self.a_tempo50_street()
        elderly_home_point = self.an_elderly_home_next_to(point_street, mapped_as=POINT)

        self.run_pipeline()

        self.assert_potential_streets_are({
            area_street: ELDERLY_HOME_POTENTIAL,
            point_street: ELDERLY_HOME_POTENTIAL,
        })
        self.assert_marked_as_source(elderly_home_area, elderly_home_point)

    def test_playground_gives_playground_potential(self):
        area_street = self.a_tempo50_street()
        playground_area = self.a_playground_next_to(area_street, mapped_as=AREA)
        point_street = self.a_tempo50_street()
        playground_point = self.a_playground_next_to(point_street, mapped_as=POINT)

        self.run_pipeline()

        self.assert_potential_streets_are({
            area_street: PLAYGROUND_POTENTIAL,
            point_street: PLAYGROUND_POTENTIAL,
        })
        self.assert_marked_as_source(playground_area, playground_point)

    def test_disability_facility_gives_disability_facility_potential(self):
        area_street = self.a_tempo50_street()
        facility_area = self.a_disability_facility_next_to(area_street, mapped_as=AREA)
        point_street = self.a_tempo50_street()
        facility_point = self.a_disability_facility_next_to(point_street, mapped_as=POINT)

        self.run_pipeline()

        self.assert_potential_streets_are({
            area_street: DISABILITY_FACILITY_POTENTIAL,
            point_street: DISABILITY_FACILITY_POTENTIAL,
        })
        self.assert_marked_as_source(facility_area, facility_point)

    def test_tempo50_between_tempo30_streets_gives_gap_potential(self):
        street, tempo30_west, tempo30_east = self.a_tempo50_street_between_tempo30_streets()

        self.run_pipeline()

        self.assert_potential_streets_are({street: GAP_POTENTIAL})
        self.assert_speed_class(street.osm_id, "T50+")
        self.assert_speed_class(tempo30_west, "T30-")
        self.assert_speed_class(tempo30_east, "T30-")

    def test_two_schools_on_one_street_are_not_multifactor(self):
        street = self.a_tempo50_street()
        first_school = self.a_school_next_to(street)
        second_school = self.a_school_next_to(street)

        self.run_pipeline()

        self.assert_potential_streets_are({street: SCHOOL_POTENTIAL})
        self.assert_marked_as_source(first_school, second_school)

    def test_two_different_schools_on_one_street_are_not_multifactor(self):
        street = self.a_tempo50_street()
        first_school = self.a_school_next_to(street, mapped_as=POINT)
        second_school = self.a_school_next_to(street, mapped_as=AREA)

        self.run_pipeline()

        self.assert_potential_streets_are({street: SCHOOL_POTENTIAL})
        self.assert_marked_as_source(first_school, second_school)

    def test_school_next_to_street_with_tempo30_during_school_hours_gives_no_potential(self):
        school_street = self.a_street_with_tempo30_during_school_hours()
        school = self.a_school_next_to(school_street)

        self.run_pipeline()

        self.assert_potential_streets_are({})
        self.assert_not_marked_as_source(school)


class MultifactorPotentialTests(PipelineEndToEndTestCase):
    """Different causes of potential on one street: the street gets multifactor potential."""

    def test_zebra_crossing_and_school(self):
        street = self.a_tempo50_street()
        zebra = self.a_zebra_crossing_on(street)
        school = self.a_school_next_to(street)

        self.run_pipeline()

        self.assert_potential_streets_are({street: MULTIFACTOR_POTENTIAL})
        self.assert_marked_as_source(zebra, school)

    def test_gap_and_hospital(self):
        street, _, _ = self.a_tempo50_street_between_tempo30_streets()
        hospital = self.a_hospital_next_to(street)

        self.run_pipeline()

        self.assert_potential_streets_are({street: MULTIFACTOR_POTENTIAL})
        self.assert_marked_as_source(hospital)

    def test_gap_and_zebra_crossing(self):
        street, _, _ = self.a_tempo50_street_between_tempo30_streets()
        zebra = self.a_zebra_crossing_on(street)

        self.run_pipeline()

        self.assert_potential_streets_are({street: MULTIFACTOR_POTENTIAL})
        self.assert_marked_as_source(zebra)

    def test_elderly_home_playground_and_disability_facility(self):
        street = self.a_tempo50_street()
        elderly_home = self.an_elderly_home_next_to(street)
        playground = self.a_playground_next_to(street)
        facility = self.a_disability_facility_next_to(street)

        self.run_pipeline()

        self.assert_potential_streets_are({street: MULTIFACTOR_POTENTIAL})
        self.assert_marked_as_source(elderly_home, playground, facility)

    def test_all_potential_types_on_one_street(self):
        street, _, _ = self.a_tempo50_street_between_tempo30_streets()
        sources = [
            self.a_zebra_crossing_on(street),
            self.a_school_next_to(street),
            self.a_hospital_next_to(street),
            self.an_elderly_home_next_to(street),
            self.a_playground_next_to(street),
            self.a_disability_facility_next_to(street),
        ]

        self.run_pipeline()

        self.assert_potential_streets_are({street: MULTIFACTOR_POTENTIAL})
        self.assert_marked_as_source(*sources)

    def test_different_types_on_separate_streets_are_not_multifactor(self):
        school_street = self.a_tempo50_street()
        school = self.a_school_next_to(school_street)
        zebra_street = self.a_tempo50_street()
        zebra = self.a_zebra_crossing_on(zebra_street)
        gap_street, _, _ = self.a_tempo50_street_between_tempo30_streets()

        self.run_pipeline()

        self.assert_potential_streets_are({
            school_street: SCHOOL_POTENTIAL,
            zebra_street: ZEBRA_POTENTIAL,
            gap_street: GAP_POTENTIAL,
        })
        self.assert_marked_as_source(school, zebra)

    def test_multifactor_street_next_to_single_factor_street(self):
        multifactor_street = self.a_tempo50_street()
        zebra = self.a_zebra_crossing_on(multifactor_street)
        playground_1 = self.a_playground_next_to(multifactor_street)
        single_factor_street = self.a_tempo50_street()
        playground_2 = self.a_playground_next_to(single_factor_street)

        self.run_pipeline()

        self.assert_potential_streets_are({
            multifactor_street: MULTIFACTOR_POTENTIAL,
            single_factor_street: PLAYGROUND_POTENTIAL,
        })
        self.assert_marked_as_source(zebra, playground_1, playground_2)


if __name__ == "__main__":
    unittest.main()


class CrashStatisticTests(PipelineEndToEndTestCase):
    """Unfallatlas crashes are clipped to the region and exported as their own layer."""

    def test_crashes_inside_region_are_exported_with_class(self):
        inside = offset(*FIRST_STREET_WEST_END, east_m=50)
        outside = (11.50, 48.20)   # east of the Olching bbox
        self.unfallatlas.add_crash(*inside, 2025, involved=("Rad", "PKW"), category=2)
        self.unfallatlas.add_crash(*inside, 2023, involved=("Fuss",))
        self.unfallatlas.add_crash(*outside, 2025)

        self.run_pipeline()

        self.assertEqual(self.crash_layers["crashes_2024"]["features"], [])
        features = [f for layer in self.crash_layers.values() for f in layer["features"]]
        self.assertEqual(len(features), 2)
        for feature in features:
            lon, lat = feature["geometry"]["coordinates"]
            self.assertAlmostEqual(lon, inside[0], places=6)
            self.assertAlmostEqual(lat, inside[1], places=6)

        by_year = {f["properties"]["UJAHR"]: f["properties"] for f in features}
        self.assertEqual(by_year["2025"]["Unfallklasse"], "Rad-PKW")
        self.assertEqual(by_year["2025"]["Unfallkategorie"], "Unfall mit Schwerverletzten")
        self.assertEqual(by_year["2023"]["Unfallklasse"], "Fuss")
        self.assertNotIn("LINREFX", by_year["2025"])
        for layer in self.crash_layers.values():
            self.assertIn("Unfallatlas", layer["attribution"])

    def test_crash_years_outside_selection_are_ignored(self):
        self.unfallatlas = UnfallatlasServerMock(years=[2021, 2022, 2023, 2024, 2025])
        spot = offset(*FIRST_STREET_WEST_END, east_m=50)
        for year in [2021, 2022, 2023, 2024, 2025]:
            self.unfallatlas.add_crash(*spot, year)

        self.run_pipeline()

        self.assertCountEqual(
            self.crash_layers.keys(), ["crashes_2023", "crashes_2024", "crashes_2025"]
        )
        for name, layer in self.crash_layers.items():
            self.assertEqual(
                [f["properties"]["UJAHR"] for f in layer["features"]], [name.removeprefix("crashes_")]
            )


class NoisePotentialTests(PipelineEndToEndTestCase):
    """Noise maps count where residential buildings are loud, not on the carriageway."""

    # ------------------------------------------------------------------
    # Reading the export
    # ------------------------------------------------------------------
    def exported_street(self, street) -> dict:
        """Properties of the street in streets_and_limit.geojson."""
        for feature in self.geojson["streets_and_limit"]["features"]:
            if feature["properties"]["osm_id"] == street.osm_id:
                return feature["properties"]
        self.fail("Street is not exported")

    def loud_houses_on(self, street) -> list[dict]:
        """Properties of the exported loud houses that belong to the street."""
        if "noise_buildings" not in self.geojson:
            return []
        street_name = self.exported_street(street)["name"]
        houses = [feature["properties"] for feature in self.geojson["noise_buildings"]["features"]]
        return [house for house in houses if house["noise_street"] == street_name]

    def the_loud_house_on(self, street) -> dict:
        """Properties of the only loud house on the street."""
        houses = self.loud_houses_on(street)
        self.assertEqual(len(houses), 1, "Expected exactly one loud house on the street")
        return houses[0]

    # ------------------------------------------------------------------
    # Potential
    # ------------------------------------------------------------------
    def test_loud_street_with_houses_gives_noise_potential(self):
        loud_street = self.a_tempo50_street(name="Laute Straße")
        self.a_noise_band_along(loud_street, 70)
        self.houses_next_to(loud_street, count=2)
        quieter_street = self.a_tempo50_street(name="Leisere Straße")
        self.a_noise_band_along(quieter_street, 60)
        self.houses_next_to(quieter_street, count=2)

        self.run_pipeline()

        self.assert_potential_streets_are({loud_street: NOISE_POTENTIAL})

        self.assertEqual(self.exported_street(loud_street)["noise_lden_max"], 70)
        self.assertEqual(self.exported_street(loud_street)["noise_lden_loud_buildings"], 2)
        self.assertEqual(len(self.loud_houses_on(loud_street)), 2)

        self.assertEqual(self.exported_street(quieter_street)["noise_lden_max"], 60)
        self.assertEqual(self.exported_street(quieter_street)["noise_lden_loud_buildings"], 0)
        self.assertEqual(len(self.loud_houses_on(quieter_street)), 0)

    def test_loud_street_without_houses_gives_no_potential(self):
        street = self.a_tempo50_street(name="Ausfallstraße")
        self.a_noise_band_along(street, 75)

        self.run_pipeline()

        self.assert_potential_streets_are({})
        self.assertNotIn("noise_lden_max", self.exported_street(street))

    def test_a_single_loud_house_is_enough(self):
        street = self.a_tempo50_street()
        self.a_noise_band_along(street, 70)
        self.houses_next_to(street, count=1)

        self.run_pipeline()

        self.assert_potential_streets_are({street: NOISE_POTENTIAL})
        self.assertTrue(self.the_loud_house_on(street)["potential_candidate"])

    def test_a_house_below_the_threshold_gives_no_potential(self):
        street = self.a_tempo50_street()
        self.a_noise_band_along(street, 60)
        self.houses_next_to(street, count=1)

        self.run_pipeline()

        self.assert_potential_streets_are({})
        self.assertNotIn("noise_buildings", self.geojson)

    def test_noise_and_school_give_multifactor_potential(self):
        street = self.a_tempo50_street()
        self.a_noise_band_along(street, 75)
        self.houses_next_to(street)
        school = self.a_school_next_to(street)

        self.run_pipeline()

        self.assert_potential_streets_are({street: MULTIFACTOR_POTENTIAL})
        self.assert_marked_as_source(school)

    # ------------------------------------------------------------------
    # Thresholds and priority
    # ------------------------------------------------------------------
    def test_without_priority_threshold_buildings_have_no_priority(self):
        street = self.a_tempo50_street()
        self.a_noise_band_along(street, 75)
        self.houses_next_to(street, count=1)

        self.run_pipeline()

        house = self.the_loud_house_on(street)
        self.assertNotIn("noise_priority", house)
        self.assertEqual(house["noise_category"], "Potenzial")

    def test_region_thresholds_decide_potential_and_priority(self):
        self.noise_thresholds_of_the_region(base=(64, 54), priority=(67, 57))
        loud_street = self.a_tempo50_street(name="Laute Straße")
        self.a_noise_band_along(loud_street, 64)    # below the default of 65
        self.houses_next_to(loud_street, count=1)
        very_loud_street = self.a_tempo50_street(name="Sehr laute Straße")
        self.a_noise_band_along(very_loud_street, 70)
        self.houses_next_to(very_loud_street, count=1)

        self.run_pipeline()

        self.assert_potential_streets_are({
            loud_street: NOISE_POTENTIAL,
            very_loud_street: NOISE_POTENTIAL,
        })

        loud_house = self.the_loud_house_on(loud_street)
        self.assertFalse(loud_house["noise_priority"])
        self.assertEqual(loud_house["noise_category"], "Potenzial")

        very_loud_house = self.the_loud_house_on(very_loud_street)
        self.assertTrue(very_loud_house["noise_priority"])
        self.assertEqual(very_loud_house["noise_category"], "Potenzial, priorisiert")

        # Only houses have a priority, streets do not
        for street in self.geojson["potential_streets"]["features"]:
            self.assertNotIn("noise_priority", street["properties"])

    def test_loud_tempo30_street_has_no_potential_but_its_houses_have_priority(self):
        self.noise_thresholds_of_the_region(base=(64, 54), priority=(67, 57))
        street = self.a_tempo30_street(name="Laute Tempo-30-Straße")
        self.a_noise_band_along(street, 70)
        self.houses_next_to(street, count=1)

        self.run_pipeline()

        self.assert_potential_streets_are({})
        house = self.the_loud_house_on(street)
        self.assertFalse(house["potential_candidate"])
        self.assertTrue(house["noise_priority"])
        self.assertEqual(house["noise_category"], "kein Potenzial, priorisiert")

    # ------------------------------------------------------------------
    # Exported layers
    # ------------------------------------------------------------------
    def test_loud_houses_are_exported_with_level_street_and_address(self):
        first_street = self.a_tempo50_street(name="Laute Straße")
        self.a_noise_band_along(first_street, 70)
        self.houses_next_to(first_street, count=1, addresses=[("Laute Straße", "12a")])
        second_street = self.a_tempo50_street(name="Andere laute Straße")
        self.a_noise_band_along(second_street, 75)
        self.houses_next_to(second_street, count=1)     # no address mapped

        self.run_pipeline()

        house_with_address = self.the_loud_house_on(first_street)
        self.assertEqual(house_with_address["noise_lden_db"], 70)
        self.assertEqual(house_with_address["street"], "Laute Straße")
        self.assertEqual(house_with_address["housenumber"], "12a")
        self.assertTrue(house_with_address["potential_candidate"])

        house_without_address = self.the_loud_house_on(second_street)
        self.assertEqual(house_without_address["noise_lden_db"], 75)
        self.assertNotIn("street", house_without_address)
        self.assertNotIn("housenumber", house_without_address)
        self.assertTrue(house_without_address["potential_candidate"])

        layer = self.geojson["noise_buildings"]
        self.assertEqual(layer["attribution"], "Testlärmkarte")
        self.assertEqual(len(layer["features"]), 2)
        for house in layer["features"]:
            self.assertEqual(house["geometry"]["type"], "Polygon")

    def test_noise_map_is_exported_with_its_levels(self):
        self.a_noise_band_along(self.a_tempo50_street(), 60)
        self.a_noise_band_along(self.a_tempo50_street(), 70)

        self.run_pipeline()

        layer = self.geojson["noise_lden"]
        levels = [band["properties"]["level_db"] for band in layer["features"]]
        self.assertCountEqual(levels, [60, 70])
        self.assertEqual(layer["attribution"], "Testlärmkarte")

    def test_regions_without_noise_maps_have_no_noise_columns(self):
        street = self.a_tempo50_street()
        self.houses_next_to(street)

        self.run_pipeline()

        self.assert_potential_streets_are({})
        noise_columns = [name for name in self.exported_street(street) if name.startswith("noise_")]
        self.assertEqual(noise_columns, [])
