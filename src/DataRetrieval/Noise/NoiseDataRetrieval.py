"""
Retrieval of strategic noise map data (EU Environmental Noise Directive,
2002/49/EC) for a region.

There is no uniform nationwide download in Germany: every federal state or
agglomeration publishes its noise maps differently. Every source is therefore
described in its own file in ``config/non_osm_sources/noise/`` (see
``NoiseSourceStorage``), and regions reference these files by name.

One loader per source type fetches the raw data:

* ``wfs``        -> ``WfsNoiseLoader``        (contours or facade points)
* ``file``       -> ``FileNoiseLoader``       (contours or facade points)
* ``wms_raster`` -> ``WmsRasterNoiseLoader``  (classified raster)

This class picks the loader, normalises vector data (``VectorNormalization``),
caches downloads in ``noise_cache/``, clips everything to the region polygon
and merges the sources of each indicator into one ``NoiseLayer``.
"""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry.base import BaseGeometry

from DataRetrieval.Noise.FileNoiseLoader import FileNoiseLoader
from DataRetrieval.Noise.VectorNormalization import normalize, vector_kind
from DataRetrieval.Noise.WfsNoiseLoader import WfsNoiseLoader
from DataRetrieval.Noise.WmsRasterNoiseLoader import WmsRasterNoiseLoader
from Model.NoiseLayer import METRIC_CRS, POLYGON, RASTER, NoiseLayer
from Model.NoiseRaster import NoiseRaster
from Model.NoiseSourceConfig import NoiseSourceConfig
from Model.RegionDefinition import RegionDefinition


class NoiseDataRetrieval:
    def __init__(
        self,
        cache_dir: str | Path = "./noise_cache",
        timeout: int = 120,
        page_size: int = 10_000,
    ):
        self.cache_dir = Path(cache_dir)
        self.loaders = {
            "wfs": WfsNoiseLoader(timeout=timeout, page_size=page_size),
            "file": FileNoiseLoader(),
            "wms_raster": WmsRasterNoiseLoader(timeout=timeout),
        }

    def fetch_for_region(
        self,
        region: RegionDefinition,
        region_polygon: BaseGeometry,
        sources: Sequence[NoiseSourceConfig],
    ) -> dict[str, NoiseLayer]:
        """
        Noise data of ``sources`` per indicator inside ``region_polygon``
        (WGS84). Several sources of one indicator (e.g. major roads and
        agglomeration) are merged. ``region`` only names the cache files.
        """
        clip_area = gpd.GeoSeries([region_polygon], crs="EPSG:4326").to_crs(METRIC_CRS).iloc[0]
        vector_parts: dict[str, list[gpd.GeoDataFrame]] = {}
        rasters: dict[str, NoiseRaster] = {}
        attributions: dict[str, list[str]] = {}

        for source in sources:
            name = source.layer or source.path
            if source.attribution:
                attributions.setdefault(source.indicator, []).append(source.attribution)

            data = self.load(region, source, region_polygon)
            if isinstance(data, NoiseRaster):
                raster = data.clipped_to(clip_area)
                print(f"Noise {source.indicator}: {raster.cell_count:,} raster cells from {name}")
                previous = rasters.get(source.indicator)
                rasters[source.indicator] = raster if previous is None else previous.combined_with(raster)
            else:
                features = gpd.clip(data, clip_area).reset_index(drop=True)
                print(f"Noise {source.indicator}: {len(features):,} features from {name}")
                vector_parts.setdefault(source.indicator, []).append(features)

        layers = {}
        for indicator in dict.fromkeys([*vector_parts, *rasters]):
            attribution = "; ".join(dict.fromkeys(attributions.get(indicator, []))) or None
            if indicator in rasters and indicator in vector_parts:
                raise ValueError(
                    f"Noise sources for {indicator} mix rasters and vector data; use one kind per indicator"
                )
            if indicator in rasters:
                layers[indicator] = NoiseLayer(
                    indicator, kind=RASTER, attribution=attribution, raster=rasters[indicator]
                )
            else:
                layers[indicator] = self._merge_vectors(indicator, vector_parts[indicator], attribution)
        return layers

    def load(
        self,
        region: RegionDefinition,
        source: NoiseSourceConfig,
        region_polygon: BaseGeometry,
    ) -> gpd.GeoDataFrame | NoiseRaster:
        """
        Unclipped data of one source: normalised features (level_db,
        EPSG:25832) or a raster. Downloads are cached.
        """
        loader = self.loaders[source.type]
        suffix = ".npz" if loader.returns_raster else ".gpkg"
        cache_file = self.cache_dir / f"{region.key}_{source.indicator}_{self._source_hash(source)}{suffix}"
        if loader.cached and cache_file.exists():
            print(f"Using cached noise data {cache_file.name}")
            return self._read_raster(cache_file) if loader.returns_raster else gpd.read_file(cache_file)

        data = loader.load(source, region_polygon)
        if not loader.returns_raster:
            data = normalize(data, source)
        if loader.cached:
            self._write_cache(cache_file, data)
        return data

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _merge_vectors(indicator: str, parts: list[gpd.GeoDataFrame], attribution: str | None) -> NoiseLayer:
        kinds = {vector_kind(features) for features in parts if not features.empty}
        if len(kinds) > 1:
            raise ValueError(
                f"Noise sources for {indicator} mix polygons and points; use one kind per indicator"
            )
        features = pd.concat(parts, ignore_index=True)
        return NoiseLayer(
            indicator=indicator,
            features=gpd.GeoDataFrame(features, geometry="geometry", crs=METRIC_CRS),
            kind=kinds.pop() if kinds else POLYGON,
            attribution=attribution,
        )

    def _write_cache(self, cache_file: Path, data: gpd.GeoDataFrame | NoiseRaster) -> None:
        if isinstance(data, NoiseRaster):
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(
                cache_file, levels=data.levels, x0=data.x0, y0=data.y0, resolution_m=data.resolution_m,
            )
        elif not data.empty:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            data.to_file(cache_file, driver="GPKG")

    @staticmethod
    def _read_raster(cache_file: Path) -> NoiseRaster:
        with np.load(cache_file) as cached:
            return NoiseRaster(
                cached["levels"], float(cached["x0"]), float(cached["y0"]), float(cached["resolution_m"]),
            )

    @staticmethod
    def _source_hash(source: NoiseSourceConfig) -> str:
        identity = json.dumps(
            [source.url, source.layer, source.value_field, source.cql_filter,
             source.crs, list(source.value_map), list(source.color_map), source.resolution_m],
        )
        return hashlib.sha1(identity.encode("utf-8")).hexdigest()[:8]
