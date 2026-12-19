"""
Noise source definitions in ``config/non_osm_sources/noise/<name>.yaml``.

A region only references a source by its file name (``noise:`` in the region
YAML). One file describes one data source: settings shared by all indicators
at the top, and under ``indicators`` what differs per indicator::

    name: LfU Bayern – Lärmkarten Ballungsräume, Straße 2022
    type: wms_raster
    url: https://www.lfu.bayern.de/gdi/wms/laerm/ballungsraeume
    attribution: "..."
    indicators:
      lden:
        layer: aggroadlden2022
        color_map: {"#e2f2bf": 55, ...}
      lnight:
        layer: aggroadln2022
        color_map: {"#b8d6d1": 50, ...}

The settings are the fields of ``NoiseSourceConfig``; each indicator becomes
one ``NoiseSourceConfig``.
"""

import re
from pathlib import Path

import yaml

from Model.NoiseSourceConfig import CONFIG_FIELDS, NOISE_INDICATORS, NOISE_SOURCE_TYPES, NoiseSourceConfig
from Model.RegionDefinition import RegionDefinition

NOISE_SOURCES_DIR = Path(__file__).resolve().parent.parent / "config" / "non_osm_sources" / "noise"

DESCRIPTIVE_KEYS = ("name", "description")


class NoiseSourceStorage:
    directory: Path = NOISE_SOURCES_DIR

    @classmethod
    def available(cls) -> list[str]:
        return sorted(file.stem for file in cls.directory.glob("*.yaml"))

    @classmethod
    def exists(cls, name: str) -> bool:
        return (cls.directory / f"{name}.yaml").is_file()

    @classmethod
    def get(cls, name: str) -> tuple[NoiseSourceConfig, ...]:
        path = cls.directory / f"{name}.yaml"
        if not path.is_file():
            raise ValueError(
                f"Unbekannte Lärmquelle '{name}'. Verfügbar: {', '.join(cls.available())}"
            )
        with path.open(encoding="utf-8") as file:
            return cls.parse(name, yaml.safe_load(file))

    @classmethod
    def for_region(cls, region: RegionDefinition) -> tuple[NoiseSourceConfig, ...]:
        """All noise source configs the region references, in order."""
        return tuple(config for name in region.noise_sources for config in cls.get(name))

    # ------------------------------------------------------------------
    # Parsing
    # ------------------------------------------------------------------
    @staticmethod
    def parse(name: str, data: object) -> tuple[NoiseSourceConfig, ...]:
        if not isinstance(data, dict):
            raise ValueError(f"Die Lärmquelle '{name}' muss ein Objekt sein.")

        unknown = set(data) - set(CONFIG_FIELDS) - set(DESCRIPTIVE_KEYS) - {"indicators"}
        if unknown:
            raise ValueError(f"Lärmquelle '{name}': unbekannte Angaben {sorted(unknown)}.")
        shared = {key: value for key, value in data.items() if key in CONFIG_FIELDS}

        indicators = data.get("indicators")
        if not isinstance(indicators, dict) or not indicators:
            raise ValueError(f"Lärmquelle '{name}' benötigt 'indicators' mit mindestens einem Indikator.")

        configs = []
        for indicator, own in indicators.items():
            indicator = str(indicator).strip().lower()
            where = f"Lärmquelle '{name}', {indicator}"
            if indicator not in NOISE_INDICATORS:
                raise ValueError(f"{where}: Indikator muss einer von {NOISE_INDICATORS} sein.")
            own = own or {}
            if not isinstance(own, dict):
                raise ValueError(f"{where}: die Angaben müssen ein Objekt sein.")
            unknown = set(own) - set(CONFIG_FIELDS)
            if unknown:
                raise ValueError(f"{where}: unbekannte Angaben {sorted(unknown)}.")
            configs.append(NoiseSourceStorage._config(where, indicator, {**shared, **own}))
        return tuple(configs)

    @staticmethod
    def _config(where: str, indicator: str, entry: dict) -> NoiseSourceConfig:
        def text(key: str, required: bool = False) -> str | None:
            value = entry.get(key)
            if value is None and not required:
                return None
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{where}: '{key}' muss ein nicht-leerer Text sein.")
            return value.strip()

        source_type = text("type", required=True).lower()
        if source_type not in NOISE_SOURCE_TYPES:
            raise ValueError(f"{where}: type muss einer von {NOISE_SOURCE_TYPES} sein.")

        url, layer, path = text("url"), text("layer"), text("path")
        if source_type in ("wfs", "wms_raster") and (url is None or layer is None):
            raise ValueError(f"{where}: eine {source_type}-Quelle benötigt 'url' und 'layer'.")
        if source_type == "file" and path is None:
            raise ValueError(f"{where}: eine Datei-Quelle benötigt 'path'.")

        def level_map(key: str) -> dict:
            data = entry.get(key) or {}
            if not isinstance(data, dict) or not all(
                isinstance(level, (int, float)) and not isinstance(level, bool)
                for level in data.values()
            ):
                raise ValueError(f"{where}: {key} muss Klassen auf dB-Werte abbilden.")
            return data

        value_map = level_map("value_map")
        color_map = level_map("color_map")
        if source_type == "wms_raster":
            if not color_map:
                raise ValueError(f"{where}: eine wms_raster-Quelle benötigt 'color_map'.")
            if not all(re.fullmatch(r"#[0-9a-fA-F]{6}", str(color)) for color in color_map):
                raise ValueError(f"{where}: color_map-Schlüssel müssen Farben wie '#e2f2bf' sein.")
            value_field = None
        else:
            value_field = text("value_field", required=True)

        resolution = entry.get("resolution_m", 10.0)
        if not isinstance(resolution, (int, float)) or isinstance(resolution, bool) or resolution <= 0:
            raise ValueError(f"{where}: resolution_m muss eine positive Zahl sein.")

        return NoiseSourceConfig(
            indicator=indicator,
            type=source_type,
            value_field=value_field,
            url=url,
            layer=layer,
            path=path,
            crs=text("crs") or "EPSG:25832",
            cql_filter=text("cql_filter"),
            geometry_field=text("geometry_field"),
            value_map=tuple((str(code), float(level)) for code, level in value_map.items()),
            color_map=tuple((str(color).lower(), float(level)) for color, level in color_map.items()),
            resolution_m=float(resolution),
            attribution=text("attribution"),
        )
