import unittest

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from shapely.geometry import LineString, Point, box  # noqa: E402

from DataOutput.StreetPlot import StreetPlot  # noqa: E402
from DataRetrieval.NoiseDataRetrieval import POINT, POLYGON, NoiseLayer  # noqa: E402

CRS = "EPSG:25832"


def streets() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {
            "osm_id": [1, 2, 3, 4, 5],
            "maxspeed_class": ["30", "50", "50", "Keine Daten", "50"],
            "conditional_speed": [None, None, None, None, "30"],
            "feature_type": [None, "T30_Potenzial_Laerm", None, None, None],
        },
        geometry=[LineString([(0, i * 50), (100, i * 50)]) for i in range(5)],
        crs=CRS,
    )


class StreetPlotTests(unittest.TestCase):
    def tearDown(self):
        plt.close("all")

    def legend_labels(self, fig) -> list[str]:
        return [text.get_text() for text in fig.axes[0].get_legend().get_texts()]

    def test_speed_groups_and_present_potential_types_only(self):
        fig = StreetPlot.plot_map(streets())

        labels = self.legend_labels(fig)
        self.assertIn("≤ T30 (auch zeitweise)", labels)
        self.assertIn("≥ T50", labels)
        self.assertIn("Keine Daten", labels)
        self.assertIn("Lärmbelastung", labels)
        self.assertNotIn("Krankenhaus", labels)
        self.assertFalse(any("dB(A)" in label for label in labels))

    def test_noise_points_and_sources_are_drawn(self):
        noise = {
            "lnight": NoiseLayer(
                "lnight",
                gpd.GeoDataFrame({"level_db": [56.0, 71.0]}, geometry=[Point(10, 60), Point(20, 60)], crs=CRS),
                POINT,
            )
        }
        schools = gpd.GeoDataFrame(
            {"potential_candidate": [True, False]},
            geometry=[box(40, 55, 50, 65), Point(0, 500)],
            crs=CRS,
        )

        fig = StreetPlot.plot_map(streets(), bdg_data={"educational_buildings": schools}, noise_data=noise)

        labels = self.legend_labels(fig)
        self.assertTrue(any("L_Night" in label for label in labels))
        self.assertIn("≥ 75", labels)
        self.assertIn("Auslöser (Farbe = Potenzialart)", labels)

    def test_lden_contours_are_preferred_over_lnight(self):
        def layer(indicator):
            features = gpd.GeoDataFrame({"level_db": [65.0]}, geometry=[box(0, 0, 100, 100)], crs=CRS)
            return NoiseLayer(indicator, features, POLYGON)

        fig = StreetPlot.plot_map(streets(), noise_data={"lnight": layer("lnight"), "lden": layer("lden")})

        labels = self.legend_labels(fig)
        self.assertTrue(any("L_DEN" in label for label in labels))
        self.assertFalse(any("L_Night" in label for label in labels))


if __name__ == "__main__":
    unittest.main()
