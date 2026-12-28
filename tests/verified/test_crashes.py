"""
Crash statistic, end to end.

Verified: Marius, 2026-12-28 (counter-check still open)
"""

from .support.overpass_mock import offset
from .support.pipeline_scenario import (
    FIRST_STREET_WEST_END,
    PipelineEndToEndTestCase,
)
from .support.unfallatlas_mock import UnfallatlasServerMock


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
