"""
Speed limits above 30 km/h other than 50, end to end. Not verified by a human yet.

Known gap: the pipeline only knows 50 and 60 above 30 km/h, other limits never
get potential. Whether 40 and 70 should is still to be decided. Their tests are
marked as expected failures and report when the behaviour changes.
"""

import unittest

from tests.verified.support.pipeline_scenario import SCHOOL_POTENTIAL, PipelineEndToEndTestCase


class SpeedLimitTests(PipelineEndToEndTestCase):
    """Every street with a speed limit above 30 km/h can get potential."""

    def a_street_with_speed_limit(self, speed_kmh):
        return self._a_street(maxspeed=str(speed_kmh), name=f"Tempo-{speed_kmh}-Straße")

    @unittest.expectedFailure   # known gap, see the note at the top
    def test_tempo40_street_next_to_school_has_potential(self):
        street = self.a_street_with_speed_limit(40)
        school = self.a_school_next_to(street)

        self.run_pipeline()

        self.assert_potential_streets_are({street: SCHOOL_POTENTIAL})
        self.assert_marked_as_source(school)

    def test_tempo60_street_next_to_school_has_potential(self):
        street = self.a_street_with_speed_limit(60)
        school = self.a_school_next_to(street)

        self.run_pipeline()

        self.assert_potential_streets_are({street: SCHOOL_POTENTIAL})
        self.assert_marked_as_source(school)

    @unittest.expectedFailure   # known gap, see the note at the top
    def test_tempo70_street_next_to_school_has_potential(self):
        street = self.a_street_with_speed_limit(70)
        school = self.a_school_next_to(street)

        self.run_pipeline()

        self.assert_potential_streets_are({street: SCHOOL_POTENTIAL})
        self.assert_marked_as_source(school)
