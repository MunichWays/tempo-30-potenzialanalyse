# CityStorage.py
from pathlib import Path

import yaml

from NoiseSourceStorage import NoiseSourceStorage
from Model.NoiseSourceConfig import NOISE_INDICATORS
from Model.NoiseThresholds import DEFAULT_NOISE_THRESHOLDS, NoiseThresholds
from Model.RegionDefinition import RegionDefinition

REGIONS_DIR = Path(__file__).resolve().parent.parent / "config" / "regions"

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
            noise_sources=RegionStorage._parse_noise_sources(key, data.get("noise")),
            noise_thresholds=RegionStorage._parse_noise_thresholds(key, data.get("noise_thresholds")),
        )

    @staticmethod
    def _parse_noise_thresholds(key: str, data: object) -> NoiseThresholds:
        """
        ``noise_thresholds:`` with ``base`` (loud, justifies potential) and an
        optional ``priority`` level, each with a value per indicator::

            noise_thresholds:
              base: {lden: 64, lnight: 54}
              priority: {lden: 67, lnight: 57}

        Without it the default levels apply and there is no priority level.
        """
        if data is None:
            return DEFAULT_NOISE_THRESHOLDS
        if not isinstance(data, dict) or not set(data) <= {"base", "priority"}:
            raise ValueError(f"'noise_thresholds' für '{key}' darf nur 'base' und 'priority' enthalten.")

        def levels(name: str) -> tuple[tuple[str, float], ...]:
            values = data[name]
            if (
                not isinstance(values, dict)
                or set(values) != set(NOISE_INDICATORS)
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values.values())
            ):
                raise ValueError(
                    f"'noise_thresholds.{name}' für '{key}' braucht einen Pegel in dB(A) "
                    f"für {' und '.join(NOISE_INDICATORS)}."
                )
            return tuple((indicator, float(values[indicator])) for indicator in NOISE_INDICATORS)

        base = levels("base") if "base" in data else DEFAULT_NOISE_THRESHOLDS.base
        priority = levels("priority") if "priority" in data else None
        if priority is not None and any(p < b for (_, p), (_, b) in zip(priority, base)):
            raise ValueError(f"'noise_thresholds.priority' für '{key}' darf nicht unter 'base' liegen.")
        return NoiseThresholds(base=base, priority=priority)

    @staticmethod
    def _parse_noise_sources(key: str, noise_data: object) -> tuple[str, ...]:
        """``noise:`` names one source definition or a list of them (config/non_osm_sources/noise/)."""
        if noise_data is None:
            return ()
        names = [noise_data] if isinstance(noise_data, str) else noise_data
        if not isinstance(names, list) or not all(isinstance(name, str) and name.strip() for name in names):
            raise ValueError(f"'noise' für '{key}' muss der Name einer Lärmquelle oder eine Liste davon sein.")

        names = tuple(name.strip() for name in names)
        for name in names:
            if not NoiseSourceStorage.exists(name):
                raise ValueError(
                    f"Unbekannte Lärmquelle '{name}' für '{key}'. "
                    f"Verfügbar: {', '.join(NoiseSourceStorage.available())}"
                )
        return names
