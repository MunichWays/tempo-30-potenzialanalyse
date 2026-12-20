
import geopandas as gpd
import pandas as pd
import json

from pathlib import Path

from DataOutput.PlaygroundConsolidation import PlaygroundConsolidation
from DataRetrieval.CrashDataRetrieval import SOURCE_ATTRIBUTION
from Model.NoiseLayer import POLYGON, NoiseLayer
from Model.NoiseThresholds import DEFAULT_NOISE_THRESHOLDS, NoiseThresholds
from PotentialCalculation.NoisePotential import NoisePotential

class GeoJsonCreator:
    def create_geojson_layer_files(
        folder_name,
        streets_with_potential: gpd.GeoDataFrame,
        streets_w_limit_gdf,
        zebra_gdf,
        building_data,
        output_root: Path = Path("./GEOJSON_EXPORT"),
        crash_data: dict[int, gpd.GeoDataFrame] | None = None,
        noise_data: dict[str, NoiseLayer] | None = None,
        building_noise: gpd.GeoDataFrame | None = None,
        noise_thresholds: NoiseThresholds = DEFAULT_NOISE_THRESHOLDS
    ):
        export_dir = Path(output_root) / folder_name
        export_dir.mkdir(parents=True, exist_ok=True)
         # --- Streets with potential only

        # Add visualization category
        streets_with_potential
        export_data_dict = {}

        export_data_dict["zebra"] = zebra_gdf.copy()
        export_data_dict["potential_streets"] = streets_with_potential.copy()
        export_data_dict["streets_and_limit"] = streets_w_limit_gdf.copy()

        for key, data in building_data.items():
            export_data_dict[key] = data.copy()

        # One layer per year: keeps the layers small and comparable with the
        # yearly Unfallatlas files. Coordinates are in the geometry, linear
        # referencing is not needed for the map.
        for year, crashes in (crash_data or {}).items():
            export_data_dict[f"crashes_{year}"] = crashes.drop(
                columns=["LINREFX", "LINREFY", "XGCSWGS84", "YGCSWGS84"],
                errors="ignore"
            )

        # Noise contour bands per indicator. Facade level points are not
        # exported (hundreds of thousands of points); their result is part of
        # the street layers (noise_* columns).
        noise_attribution = {}
        for indicator, layer in (noise_data or {}).items():
            if layer.kind == POLYGON:
                export_data_dict[f"noise_{indicator}"] = layer.features[["level_db", "geometry"]].copy()
                noise_attribution[f"noise_{indicator}"] = layer.attribution

        # Every residential building above a noise threshold that is assigned
        # to a segment, marked like the other potential sources, with the
        # street it is loud from (noise_street) and its address (street,
        # housenumber, as for the other buildings). noise_category combines
        # potential and priority (noise_priority, if the region has a priority
        # threshold) for styling. Only these are exported, not all residential
        # buildings.
        if building_noise is not None:
            loud_buildings = building_noise[NoisePotential.loud(building_noise, noise_thresholds)]
            if not loud_buildings.empty:
                levels = [c for c in loud_buildings.columns if c.startswith("noise_") and c.endswith("_db")]
                export_data_dict["noise_buildings"] = gpd.GeoDataFrame(
                    loud_buildings[[
                        "osm_id", *levels, "noise_street", "potential_candidate",
                        *[c for c in ("noise_priority", "noise_category") if c in loud_buildings.columns],
                        "street", "housenumber",
                    ]].round({c: 1 for c in levels}),
                    geometry=loud_buildings.geometry,
                    crs=loud_buildings.crs,
                )
                attributions = [layer.attribution for layer in (noise_data or {}).values() if layer.attribution]
                noise_attribution["noise_buildings"] = "; ".join(dict.fromkeys(attributions)) or None

        export_data_dict["potential_streets"]["feature_type"] = \
            export_data_dict["potential_streets"]["feature_type"].map({
                "T30_Potenzial_Zebrastreifen": "Potenzial durch Zebrastreifen",
                "T30_Potenzial_Schule": "Potenzial durch Bildungseinrichtung",
                "T30_Potenzial_Luecke": "Potenzial durch Lückenschluss",
                "T30_Potenzial_Krankenhaus": "Potenzial durch Krankenhaus",
                "T30_Potenzial_Altenheim": "Potenzial durch Seniorenwohnheim",
                "T30_Potenzial_Spielplatz": "Potenzial durch Spielplatz",
                "T30_Potenzial_Behinderteneinrichtung": "Potenzial durch Behinderteneinrichtung",
                "T30_Potenzial_Laerm": "Potenzial durch Lärmbelastung",
                "T30_Potenzial_Multifaktor" : "Potenzial durch mehrere Faktoren"
            })

        # Bundle speed limits
        mapping = {
            "10": "T30-",
            "20": "T30-",
            "30": "T30-",
            "50": "T50+",
            "60": "T50+"
        }

        export_data_dict["streets_and_limit"]["maxspeed_class"] =  export_data_dict["streets_and_limit"]["maxspeed_class"].replace(mapping)

        # Override when conditional speed is 30
        export_data_dict["streets_and_limit"].loc[export_data_dict["streets_and_limit"]["conditional_speed"] == "30", "maxspeed_class"] = "Conditional-T30"
        
        # Convert to WGS84
        for entry in export_data_dict.keys():
            export_data_dict[entry] = export_data_dict[entry].to_crs("EPSG:4326")

        # Reduce unnecessary columns
        noise_columns = [
            column for column in streets_w_limit_gdf.columns if column.startswith("noise_")
        ]
        export_data_dict["potential_streets"] = export_data_dict["potential_streets"][[
            "osm_id",
            "name",
            "maxspeed_class",
            "feature_type",
            *noise_columns,
            "geometry"
        ]]

        export_data_dict["streets_and_limit"] = export_data_dict["streets_and_limit"][[
            "osm_id",
            "name",
            "maxspeed_class",
            "conditional_speed",
            "cond_speed_days",
            "cond_speed_starttime",
            "cond_speed_endtime",
            "cond_speed_special",
            *noise_columns,
            "geometry"
        ]]

        export_data_dict["zebra"] = export_data_dict["zebra"][[
            "geometry",
            "potential_candidate",
            "street"
        ]]

        for building_type in building_data.keys():
            export_data_dict[building_type] = export_data_dict[building_type][[
                "name",
                "geometry",
                "potential_candidate",
                "street",
                "housenumber",
                "website",
                "operator"
            ]]

        # Remove metadata for playgrounds
        for key in ["housenumber", "street", "website", "operator"]:
            export_data_dict["playgrounds"].pop(key)

        export_data_dict["playgrounds"] = PlaygroundConsolidation.summarize_playground_features(playgroundGDF = export_data_dict["playgrounds"])

        # Export
        for entry in export_data_dict.keys():
            geojson = json.loads(export_data_dict[entry].to_json())

            for f in geojson["features"]:
                f["properties"] = {k: v for k, v in f["properties"].items() if v is not None}

            if entry.startswith("crashes_"):
                geojson["attribution"] = SOURCE_ATTRIBUTION
            if noise_attribution.get(entry):
                geojson["attribution"] = noise_attribution[entry]

            filename = entry + ".geojson"
            output_file = export_dir / filename
            
            with open(output_file, "w", encoding="utf-8") as file:
                json.dump(geojson, file, separators=(",", ":"), ensure_ascii=False)

                print(f"\nGeoJSON successfully written to: {output_file}")
                print(f"Total features exported: {len(export_data_dict[entry])}")