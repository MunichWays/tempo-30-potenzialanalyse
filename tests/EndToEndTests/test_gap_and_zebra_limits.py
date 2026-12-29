"""
When gaps and zebra crossings do not count, end to end. Not verified by a human yet.
"""

from tests.verified.support.overpass_mock import offset
from tests.verified.support.pipeline_scenario import (
    ZEBRA_POTENTIAL,
    PipelineEndToEndTestCase,
    Source,
    Street,
)


class GapLimitTests(PipelineEndToEndTestCase):
    """A gap needs a tempo-30 street at both ends."""

    def test_tempo30_street_at_only_one_end_is_no_gap(self):
        street = self.a_tempo50_street()
        Street(self.world, street.end, maxspeed="30", name="Tempo-30-Straße Ost")

        self.run_pipeline()

        self.assert_potential_streets_are({})


class ZebraLimitTests(PipelineEndToEndTestCase):
    """Zebra crossings count on streets above 30 km/h, up to 2 m from the centre line."""

    def a_zebra_crossing_at_distance(self, street, distance_m):
        position = offset(*street.start, east_m=street.next_free_spot(), north_m=distance_m)
        self.world.add_zebra(position)
        return Source("zebra", position)

    def test_zebra_crossing_counts_within_2_m_but_not_beyond(self):
        near_street = self.a_tempo50_street()
        near_zebra = self.a_zebra_crossing_at_distance(near_street, 1)
        far_street = self.a_tempo50_street()
        far_zebra = self.a_zebra_crossing_at_distance(far_street, 3)

        self.run_pipeline()

        self.assert_potential_streets_are({near_street: ZEBRA_POTENTIAL})
        self.assert_marked_as_source(near_zebra)
        self.assert_not_marked_as_source(far_zebra)

    def test_zebra_crossing_on_tempo30_street_gives_no_potential(self):
        street = self.a_tempo30_street()
        zebra = self.a_zebra_crossing_on(street)

        self.run_pipeline()

        self.assert_potential_streets_are({})
        self.assert_not_marked_as_source(zebra)
