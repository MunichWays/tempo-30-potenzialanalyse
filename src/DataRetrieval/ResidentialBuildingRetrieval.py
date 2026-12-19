"""
Outlines of (probably) residential buildings from OpenStreetMap.

They are needed to read area-based noise maps (contour polygons, rasters) at
the building facades instead of on the carriageway. Many buildings in OSM are
only tagged ``building=yes``; they are included, because excluding them would
drop most residential buildings. Buildings that are clearly not lived in
(garages, sheds, industry, ...) and very small outlines are left out.
"""

import math

import geopandas as gpd
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry

from DataRetrieval.OSMDataCache import OSMDataCache
from DataRetrieval.OverpassQueryCreation import OverpassQueryCreation
from DataRetrieval.RegionBoundaryRetrieval import RegionBoundaryRetrieval
from Model.RegionDefinition import RegionDefinition

METRIC_CRS = "EPSG:25832"

# building=* values that are (or may be) lived in, plus sensitive uses
RESIDENTIAL_BUILDING_VALUES = (
    "yes", "residential", "apartments", "house", "detached", "semidetached_house",
    "terrace", "dormitory", "bungalow", "farm", "static_caravan", "houseboat",
    "school", "kindergarten", "hospital", "nursing_home",
)

# Smaller outlines are garages, sheds and the like even when tagged building=yes
MIN_AREA_M2 = 40.0

# Regions up to this size (degrees) are queried at once, larger ones in tiles
MAX_SINGLE_QUERY_DEG = 0.2
TILE_DEG = 0.08


class ResidentialBuildingRetrieval:
    DATATYPE = "residential_buildings"

    def __init__(self, timeout: int = 600):
        self.timeout = timeout
        self.datacache = OSMDataCache(datatype=self.DATATYPE)

    def fetch(
        self,
        region_definition: RegionDefinition,
        region_polygon: BaseGeometry | None = None,
    ) -> gpd.GeoDataFrame:
        """
        Building outlines (EPSG:4326) with columns osm_id and building. Large
        regions are queried in tiles (one query for a whole city is too heavy
        for the public Overpass servers); then ``region_polygon`` (WGS84) is
        needed to keep only the buildings of the region.
        """
        data = self.datacache.load_file_from_cache(region_definition)
        if data is not None:
            print("Using cached data for residential buildings")
        else:
            data = self._query(region_definition, region_polygon)
            self.datacache.store_data(data=data, region_definition=region_definition)
            self.datacache.clear_tiles(region_definition)

        buildings = self.parse(data)
        if region_polygon is not None and not buildings.empty:
            buildings = buildings[buildings.intersects(region_polygon)].reset_index(drop=True)
        print(f"Residential buildings: {len(buildings):,}")
        return buildings

    def _query(self, region_definition: RegionDefinition, region_polygon: BaseGeometry | None) -> dict:
        overpass = RegionBoundaryRetrieval(timeout=self.timeout)
        tiles = self.tiles(region_polygon) if region_polygon is not None else []
        if len(tiles) <= 1:
            print("Querying Overpass API for residential buildings ...")
            return overpass._fetch_raw(self.build_query(region_definition))

        # Every tile is cached on its own as soon as it arrived; a failing tile
        # does not stop the others. Only complete data is used: a missing tile
        # would make its streets look as if no loud building stood there.
        elements = {}
        failed = []
        for number, tile in enumerate(tiles, start=1):
            data = self.datacache.load_tile(region_definition, tile)
            if data is None:
                print(f"Querying Overpass API for residential buildings, tile {number}/{len(tiles)} ...")
                bbox_region = RegionDefinition(key="tile", display_name="tile", bbox=tile)
                try:
                    data = overpass._fetch_raw(self.build_query(bbox_region))
                except RuntimeError as exc:
                    print(f"WARNING: tile {number}/{len(tiles)} failed: {exc}")
                    failed.append(number)
                    continue
                self.datacache.store_tile(data, region_definition, tile)
            for element in data.get("elements", []):
                elements[(element["type"], element["id"])] = element
        if failed:
            raise RuntimeError(
                f"{len(failed)} of {len(tiles)} tiles failed ({failed}); the others are cached, "
                "the next run only queries the missing ones"
            )
        return {"elements": list(elements.values())}

    @staticmethod
    def tiles(region_polygon: BaseGeometry) -> list[tuple[float, float, float, float]]:
        """(south, west, north, east) tiles of at most TILE_DEG covering the region, or [] if it is small."""
        west, south, east, north = region_polygon.bounds
        if max(east - west, north - south) <= MAX_SINGLE_QUERY_DEG:
            return []
        columns = math.ceil((east - west) / TILE_DEG)
        rows = math.ceil((north - south) / TILE_DEG)
        width, height = (east - west) / columns, (north - south) / rows
        tiles = []
        for row in range(rows):
            for col in range(columns):
                tile = box(west + col * width, south + row * height,
                           west + (col + 1) * width, south + (row + 1) * height)
                if tile.intersects(region_polygon):
                    minx, miny, maxx, maxy = tile.bounds
                    tiles.append((round(miny, 6), round(minx, 6), round(maxy, 6), round(maxx, 6)))
        return tiles

    def build_query(self, region_definition: RegionDefinition) -> str:
        values = "|".join(RESIDENTIAL_BUILDING_VALUES)
        return OverpassQueryCreation.build_query(
            self,
            region_definition,
            filters=(
                f'way["building"~"^({values})$"]{{region}};\n'
                f'rel["building"~"^({values})$"]["type"="multipolygon"]{{region}};'
            ),
            output="out tags geom;",
        )

    @staticmethod
    def parse(data: dict) -> gpd.GeoDataFrame:
        records = []
        for element in data.get("elements", []):
            tags = element.get("tags", {})
            if element["type"] == "way":
                geometry = element.get("geometry") or []
                if len(geometry) < 4:
                    continue
                polygon = Polygon([(point["lon"], point["lat"]) for point in geometry])
            elif element["type"] == "relation":
                try:
                    polygon = RegionBoundaryRetrieval.polygon_from_relation({"elements": [element]})
                except ValueError:
                    continue
            else:
                continue
            records.append({"osm_id": element["id"], "building": tags.get("building"), "geometry": polygon})

        buildings = gpd.GeoDataFrame(records, columns=["osm_id", "building", "geometry"], crs="EPSG:4326")
        if buildings.empty:
            return buildings

        buildings["geometry"] = buildings.geometry.make_valid()
        area = buildings.to_crs(METRIC_CRS).area
        return buildings[area >= MIN_AREA_M2].reset_index(drop=True)
