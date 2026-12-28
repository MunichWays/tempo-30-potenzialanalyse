"""
Several causes of potential on one street, end to end.

Verified: Marius, 2026-12-28 (counter-check still open)
"""

from .support.pipeline_scenario import (
    GAP_POTENTIAL,
    MULTIFACTOR_POTENTIAL,
    PLAYGROUND_POTENTIAL,
    SCHOOL_POTENTIAL,
    ZEBRA_POTENTIAL,
    PipelineEndToEndTestCase,
)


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
