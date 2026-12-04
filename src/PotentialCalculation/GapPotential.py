import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Tuple

import geopandas as gpd
import numpy as np
import shapely
from pyproj import Transformer
from tqdm import tqdm

from PotentialCalculation.PotentialCalculationResult import PotentialCalculationResult

# create once (cheap but still better than recreating every call)
_TRANSFORMER_3857_TO_4326 = Transformer.from_crs(
    "EPSG:3857",
    "EPSG:4326",
    always_xy=True,
)

def point_to_lonlat(pt):
    lon, lat = _TRANSFORMER_3857_TO_4326.transform(pt.x, pt.y)
    return lon, lat


DEBUG_STREET = "landwehrstraße"  # lowercase, None = off
DEBUG_ON = False

def dbg(street_name, msg):
    if DEBUG_ON and str(street_name or "").lower() == DEBUG_STREET:
        print(msg)


TEMPO_30_CLASSES = {"30", "30_Zone"}

PointKey = Tuple[float, float]


@dataclass
class _StreetNetwork:
    """
    Segment attributes as plain arrays (indexed by row position) plus an index
    from endpoint coordinate to the segments ending there.

    The endpoint index replaces `gdf.geometry.touches(point)`: a point touches a
    LineString exactly when it equals one of its two endpoints and the line is
    not closed (a closed line has no boundary). Lookups are therefore exact and
    no candidates can get lost, unlike with bounding-box based spatial indexes.
    """
    labels: np.ndarray
    osm_ids: list
    names: np.ndarray
    maxspeed_classes: np.ndarray
    length_m: np.ndarray
    angle_start: np.ndarray
    angle_end: np.ndarray
    is_tempo30: np.ndarray
    start_keys: List[PointKey]
    end_keys: List[PointKey]
    # point -> [(row position, True if the point is the segment's start)]
    endpoints: Dict[PointKey, List[Tuple[int, bool]]]

    @staticmethod
    def from_prepared_gdf(gdf: gpd.GeoDataFrame) -> "_StreetNetwork":
        sx = shapely.get_x(gdf["start_pt"].values)
        sy = shapely.get_y(gdf["start_pt"].values)
        ex = shapely.get_x(gdf["end_pt"].values)
        ey = shapely.get_y(gdf["end_pt"].values)

        start_keys = list(zip(sx.tolist(), sy.tolist()))
        end_keys = list(zip(ex.tolist(), ey.tolist()))

        endpoints: Dict[PointKey, List[Tuple[int, bool]]] = defaultdict(list)
        for pos, (s, e) in enumerate(zip(start_keys, end_keys)):
            if s == e:
                continue  # closed line: touches() is never True for it
            endpoints[s].append((pos, True))
            endpoints[e].append((pos, False))

        conditional = gdf["conditional_speed"]
        is_tempo30 = (
            gdf["maxspeed_class"].isin(TEMPO_30_CLASSES) | (conditional == "30")
        ).to_numpy()

        names = gdf["name"].to_numpy() if "name" in gdf.columns else np.full(len(gdf), None)

        return _StreetNetwork(
            labels=gdf.index.to_numpy(),
            osm_ids=gdf["osm_id"].tolist(),  # plain Python values, as in the result list before
            names=names,
            maxspeed_classes=gdf["maxspeed_class"].to_numpy(),
            length_m=gdf["length_m"].to_numpy(),
            angle_start=gdf["angle_start"].to_numpy(),
            angle_end=gdf["angle_end"].to_numpy(),
            is_tempo30=is_tempo30,
            start_keys=start_keys,
            end_keys=end_keys,
            endpoints=dict(endpoints),
        )

    def touching(self, pos: int, point: PointKey) -> List[Tuple[int, bool]]:
        """Segments touching `point`, excluding segment `pos` itself (by index label, like before)."""
        own_label = self.labels[pos]
        return [
            (p, at_start)
            for p, at_start in self.endpoints.get(point, ())
            if self.labels[p] != own_label
        ]


