"""Where operators' service areas overlap, for the page that combines all operators (src/areas/index.md).

Reads every <operator>_areas.geojson.py loader in this folder (format: contract.py), so a new operator is included
without changes here. For each metro, on every date its set of boundary versions in force changes, and for every
set of operators (as the page can switch operators on and off), writes:
  union_mi2    area served by at least one operator in the set, each square mile counted once
  shared_mi2   area served by two or more operators in the set
Boundaries are accurate to about 50-300 m, so where two areas share an edge (both following the same road, say) a
thin strip shows up as overlap that may not be there. Overlaps narrower than about 2 * SLIVER_M are therefore left
out of shared_mi2. Areas are computed in an equal-area projection (CONUS Albers), within about 0.1% of the geodesic
areas the operator loaders give.

Output: {"operators": [ids], "rows": [{metro, date, operators ("tesla,waymo", ids sorted), union_mi2, shared_mi2}]}.
A metro's rows hold from their date until its next row; rows with zero area mean it is no longer served.
"""
import itertools
import json
import subprocess
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely

HERE = Path(__file__).resolve().parent
EQUAL_AREA = "EPSG:5070"
SLIVER_M = 150
M2_PER_MI2 = 2_589_988.11


def load(loader):
    out = subprocess.run([sys.executable, loader], stdout=subprocess.PIPE, check=True, cwd=HERE, text=True).stdout
    return gpd.GeoDataFrame.from_features(json.loads(out)["features"], crs="EPSG:4326")


loaders = sorted(HERE.glob("*_areas.geojson.py"))
gdf = pd.concat([load(p) for p in loaders], ignore_index=True).to_crs(EQUAL_AREA)
operators = sorted(gdf.operator.unique())
subsets = [s for k in range(1, len(operators) + 1) for s in itertools.combinations(operators, k)]


def active(df, date):
    return df[(df.valid_from <= date) & (df.valid_to.isna() | (df.valid_to > date))]


def shared(geoms):
    """Area covered by two or more of the geometries, without slivers."""
    pairs = [a.intersection(b) for a, b in itertools.combinations(geoms, 2)]
    if not pairs:
        return shapely.Polygon()
    return shapely.union_all(pairs).buffer(-SLIVER_M).buffer(SLIVER_M).intersection(shapely.union_all(pairs))


rows = []
for metro, g in gdf.groupby("metro"):
    dates = sorted(set(g.valid_from) | set(g.valid_to.dropna()))
    for date in dates:
        live = active(g, date)
        by_op = {op: shapely.union_all(live[live.operator == op].geometry.values) for op in live.operator.unique()}
        for subset in subsets:
            geoms = [by_op[op] for op in subset if op in by_op]
            rows.append(dict(
                metro=metro,
                date=date,
                operators=",".join(subset),
                union_mi2=round(shapely.union_all(geoms).area / M2_PER_MI2, 2) if geoms else 0,
                shared_mi2=round(shared(geoms).area / M2_PER_MI2, 2),
            ))

# Overlap is counted per metro, so warn if areas filed under different metros overlap (e.g. Dallas and Fort Worth).
current = gdf[gdf.valid_to.isna()]
for (i, a), (j, b) in itertools.combinations(current.iterrows(), 2):
    if a.metro != b.metro and a.operator != b.operator:
        common = shared([a.geometry, b.geometry]).area / M2_PER_MI2
        if common > 0.5:
            print(f"areas_overlap: {a.operator} {a.metro} and {b.operator} {b.metro} overlap by {common:.1f} sq mi "
                  "but are counted apart", file=sys.stderr)

sys.stdout.write(json.dumps({"operators": operators, "rows": rows}, allow_nan=False))
