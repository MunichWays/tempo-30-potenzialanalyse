from dataclasses import dataclass, fields


NOISE_INDICATORS = ("lden", "lnight")
NOISE_SOURCE_TYPES = ("wfs", "file", "wms_raster")


@dataclass(frozen=True)
class NoiseSourceConfig:
    """
    One source of strategic noise map data (EU Environmental Noise Directive)
    for one indicator. Supported are noise contour polygons (isophone bands)
    and facade level points from a WFS or a local file, and classified noise
    rasters rendered by a WMS (decoded via the legend colours).

    Defined in ``config/non_osm_sources/noise/<name>.yaml`` (see
    ``NoiseSourceStorage``); regions only reference the file name.
    """
    indicator: str                      # "lden" | "lnight"
    type: str                           # "wfs" | "file" | "wms_raster"
    value_field: str | None = None      # wfs/file: attribute holding the level / band
    url: str | None = None              # wfs/wms_raster: service endpoint
    layer: str | None = None            # wfs: feature type name, wms_raster: layer name
    path: str | None = None             # file: path, relative to the repository root
    crs: str = "EPSG:25832"             # wfs/file: CRS of the source (requested via SRSNAME for WFS)
    cql_filter: str | None = None       # wfs: server side filter (GeoServer CQL_FILTER)
    geometry_field: str | None = None   # wfs: geometry attribute, enables PROPERTYNAME and CQL BBOX
    value_map: tuple[tuple[str, float], ...] = ()  # wfs/file: class code -> lower bound in dB
    color_map: tuple[tuple[str, float], ...] = ()  # wms_raster: "#rrggbb" -> lower bound in dB
    resolution_m: float = 10.0          # wms_raster: pixel size of the requested images
    attribution: str | None = None


# Settings a source file may give, shared or per indicator
CONFIG_FIELDS = tuple(field.name for field in fields(NoiseSourceConfig) if field.name != "indicator")
