"""
Local overview map (matplotlib) of the potential calculation.

Without noise data there is one map; with noise data there are two maps side
by side with linked zoom and pan, so the potential colours and the noise
ramp never overlap:

Left, "Tempo-30-Potenzial":
1. all streets in two neutral greys: <= T30 (incl. conditional T30) and >= T50
2. streets with potential, thick, one colour per potential type
3. sources that caused potential (zebra crossings, schools, ...), small
   markers in the colour of their potential type

Right, "Lärmbelastung":
1. noise exposure: contour bands, raster or facade points, yellow (quieter)
   to dark red / violet (louder)
2. the >= T50 network, thin, for orientation
3. the >= T50 segments the noise criterion marks as loud, in black
"""

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import patheffects
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from shapely.geometry import LineString, MultiLineString, Point

from Model.NoiseLayer import POINT, RASTER, NoiseLayer
from PotentialCalculation.NoisePotential import NoisePotential

PLOT_CRS = "EPSG:25832"

# Base network: neutral, so the potential colours stand out
LOW_SPEED_COLOR = "#c9c8c3"     # <= T30
HIGH_SPEED_COLOR = "#52514e"    # >= T50
LOUD_SEGMENT_COLOR = "#0b0b0b"  # noise panel: segments loud enough for potential
LOW_SPEED_CLASSES = {"10", "20", "30", "30_Zone"}
HIGH_SPEED_CLASSES = {"50", "60"}

# Potential types: categorical palette in fixed slot order. Noise takes the
# blue slot; the noise map uses a warm ramp, so the two never get confused.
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

# Noise: 5 dB bands from yellow (quieter) to dark red / violet (louder).
# OKLab lightness falls steadily (92 -> 81 -> 69 -> 53 -> 38), so louder
# always reads darker; the threshold 65 dB(A) is where orange turns red.
NOISE_BOUNDS = [55, 60, 65, 70, 75, 200]
NOISE_COLORS = ["#fee391", "#fdae61", "#f46d43", "#c2253c", "#6b1d5e"]
NOISE_LABELS = {"lden": "Lärm Lden", "lnight": "Lärm Lnight"}


