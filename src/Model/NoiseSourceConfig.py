from dataclasses import dataclass, fields


NOISE_INDICATORS = ("lden", "lnight")
NOISE_SOURCE_TYPES = ("wfs", "file", "geotiff")
# Types that read a local file (``path``)
LOCAL_FILE_TYPES = ("file", "geotiff")


@dataclass(frozen=True)
class NoiseSourceConfig:
    """
    One source of strategic noise map data (EU Environmental Noise Directive)
    for one indicator. Supported are noise contour polygons (isophone bands)
    and facade level points from a WFS or a local file, and noise rasters
    from a local GeoTIFF.

    Defined in ``config/non_osm_sources/noise/<name>.yaml`` (see
    ``NoiseSourceStorage``); regions only reference the file name.
    """
    indicator: str                      # "lden" | "lnight"
    type: str                           # "wfs" | "file" | "geotiff"
    value_field: str | None = None      # wfs/file: attribute holding the level / band
    url: str | None = None              # wfs: service endpoint
    layer: str | None = None            # wfs: feature type name
    path: str | None = None             # file/geotiff: path, relative to the repository root
    crs: str = "EPSG:25832"             # wfs/file: CRS of the source (requested via SRSNAME for WFS)
    cql_filter: str | None = None       # wfs: server side filter (GeoServer CQL_FILTER)
    geometry_field: str | None = None   # wfs: geometry attribute, enables PROPERTYNAME and CQL BBOX
    value_map: tuple[tuple[str, float], ...] = ()  # wfs/file: class code -> lower bound in dB
    attribution: str | None = None


# Settings a source file may give, shared or per indicator
CONFIG_FIELDS = tuple(field.name for field in fields(NoiseSourceConfig) if field.name != "indicator")
