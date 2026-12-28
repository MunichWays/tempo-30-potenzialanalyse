"""
One cause of potential per street, end to end.

Verified: Marius, 2026-12-28 (counter-check still open)
"""

from .support.pipeline_scenario import (
    AREA,
    DISABILITY_FACILITY_POTENTIAL,
    ELDERLY_HOME_POTENTIAL,
    GAP_POTENTIAL,
    HOSPITAL_POTENTIAL,
    PLAYGROUND_POTENTIAL,
    POINT,
    SCHOOL_POTENTIAL,
    ZEBRA_POTENTIAL,
    PipelineEndToEndTestCase,
)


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
        self.assert_speed_class(tempo30_west.osm_id, "T30-")
        self.assert_speed_class(tempo30_east.osm_id, "T30-")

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
