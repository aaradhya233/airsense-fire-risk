"""Border lines of West Bengal and Bihar, so the map shows what lies between Sikkim and Assam.
Same source as make_states.py (DataMeet, CC BY 4.0).

usage: python training/make_neighbours.py path/to/Admin2 web/data/neighbours.json   (needs pyshp, shapely)
"""
import json
import sys

import shapefile
from shapely.geometry import box, mapping, shape

VIEW = box(78, 20, 92, 30)
reader = shapefile.Reader(sys.argv[1])
features = []
for i, record in enumerate(reader.iterRecords()):
    if record[0] in ("West Bengal", "Bihar"):
        g = shape(reader.shape(i).__geo_interface__).simplify(0.004)
        parts = [p for p in getattr(g, "geoms", [g]) if p.area > 0.02]  # leave out the tiny delta islands
        lines = [p.exterior.intersection(VIEW) for p in parts]
        for line in lines:
            geometry = mapping(line)
            geometry = json.loads(json.dumps(geometry), parse_float=lambda x: round(float(x), 4))
            features.append({"type": "Feature", "properties": {"name": record[0]}, "geometry": geometry})
json.dump({"type": "FeatureCollection", "features": features}, open(sys.argv[2], "w"), separators=(",", ":"))
print([(f["properties"]["name"], f["geometry"]["type"]) for f in features])
