# CityStorage.py
from pathlib import Path

import yaml

from RegionDefinition import (
    NOISE_INDICATORS,
    NOISE_SOURCE_TYPES,
    NoiseSourceConfig,
    RegionDefinition,
)

REGIONS_DIR = Path(__file__).resolve().parent.parent / "data" / "regions"

class RegionStorage:
    @classmethod
    def get(cls, name: str) -> RegionDefinition:
        key = name.strip().lower()
        path = REGIONS_DIR / f"{key}.yaml"

        if not path.is_file():
            options = sorted(file.stem for file in REGIONS_DIR.glob("*.yaml"))
            raise ValueError(
                f"Unbekannte Region '{name}'. Verfügbar: {', '.join(options)}"
            )

        with path.open(encoding="utf-8") as file:
            data = yaml.safe_load(file)

        return cls._parse(key, data)

    @staticmethod
    def _parse(key: str, data: object) -> RegionDefinition:
        if not isinstance(data, dict):
            raise ValueError(f"Die YAML-Konfiguration für '{key}' muss ein Objekt sein.")

        display_name = data.get("display_name")
        if not isinstance(display_name, str) or not display_name.strip():
            raise ValueError(f"'{key}' benötigt einen display_name.")

        relation_id = data.get("osm_relation_id")
        if relation_id is not None:
            if not isinstance(relation_id, int) or isinstance(relation_id, bool) or relation_id <= 0:
                raise ValueError(f"Ungültige osm_relation_id für '{key}'.")

        bbox_data = data.get("bbox")
        bbox = None

        if bbox_data is not None:
            if (
                not isinstance(bbox_data, list)
                or len(bbox_data) != 4
                or not all(
                    isinstance(value, (int, float)) and not isinstance(value, bool)
                    for value in bbox_data
                )
            ):
                raise ValueError(
                    f"bbox für '{key}' muss vier Zahlen enthalten: "
                    "[south, west, north, east]."
                )

            south, west, north, east = map(float, bbox_data)

            if not (-90 <= south < north <= 90):
                raise ValueError(f"Ungültige Süd-/Nordwerte in der bbox für '{key}'.")
            if not (-180 <= west < east <= 180):
                raise ValueError(f"Ungültige West-/Ostwerte in der bbox für '{key}'.")

            bbox = (south, west, north, east)

        return RegionDefinition(
            key=key,
            display_name=display_name.strip(),
            osm_relation_id=relation_id,
            bbox=bbox,
            noise=RegionStorage._parse_noise(key, data.get("noise")),
        )

    @staticmethod
    def _parse_noise(key: str, noise_data: object) -> tuple[NoiseSourceConfig, ...]:
        if noise_data is None:
            return ()
        if not isinstance(noise_data, list):
            raise ValueError(f"'noise' für '{key}' muss eine Liste von Quellen sein.")

        sources = []
        for index, entry in enumerate(noise_data):
            where = f"noise[{index}] für '{key}'"
            if not isinstance(entry, dict):
                raise ValueError(f"{where} muss ein Objekt sein.")

            def text(name: str, required: bool = False) -> str | None:
                value = entry.get(name)
                if value is None and not required:
                    return None
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"{where}: '{name}' muss ein nicht-leerer Text sein.")
                return value.strip()

            indicator = text("indicator", required=True).lower()
            if indicator not in NOISE_INDICATORS:
                raise ValueError(f"{where}: indicator muss einer von {NOISE_INDICATORS} sein.")

            source_type = text("type", required=True).lower()
            if source_type not in NOISE_SOURCE_TYPES:
                raise ValueError(f"{where}: type muss einer von {NOISE_SOURCE_TYPES} sein.")

            url, layer, path = text("url"), text("layer"), text("path")
            if source_type == "wfs" and (url is None or layer is None):
                raise ValueError(f"{where}: eine WFS-Quelle benötigt 'url' und 'layer'.")
            if source_type == "file" and path is None:
                raise ValueError(f"{where}: eine Datei-Quelle benötigt 'path'.")

            value_map_data = entry.get("value_map") or {}
            if not isinstance(value_map_data, dict) or not all(
                isinstance(level, (int, float)) and not isinstance(level, bool)
                for level in value_map_data.values()
            ):
                raise ValueError(f"{where}: value_map muss Klassen auf dB-Werte abbilden.")

            sources.append(NoiseSourceConfig(
                indicator=indicator,
                type=source_type,
                value_field=text("value_field", required=True),
                url=url,
                layer=layer,
                path=path,
                crs=text("crs") or "EPSG:25832",
                cql_filter=text("cql_filter"),
                geometry_field=text("geometry_field"),
                value_map=tuple((str(code), float(level)) for code, level in value_map_data.items()),
                attribution=text("attribution"),
            ))
        return tuple(sources)