class StreetPlot:

    @staticmethod
    def plot_map(
        streets_gdf: gpd.GeoDataFrame,
        zebra_gdf: gpd.GeoDataFrame | None = None,
        bdg_data: dict[str, gpd.GeoDataFrame] | None = None,
        noise_data: dict[str, NoiseLayer] | None = None,
        figsize=None,
        debug_endpoints: bool = False,
    ):
        """
        Returns the figure. ``fig.axes[0]`` is the potential map; with noise
        data ``fig.axes[1]`` is the noise map (zoom and pan are linked).
        """
        streets = streets_gdf.to_crs(PLOT_CRS)
        indicator = StreetPlot._noise_indicator(noise_data)

        if indicator:
            fig, (potential_ax, noise_ax) = plt.subplots(
                1, 2, figsize=figsize or (18, 11), sharex=True, sharey=True, layout="constrained",
            )
        else:
            fig, potential_ax = plt.subplots(figsize=figsize or (11, 11), layout="constrained")
            noise_ax = None

        StreetPlot._plot_potential_map(potential_ax, streets, zebra_gdf, bdg_data)
        if debug_endpoints:
            StreetPlot.plot_debug_points(potential_ax, streets)
        if noise_ax is not None:
            StreetPlot._plot_noise_map(noise_ax, streets, noise_data[indicator])

        return fig

    # ------------------------------------------------------------------
    # Maps
    # ------------------------------------------------------------------
    @staticmethod
    def _plot_potential_map(ax, streets, zebra_gdf, bdg_data) -> None:
        low, high, unknown = StreetPlot._speed_groups(streets)

        if unknown.any():
            streets[unknown].plot(ax=ax, color=LOW_SPEED_COLOR, linewidth=0.4, alpha=0.6, zorder=2)
        streets[low].plot(ax=ax, color=LOW_SPEED_COLOR, linewidth=0.9, zorder=2)
        streets[high].plot(ax=ax, color=HIGH_SPEED_COLOR, linewidth=1.2, zorder=3)
        legend = [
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

        StreetPlot._finish(ax, "Tempo-30-Potenzial", legend)

    @staticmethod
    def _plot_noise_map(ax, streets, layer: NoiseLayer) -> None:
        StreetPlot._plot_noise(ax, layer)

        _, high, _ = StreetPlot._speed_groups(streets)
        streets[high].plot(ax=ax, color=HIGH_SPEED_COLOR, linewidth=0.6, alpha=0.7, zorder=3)
        legend = [
            StreetPlot._header("Straßen"),
            Line2D([0], [0], color=HIGH_SPEED_COLOR, lw=1.5, alpha=0.7, label="≥ T50"),
        ]

        loud_ids = NoisePotential.find_tempo50_segments_with_high_noise(streets).street_ids
        loud = streets[streets["osm_id"].isin(loud_ids)] if loud_ids else streets.iloc[0:0]
        if not loud.empty:
            # white halo so the black line stays visible on the dark red / violet bands
            loud.plot(
                ax=ax, color=LOUD_SEGMENT_COLOR, linewidth=2.2, zorder=4,
                path_effects=[patheffects.Stroke(linewidth=4.0, foreground="white"), patheffects.Normal()],
            )
            legend.append(Line2D([0], [0], color=LOUD_SEGMENT_COLOR, lw=2.5,
                                 label="≥ T50 mit Lärmpotenzial"))

        legend.append(StreetPlot._header(f"{NOISE_LABELS[layer.indicator]} in dB(A)"))
        legend += [
            Patch(facecolor=color, edgecolor="none",
                  label=f"≥ {lower}" if upper >= 200 else f"{lower}–{upper}")
            for lower, upper, color in zip(NOISE_BOUNDS, NOISE_BOUNDS[1:], NOISE_COLORS)
        ]

        StreetPlot._finish(ax, "Lärmbelastung", legend)

    # ------------------------------------------------------------------
    # Layers
    # ------------------------------------------------------------------
    @staticmethod
    def _noise_indicator(noise_data: dict[str, NoiseLayer] | None) -> str | None:
        """L_DEN, or L_Night if only that exists; None without drawable noise data."""
        if not noise_data:
            return None
        indicator = "lden" if "lden" in noise_data else next(iter(noise_data))
        return indicator if noise_data[indicator].size > 0 else None

    @staticmethod
    def _plot_noise(ax, layer: NoiseLayer) -> None:
        cmap = ListedColormap(NOISE_COLORS)
        norm = BoundaryNorm(NOISE_BOUNDS, cmap.N)
        if layer.kind == RASTER:
            levels = np.ma.masked_less(np.nan_to_num(layer.raster.levels, nan=0.0), NOISE_BOUNDS[0])
            ax.imshow(
                levels, cmap=cmap, norm=norm, extent=layer.raster.extent,
                interpolation="nearest", zorder=1,
            )
            return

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
                linewidth=0, rasterized=True, zorder=1,
            )

    @staticmethod
    def _speed_groups(streets):
        speed = streets["maxspeed_class"].astype(str)
        low = speed.isin(LOW_SPEED_CLASSES) | (streets["conditional_speed"] == "30")
        high = speed.isin(HIGH_SPEED_CLASSES) & ~low
        return low, high, ~(low | high)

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
    def _finish(ax, title: str, legend: list) -> None:
        # Legend below the map, one column per group (a group starts at a header)
        groups = []
        for handle in legend:
            if handle.get_label().startswith("$\\bf") or not groups:
                groups.append([])
            groups[-1].append(handle)
        rows = max(len(group) for group in groups)
        blank = Line2D([0], [0], color="none", label=" ")
        handles = [h for group in groups for h in group + [blank] * (rows - len(group))]
        ax.legend(
            handles=handles, loc="upper left", bbox_to_anchor=(0.0, -0.01),
            ncol=len(groups), frameon=False, fontsize=9, handlelength=2.2,
        )
        ax.set_axis_off()
        ax.set_anchor("N")      # both maps start at the same height
        ax.set_aspect("equal")
        ax.set_title(title, loc="left", fontsize=13)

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
