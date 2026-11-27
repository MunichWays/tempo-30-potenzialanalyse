from dataclasses import dataclass


NOISE_INDICATORS = ("lden", "lnight")
NOISE_SOURCE_TYPES = ("wfs", "file")


@dataclass(frozen=True)
class NoiseSourceConfig:
    """
    One source of strategic noise map data (EU Environmental Noise Directive)
    for a region. Supported are noise contour polygons (isophone bands) and
    facade level points, either from a WFS or from a local file.
    """
    indicator: str                      # "lden" | "lnight"
    type: str                           # "wfs" | "file"
    value_field: str                    # attribute holding the level / band
    url: str | None = None              # wfs: service endpoint
    layer: str | None = None            # wfs: feature type name
    path: str | None = None             # file: path, relative to the repository root
    crs: str = "EPSG:25832"             # CRS of the source (requested via SRSNAME for WFS)
    cql_filter: str | None = None       # wfs: server side filter (GeoServer CQL_FILTER)
    geometry_field: str | None = None   # wfs: geometry attribute, enables PROPERTYNAME and CQL BBOX
    value_map: tuple[tuple[str, float], ...] = ()  # class code -> lower bound in dB
    attribution: str | None = None


@dataclass(frozen=True)
class RegionDefinition:
    key: str
    display_name: str
    osm_relation_id: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    noise: tuple[NoiseSourceConfig, ...] = ()
