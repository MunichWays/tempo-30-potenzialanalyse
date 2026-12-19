# external_data

Manually obtained raw data that the pipeline reads, e.g. noise maps that are
not available as an online service. Configuration lives in `config/`; this
folder only holds the data files.

The structure mirrors `config/non_osm_sources/`: one subfolder per data type
and source, named like its definition file.

```
config/non_osm_sources/noise/lfu_bayern_<name>.yaml   # type: file, path: external_data/noise/lfu_bayern_<name>/lden.gpkg
external_data/noise/lfu_bayern_<name>/
  lden.gpkg
  lnight.gpkg
  LICENSE.md        # source, date of delivery, terms of use
```

Notes:

- Paths in the definition files are relative to the repository root.
- Prefer GeoPackage (one file) over Shapefile and keep only the columns that
  are needed (geometry and level).
- GitHub rejects files over 100 MB.
- Only commit data whose licence allows publishing it. Otherwise add the
  source's folder to `.gitignore`; the weekly GitHub workflows then cannot
  use that source.
