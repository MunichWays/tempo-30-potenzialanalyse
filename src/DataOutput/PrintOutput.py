
import pandas as pd
from geopandas import gpd

from Model.NoiseThresholds import DEFAULT_NOISE_THRESHOLDS

class PrintOutput:
    def print_streets(streets_with_potential):
        streets_with_potential = streets_with_potential.to_crs("EPSG:25832").copy()  # proper length calc
        streets_with_potential["length_m"] = streets_with_potential.geometry.length
        streets_with_potential = streets_with_potential.drop(["highway", "maxspeed_tag", "zone_maxspeed_tag"], axis = 1)

        print("Printing segments with T30 potential")
        #for index in range(0, len(streets_with_potential)):
        #    print(streets_with_potential.iloc[index])
        print("len", len(streets_with_potential))
        print(streets_with_potential)


        merged_gdf = (
            streets_with_potential
            .dissolve(by="name", as_index=False, aggfunc={
                "length_m": "sum",
                "osm_id": lambda x: list(x)
            })
        )

        merged_gdf_filter_short = merged_gdf.loc[merged_gdf["length_m"] > 20]

        print("Printing merged segments with T30 potential with more than 20 m")
        #for index in range(0, len(merged_gdf)):
        #    print(merged_gdf.iloc[index])
        print(merged_gdf_filter_short)

    def print_crash_summary(crashes_per_year):
        for year, crashes in crashes_per_year.items():
            print(f"\nCrashes in region {year}: {len(crashes):,}")
            if crashes.empty:
                continue

            classes = crashes["Unfallklasse"]
            print(pd.DataFrame({
                "Anzahl": classes.value_counts(dropna=False),
                "Anteil %": (classes.value_counts(normalize=True, dropna=False) * 100).round(2),
            }).to_string())

    def print_noise_summary(streets, noise_layers, thresholds=DEFAULT_NOISE_THRESHOLDS):
        streets_m = streets.to_crs("EPSG:25832")
        length_km = streets_m.geometry.length / 1000
        for indicator, layer in noise_layers.items():
            maximum = streets_m.get(f"noise_{indicator}_max")
            if maximum is None:
                continue
            threshold = thresholds.base_db[indicator]
            loud = maximum >= threshold
            print(
                f"\nNoise {indicator} ({layer.kind} data, {layer.size:,} features): "
                f"{maximum.notna().sum():,} segments with data, "
                f"{loud.sum():,} segments / {length_km[loud].sum():.1f} km >= {threshold:g} dB(A)"
            )
