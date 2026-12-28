"""
Noise potential, end to end.

Verified: Marius, 2026-12-28 (counter-check still open)
"""

from .support.pipeline_scenario import (
    MULTIFACTOR_POTENTIAL,
    NOISE_POTENTIAL,
    PipelineEndToEndTestCase,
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
