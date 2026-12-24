"""Cut the eight Northeast states out of DataMeet's state boundaries (CC BY 4.0,
official Survey of India outline: https://github.com/datameet/maps).

usage: python training/make_states.py path/to/Admin2 web/data/ne_states.json   (needs pyshp, shapely)
"""
import json
import sys

import shapefile
from shapely import coverage_is_valid, coverage_simplify
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

# where each name sits on the map, clear of the towns
LABELS = {"Arunachal Pradesh": [94.6, 28.35], "Assam": [91.4, 26.45], "Manipur": [93.62, 25.13], 
          "Meghalaya": [90.9, 25.72], "Mizoram": [92.8, 23.05], "Nagaland": [94.4, 25.95], "Sikkim": [88.45, 27.75], "Tripura": [91.75, 24.12]}
NAMES = ["Arunachal Pradesh", "Assam", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Sikkim", "Tripura"]


def rounded(x):
    return [rounded(v) for v in x] if isinstance(x[0], (list, tuple)) else [round(x[0], 4), round(x[1], 4)]


reader = shapefile.Reader(sys.argv[1])
found = {r[0]: shape(s.__geo_interface__).buffer(0) for s, r in zip(reader.shapes(), reader.records()) if r[0] in NAMES}
assert sorted(found) == NAMES, sorted(found)
print("shared borders match in the source:", coverage_is_valid(list(found.values())))
# simplify all states together, so that two neighbours keep one shared border line
found = dict(zip(found, coverage_simplify(list(found.values()), 0.004)))
features = []
for name in NAMES:
    g = found[name]
    features.append({"type": "Feature", "properties": {"name": name, "label": LABELS[name]},
                     "geometry": {**mapping(g), "coordinates": rounded(mapping(g)["coordinates"])}})
outline = unary_union([g.buffer(0.004) for g in found.values()]).buffer(-0.004).simplify(0.004)
outline = max(getattr(outline, "geoms", [outline]), key=lambda q: q.area) if outline.geom_type == "Polygon" else outline
features.append({"type": "Feature", "properties": {"name": "outline"},
                 "geometry": {**mapping(outline), "coordinates": rounded(mapping(outline)["coordinates"])}})
json.dump({"type": "FeatureCollection", "features": features}, open(sys.argv[2], "w"), separators=(",", ":"))
print([(f["properties"]["name"], f["geometry"]["type"]) for f in features])
