"""
Local overview map (matplotlib) of the potential calculation.

Layers, bottom to top:

1. noise exposure (optional): contour bands or facade points, light-to-dark blue
2. all streets in two neutral greys: <= T30 (incl. conditional T30) and >= T50
3. streets with potential, thick, one colour per potential type
4. sources that caused potential (zebra crossings, schools, ...), small
   markers in the colour of their potential type
"""

import geopandas as gpd
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from shapely.geometry import LineString, MultiLineString, Point

from DataRetrieval.NoiseDataRetrieval import POINT, NoiseLayer

PLOT_CRS = "EPSG:25832"

# Base network: neutral, so the potential colours stand out
LOW_SPEED_COLOR = "#c9c8c3"     # <= T30
HIGH_SPEED_COLOR = "#52514e"    # >= T50
LOW_SPEED_CLASSES = {"10", "20", "30", "30_Zone"}
HIGH_SPEED_CLASSES = {"50", "60"}

# Potential types: categorical palette in fixed slot order. Noise takes the
# blue slot, matching the blue noise ramp underneath.
POTENTIAL_STYLES = {
    "T30_Potenzial_Laerm":                  ("#2a78d6", "Lärmbelastung"),
    "T30_Potenzial_Schule":                 ("#eb6834", "Bildungseinrichtung"),
    "T30_Potenzial_Zebrastreifen":          ("#1baf7a", "Zebrastreifen"),
    "T30_Potenzial_Spielplatz":             ("#eda100", "Spielplatz"),
    "T30_Potenzial_Altenheim":              ("#e87ba4", "Seniorenwohnheim"),
    "T30_Potenzial_Luecke":                 ("#008300", "Lückenschluss"),
    "T30_Potenzial_Behinderteneinrichtung": ("#6250d6", "Behinderteneinrichtung"),
    "T30_Potenzial_Krankenhaus":            ("#e34948", "Krankenhaus"),
    "T30_Potenzial_Multifaktor":            ("#0b0b0b", "Mehrere Faktoren"),
}

# Sources (zebra crossings, buildings) -> potential type they cause
SOURCE_POTENTIAL_TYPE = {
    "zebra": "T30_Potenzial_Zebrastreifen",
    "educational_buildings": "T30_Potenzial_Schule",
    "hospitals": "T30_Potenzial_Krankenhaus",
    "elderly_homes": "T30_Potenzial_Altenheim",
    "playgrounds": "T30_Potenzial_Spielplatz",
    "disability_facilities": "T30_Potenzial_Behinderteneinrichtung",
}

# Noise: 5 dB bands on a single-hue blue ramp (light = quieter)
NOISE_BOUNDS = [55, 60, 65, 70, 75, 200]
NOISE_COLORS = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#1c5cab"]
NOISE_LABELS = {"lden": "Lärm L_DEN", "lnight": "Lärm L_Night"}


