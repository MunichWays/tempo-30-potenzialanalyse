# external_data

Manually obtained raw data that the pipeline reads, e.g. noise maps that are
not available as an online service. Configuration lives in `config/`; this
folder only holds the data files.

The structure mirrors `config/non_osm_sources/`: one subfolder per data type
and source.

```
config/non_osm_sources/noise/lfu_bayern_ballungsraeume_2022.yaml
    type: geotiff, path: external_data/noise/lfu_bayern/2022/laerm_agg_road_lden2022.tif
external_data/noise/lfu_bayern/
  2022/laerm_agg_road_lden2022.tif
  2022/laerm_agg_road_ln2022.tif
  2017/...          # older mapping round, not used
```

Notes:

- Paths in the definition files are relative to the repository root.
- Prefer GeoPackage (one file) over Shapefile and keep only the columns that
  are needed (geometry and level).
- GitHub rejects files over 100 MB.
- Everything here except this README is git-ignored: the files stay local
  (licence, size). The weekly GitHub workflows therefore never see them; a
  region whose noise source is a missing file runs without the noise
  criterion (with a warning).
- Supported file types: `file` (contours or facade points, any format
  GeoPandas reads) and `geotiff` (one float band with the level in dB(A),
  EPSG:25832).
