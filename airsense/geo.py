"""The eight Northeast states: which one is a point in, and the forecast grid."""
import json
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parent.parent
_features = json.loads((ROOT / "web/data/ne_states.json").read_text())["features"]
STATES = {f["properties"]["name"]: shape(f["geometry"]) for f in _features if f["properties"]["name"] != "outline"}
OUTLINE = next(shape(f["geometry"]) for f in _features if f["properties"]["name"] == "outline")
STEP = 0.25


def states_of(lats, lons):
    """State name for each point, or None outside the Northeast."""
    out = np.full(len(lats), None, dtype=object)
    for name, poly in STATES.items():
        out[shapely.contains_xy(poly, np.asarray(lons, float), np.asarray(lats, float))] = name
    return out.tolist()


def grid():
    """Centres of the 0.25 degree cells that touch the Northeast, with the state covering most of each."""
    cells = []
    for la in np.arange(21.75, 29.76, STEP):
        for lo in np.arange(87.75, 97.76, STEP):
            box = shapely.box(lo - STEP / 2, la - STEP / 2, lo + STEP / 2, la + STEP / 2)
            if OUTLINE.intersection(box).area < 0.08 * STEP * STEP:
                continue
            areas = {n: p.intersection(box).area for n, p in STATES.items()}
            cells.append((round(float(la), 3), round(float(lo), 3), max(areas, key=areas.get)))
    return cells


def km(lat1, lon1, lat2, lon2):
    p = np.pi / 180
    a = (np.sin((lat2 - lat1) * p / 2) ** 2
         + np.cos(lat1 * p) * np.cos(lat2 * p) * np.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * np.arcsin(np.sqrt(a))
