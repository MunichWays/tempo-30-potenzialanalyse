"""
Search distance around streets, end to end. Not verified by a human yet.
"""

from tests.verified.support.overpass_mock import offset
from tests.verified.support.pipeline_scenario import (
    AREA,
    FACILITY_EDGE_LENGTH_M,
    POINT,
    SCHOOL_POTENTIAL,
    PipelineEndToEndTestCase,
)


class SearchDistanceTests(PipelineEndToEndTestCase):
    """Facilities count up to 20 m from the centre line of the street."""

    def a_school_at_distance(self, street, distance_m, mapped_as):
        """``distance_m``: from the centre line to the point or the nearest edge of the area."""
        if mapped_as == AREA:
            distance_m += FACILITY_EDGE_LENGTH_M / 2
        centre = offset(*street.start, east_m=street.next_free_spot(), north_m=distance_m)
        return self._add_facility("educational_buildings", centre, "Grundschule am Test", mapped_as)

    def test_school_counts_within_20_m_but_not_beyond(self):
        near_point_street = self.a_tempo50_street()
        near_point = self.a_school_at_distance(near_point_street, 19, mapped_as=POINT)
        near_area_street = self.a_tempo50_street()
        near_area = self.a_school_at_distance(near_area_street, 19, mapped_as=AREA)

        far_point_street = self.a_tempo50_street()
        far_point = self.a_school_at_distance(far_point_street, 21, mapped_as=POINT)
        far_area_street = self.a_tempo50_street()
        far_area = self.a_school_at_distance(far_area_street, 21, mapped_as=AREA)

        self.run_pipeline()

        self.assert_potential_streets_are({
            near_point_street: SCHOOL_POTENTIAL,
            near_area_street: SCHOOL_POTENTIAL,
        })
        self.assert_marked_as_source(near_point, near_area)
        self.assert_not_marked_as_source(far_point, far_area)
