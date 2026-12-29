"""Writes artificial noise maps as GeoTIFF, in the format of the files of the LfU."""

from pathlib import Path

import numpy as np
from PIL import Image
from PIL.TiffImagePlugin import ImageFileDirectory_v2

NODATA = -9999.0


def write_geotiff(path: Path, levels: np.ndarray, west: float, north: float, resolution: float = 10.0,
                  epsg: int = 25832, pixel_is_point: bool = False) -> None:
    """Float GeoTIFF with the georeference tags GDAL / ArcGIS write; NaN becomes the no-data value."""
    tags = ImageFileDirectory_v2()
    tags[33550] = (resolution, resolution, 0.0)
    tags.tagtype[33550] = 12                         # DOUBLE
    tags[33922] = (0.0, 0.0, 0.0, west, north, 0.0)
    tags.tagtype[33922] = 12
    tags[34735] = (1, 1, 0, 2, 1025, 0, 1, 2 if pixel_is_point else 1, 3072, 0, 1, epsg)
    tags.tagtype[34735] = 3                          # SHORT
    tags[42113] = str(int(NODATA))
    tags.tagtype[42113] = 2                          # ASCII
    data = np.where(np.isnan(levels), NODATA, levels).astype(np.float32)
    Image.fromarray(data, mode="F").save(path, tiffinfo=tags)