class Tempo50GapPotential:

    # -----------------------------------------------------
    # Vorbereitung
    # -----------------------------------------------------
    @staticmethod
    def prepare_gdf(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        gdf = gdf.to_crs("EPSG:25832").copy()  # proper length calc

        gdf["length_m"] = gdf.geometry.length
        gdf = gdf.to_crs("EPSG:3857").copy() # proper angle calc

        geoms = gdf.geometry.values
        if len(geoms) and (shapely.get_num_coordinates(geoms) < 2).any():
            raise ValueError("LineString must have at least two points")

        first = shapely.get_point(geoms, 0)
        second = shapely.get_point(geoms, 1)
        last = shapely.get_point(geoms, -1)
        second_last = shapely.get_point(geoms, -2)

        gdf["start_pt"] = first
        gdf["end_pt"] = last

        # compass bearings (0° = North, clockwise), see calculate_segment_end_angles
        gdf["angle_start"] = np.degrees(np.arctan2(
            shapely.get_x(second) - shapely.get_x(first),
            shapely.get_y(second) - shapely.get_y(first),
        )) % 360
        gdf["angle_end"] = np.degrees(np.arctan2(
            shapely.get_x(second_last) - shapely.get_x(last),
            shapely.get_y(second_last) - shapely.get_y(last),
        )) % 360

        return gdf

    # -----------------------------------------------------
    # Winkelberechnung
    # -----------------------------------------------------
    @staticmethod
    def calculate_segment_end_angles(line) -> tuple[float, float]:
        """
        Returns compass bearings (0° = North, clockwise) for both ends of a LineString:
        - angle_start: from first point to second point
        - angle_end:   from last point to second-last point
        """

        coords = list(line.coords)

        if len(coords) < 2:
            raise ValueError("LineString must have at least two points")

        # --- start angle: first -> second
        x1, y1 = coords[0]
        x2, y2 = coords[1]

        dx_start = x2 - x1
        dy_start = y2 - y1
        angle_start = math.degrees(math.atan2(dx_start, dy_start)) % 360

        # --- end angle: last -> second-last
        xn, yn = coords[-1]
        xp, yp = coords[-2]

        dx_end = xp - xn
        dy_end = yp - yn
        angle_end = math.degrees(math.atan2(dx_end, dy_end)) % 360

        return angle_start, angle_end


    @staticmethod
    def axis_angle_diff(a1: float, a2: float) -> float:
        """
        Smallest difference between two compass bearings,
        ignoring opposite direction (i.e. 0° == 180°).
        """
        diff = abs(a1 - a2) % 360
        diff = min(diff, 360 - diff)
        return min(diff, abs(diff - 180))

    # -----------------------------------------------------
    # In beide Richtungen weiterfahren → Tempo 30
    # -----------------------------------------------------
    @staticmethod
    def check_if_straight_line_direction_for_both_ends_has_tempo_30(
        pos: int,
        net: _StreetNetwork,
        max_total_length: float = 500,
        min_total_length: float = 30
    ) -> bool:

        directions = {
            "Standard": (net.start_keys[pos], net.angle_start[pos]),
            "Reverse": (net.end_keys[pos], net.angle_end[pos]),
        }

        lengths = {}

        for dir, (used_point, base_angle) in directions.items():
            if Tempo50GapPotential.all_directions_tempo30(pos, used_point, net):
                lengths[dir] = 0.0
                continue

            ok, length = Tempo50GapPotential.follow_straight_chain(pos, used_point, base_angle, net)
            if not ok:
                return False

            lengths[dir] = length

        total_corridor_length = lengths["Standard"] + lengths["Reverse"] + net.length_m[pos]
        dbg(net.names[pos], f'{net.osm_ids[pos]} std length: {lengths["Standard"]}, reverse {lengths["Reverse"]}, seg {net.length_m[pos]}')

        return min_total_length <= total_corridor_length <= max_total_length


    @staticmethod
    def all_directions_tempo30(pos: int, point: PointKey, net: _StreetNetwork) -> bool:
        """
        If every connected segment at this point is Tempo-30, return True.
        """
        touching = net.touching(pos, point)
        if not touching:
            return False

        return all(net.is_tempo30[p] for p, _ in touching)


    @staticmethod
    def follow_straight_chain(start_pos: int, start_point: PointKey, start_angle: float,
                              net: _StreetNetwork, max_depth=10, angle_tol=30):

        current_pos = start_pos
        current_point = start_point
        current_angle = start_angle
        street_name = net.names[start_pos]

        visited = {net.osm_ids[start_pos]}
        depth = 0
        total_length = 0.0  # ⬅️ NUR fremde Segmente
        dbg(street_name, f"\n🔎Start to follow segment {net.osm_ids[start_pos]} ({net.labels[start_pos]})")

        while depth < max_depth:
            depth += 1

            candidates = net.touching(current_pos, current_point)

            if not candidates:
                dbg(street_name, "❌ No candidates")
                return False, total_length

            best_pos = None
            best_at_start = False
            best_diff = 999

            for cand_pos, at_start in candidates:
                cand_angle = net.angle_start[cand_pos] if at_start else net.angle_end[cand_pos]

                diff = Tempo50GapPotential.axis_angle_diff(current_angle, cand_angle)
                if diff < best_diff:
                    best_diff = diff
                    best_pos = cand_pos
                    best_at_start = at_start

            dbg(street_name,
                f"✅ Best candidate: osm_id={net.osm_ids[best_pos]}, "
                f"name={net.labels[best_pos]}, "
                f"angle_diff={best_diff:.1f}°, "
                f"class={net.maxspeed_classes[best_pos]}"
            )

            if net.osm_ids[best_pos] in visited:
                dbg(street_name, "⛔ Rejected: loop detected")
                return False, total_length

            if best_diff > angle_tol:
                dbg(street_name, "⛔ Rejected: angle to steep")
                return False, total_length

            # ➜ Erfolg: Tempo 30 erreicht
            if net.is_tempo30[best_pos]:
                dbg(street_name, "✅ Accepted: Found end candidate")
                return True, total_length

            visited.add(net.osm_ids[best_pos])
            total_length += net.length_m[best_pos]

            # weiterlaufen
            if best_at_start:
                current_point = net.end_keys[best_pos]
                current_angle = net.angle_end[best_pos]
            else:
                current_point = net.start_keys[best_pos]
                current_angle = net.angle_start[best_pos]

            current_pos = best_pos

        dbg(street_name, "⛔ Rejected: Reeched end of search")
        return False, total_length


    # -----------------------------------------------------
    # Hauptfunktion
    # -----------------------------------------------------
    @staticmethod
    def find_all_tempo_50_gaps(gdf: gpd.GeoDataFrame) -> PotentialCalculationResult:
        gdf = Tempo50GapPotential.prepare_gdf(gdf)
        net = _StreetNetwork.from_prepared_gdf(gdf)

        is_permanent_tempo50_or_60 = (
            (gdf["maxspeed_class"].isin({"50", "60"})) &
            (gdf["length_m"] < 500) &
            (gdf["conditional_speed"] != "30")
        ).to_numpy()
        candidate_positions = np.flatnonzero(is_permanent_tempo50_or_60)

        result = []

        for pos in tqdm(candidate_positions, desc="Checking segments"):
            if Tempo50GapPotential.check_if_straight_line_direction_for_both_ends_has_tempo_30(int(pos), net):
                dbg(net.names[pos], "Found landwehrst. segment with potential!")
                result.append(net.osm_ids[pos])

        return PotentialCalculationResult(street_ids = result)
