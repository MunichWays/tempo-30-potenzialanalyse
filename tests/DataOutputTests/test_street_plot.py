import unittest

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from shapely.geometry import LineString, Point, box  # noqa: E402

from DataOutput.StreetPlot import StreetPlot  # noqa: E402
import numpy as np  # noqa: E402

from Model.NoiseLayer import POINT, POLYGON, RASTER, NoiseLayer  # noqa: E402
from Model.NoiseRaster import NoiseRaster  # noqa: E402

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

    def legend_labels(self, fig, panel: int = 0) -> list[str]:
        return [text.get_text() for text in fig.axes[panel].get_legend().get_texts()]

    def test_speed_groups_and_present_potential_types_only(self):
        fig = StreetPlot.plot_map(streets())

        labels = self.legend_labels(fig)
        self.assertIn("≤ T30 (auch zeitweise)", labels)
        self.assertIn("≥ T50", labels)
        self.assertIn("Keine Daten", labels)
        self.assertIn("Lärmbelastung", labels)
        self.assertNotIn("Krankenhaus", labels)
        self.assertFalse(any("dB(A)" in label for label in labels))
        self.assertEqual(len(fig.axes), 1)    # without noise data a single map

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

        potential, noise_labels = self.legend_labels(fig, 0), self.legend_labels(fig, 1)
        self.assertIn("Auslöser (Farbe = Potenzialart)", potential)
        self.assertFalse(any("dB(A)" in label for label in potential))
        self.assertTrue(any("Lnight" in label for label in noise_labels))
        self.assertIn("≥ 75", noise_labels)
        self.assertNotIn("Lärmbelastung", noise_labels)

    def test_potential_and_noise_are_separate_maps_with_linked_zoom(self):
        levels = np.array([[70.0]], dtype=np.float32)
        raster = NoiseLayer("lden", kind=RASTER, raster=NoiseRaster(levels, 0.0, 300.0, 300.0))

        fig = StreetPlot.plot_map(streets(), noise_data={"lden": raster})

        potential_ax, noise_ax = fig.axes
        self.assertEqual(potential_ax.get_images(), [])
        self.assertEqual(len(noise_ax.get_images()), 1)
        self.assertIn(noise_ax, potential_ax.get_shared_x_axes().get_siblings(potential_ax))
        potential_ax.set_xlim(10, 20)
        self.assertEqual(noise_ax.get_xlim(), (10, 20))

    def test_loud_segments_are_marked_on_the_noise_map(self):
        gdf = streets()
        gdf["noise_lden_loud_buildings"] = [5, 3, 0, 0, 9]   # only segment 2 is T50 without conditional 30
        levels = np.array([[70.0]], dtype=np.float32)
        raster = NoiseLayer("lden", kind=RASTER, raster=NoiseRaster(levels, 0.0, 300.0, 300.0))

        fig = StreetPlot.plot_map(gdf, noise_data={"lden": raster})

        self.assertIn("≥ T50 mit Lärmpotenzial", self.legend_labels(fig, 1))

    def test_noise_raster_is_drawn(self):
        levels = np.array([[np.nan, 57.0], [66.0, 78.0]], dtype=np.float32)
        raster = NoiseLayer("lden", kind=RASTER, raster=NoiseRaster(levels, 0.0, 100.0, 50.0))

        fig = StreetPlot.plot_map(streets(), noise_data={"lden": raster})

        self.assertEqual(len(fig.axes[1].get_images()), 1)
        self.assertTrue(any("Lden" in label for label in self.legend_labels(fig, 1)))

    def test_lden_contours_are_preferred_over_lnight(self):
        def layer(indicator):
            features = gpd.GeoDataFrame({"level_db": [65.0]}, geometry=[box(0, 0, 100, 100)], crs=CRS)
            return NoiseLayer(indicator, features, POLYGON)

        fig = StreetPlot.plot_map(streets(), noise_data={"lnight": layer("lnight"), "lden": layer("lden")})

        labels = self.legend_labels(fig, 1)
        self.assertTrue(any("Lden" in label for label in labels))
        self.assertFalse(any("Lnight" in label for label in labels))


if __name__ == "__main__":
    unittest.main()