class StreetPlot:

    @staticmethod
    def plot_map(
        streets_gdf: gpd.GeoDataFrame,
        zebra_gdf: gpd.GeoDataFrame | None = None,
        bdg_data: dict[str, gpd.GeoDataFrame] | None = None,
        noise_data: dict[str, NoiseLayer] | None = None,
        figsize=(11, 9),
        debug_endpoints: bool = False,
    ):
        streets = streets_gdf.to_crs(PLOT_CRS)
        fig, ax = plt.subplots(figsize=figsize)
        legend = []

        noise_indicator = StreetPlot._plot_noise(ax, noise_data)

        speed = streets["maxspeed_class"].astype(str)
        low = speed.isin(LOW_SPEED_CLASSES) | (streets["conditional_speed"] == "30")
        high = speed.isin(HIGH_SPEED_CLASSES) & ~low
        unknown = ~(low | high)

        if unknown.any():
            streets[unknown].plot(ax=ax, color=LOW_SPEED_COLOR, linewidth=0.4, alpha=0.6, zorder=2)
        streets[low].plot(ax=ax, color=LOW_SPEED_COLOR, linewidth=0.9, zorder=2)
        streets[high].plot(ax=ax, color=HIGH_SPEED_COLOR, linewidth=1.2, zorder=3)
        legend += [
            StreetPlot._header("Tempolimit"),
            Line2D([0], [0], color=LOW_SPEED_COLOR, lw=2, label="≤ T30 (auch zeitweise)"),
            Line2D([0], [0], color=HIGH_SPEED_COLOR, lw=2, label="≥ T50"),
        ]
        if unknown.any():
            legend.append(Line2D([0], [0], color=LOW_SPEED_COLOR, lw=1, alpha=0.6, label="Keine Daten"))

        present = []
        if "feature_type" in streets.columns:
            for feature_type, (color, _) in POTENTIAL_STYLES.items():
                selected = streets[streets["feature_type"] == feature_type]
                if not selected.empty:
                    selected.plot(ax=ax, color=color, linewidth=3.0, zorder=4)
                    present.append(feature_type)
        if present:
            legend.append(StreetPlot._header("Potenzial durch"))
            legend += [
                Line2D([0], [0], color=POTENTIAL_STYLES[t][0], lw=3, label=POTENTIAL_STYLES[t][1])
                for t in present
            ]

        sources = dict(bdg_data or {})
        if zebra_gdf is not None:
            sources["zebra"] = zebra_gdf
        if StreetPlot._plot_sources(ax, sources):
            legend.append(Line2D(
                [0], [0], color="none", marker="o", markersize=6, markerfacecolor="#52514e",
                markeredgecolor="white", label="Auslöser (Farbe = Potenzialart)",
            ))

        if noise_indicator:
            legend.append(StreetPlot._header(f"{NOISE_LABELS[noise_indicator]} in dB(A)"))
            legend += [
                Patch(facecolor=color, edgecolor="none",
                      label=f"≥ {lower}" if upper >= 200 else f"{lower}–{upper}")
                for lower, upper, color in zip(NOISE_BOUNDS, NOISE_BOUNDS[1:], NOISE_COLORS)
            ]

        if debug_endpoints:
            StreetPlot.plot_debug_points(ax, streets)

        ax.legend(
            handles=legend, loc="upper left", bbox_to_anchor=(1.01, 1.0),
            frameon=False, fontsize=9, handlelength=2.2,
        )
        ax.set_axis_off()
        ax.set_aspect("equal")
        ax.set_title("Tempo-30-Potenzial", loc="left", fontsize=13)
        fig.tight_layout()
        return fig

    # ------------------------------------------------------------------
    # Layers
    # ------------------------------------------------------------------
    @staticmethod
    def _plot_noise(ax, noise_data: dict[str, NoiseLayer] | None) -> str | None:
        """Draw L_DEN (or L_Night if only that exists); returns the drawn indicator."""
        if not noise_data:
            return None
        indicator = "lden" if "lden" in noise_data else next(iter(noise_data))
        layer = noise_data[indicator]
        if layer.features.empty:
            return None

        cmap = ListedColormap(NOISE_COLORS)
        norm = BoundaryNorm(NOISE_BOUNDS, cmap.N)
        features = layer.features.to_crs(PLOT_CRS)
        features = features[features["level_db"] >= NOISE_BOUNDS[0]]
        if layer.kind == POINT:
            features.sort_values("level_db").plot(
                ax=ax, column="level_db", cmap=cmap, norm=norm,
                markersize=2, linewidth=0, rasterized=True, zorder=1,
            )
        else:
            features.plot(
                ax=ax, column="level_db", cmap=cmap, norm=norm,
                linewidth=0, alpha=0.8, rasterized=True, zorder=1,
            )
        return indicator

    @staticmethod
    def _plot_sources(ax, sources: dict[str, gpd.GeoDataFrame]) -> bool:
        """Only sources that caused potential, in the colour of their potential type."""
        plotted = False
        for key, features in sources.items():
            if features is None or features.empty or "potential_candidate" not in features.columns:
                continue
            candidates = features[features["potential_candidate"] == True]  # noqa: E712
            if candidates.empty:
                continue
            color = POTENTIAL_STYLES[SOURCE_POTENTIAL_TYPE[key]][0]
            points = candidates.to_crs(PLOT_CRS).copy()
            points["geometry"] = points.geometry.representative_point()
            points.plot(
                ax=ax, color=color, marker="o", markersize=28,
                edgecolor="white", linewidth=0.8, zorder=5,
            )
            plotted = True
        return plotted

    @staticmethod
    def _header(text: str) -> Line2D:
        return Line2D([0], [0], color="none", label=f"$\\bf{{{text.replace(' ', '~')}}}$")

    # ------------------------------------------------------------------
    # Debug only
    # ------------------------------------------------------------------
    @staticmethod
    def _extract_start_end_points(gdf):
        starts, ends = [], []
        for geom in gdf.geometry:
            if isinstance(geom, LineString):
                coords = list(geom.coords)
                starts.append(Point(coords[0]))
                ends.append(Point(coords[-1]))
            elif isinstance(geom, MultiLineString):
                starts.append(Point(list(geom.geoms[0].coords)[0]))
                ends.append(Point(list(geom.geoms[-1].coords)[-1]))
        return (
            gpd.GeoDataFrame(geometry=starts, crs=gdf.crs),
            gpd.GeoDataFrame(geometry=ends, crs=gdf.crs),
        )

    @staticmethod
    def plot_debug_points(ax, streets_gdf):
        start_gdf, end_gdf = StreetPlot._extract_start_end_points(streets_gdf)
        start_gdf.plot(ax=ax, color="limegreen", marker="o", markersize=25, zorder=6)
        end_gdf.plot(ax=ax, color="red", marker="x", markersize=30, zorder=6)
