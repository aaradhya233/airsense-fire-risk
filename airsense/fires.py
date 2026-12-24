"""Live fires from NASA FIRMS. The public feeds need no key and are renewed after each satellite pass."""
import csv
import datetime as dt
import io
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests

from .geo import km, states_of

BASE = "https://firms.modaps.eosdis.nasa.gov/data/active_fire"
FEEDS = {
    "NOAA-20": f"{BASE}/noaa-20-viirs-c2/csv/J1_VIIRS_C2_South_Asia_7d.csv",
    "NOAA-21": f"{BASE}/noaa-21-viirs-c2/csv/J2_VIIRS_C2_South_Asia_7d.csv",
    "Suomi NPP": f"{BASE}/suomi-npp-viirs-c2/csv/SUOMI_VIIRS_C2_South_Asia_7d.csv",
    "MODIS": f"{BASE}/modis-c6.1/csv/MODIS_C6_1_South_Asia_7d.csv",
}
BOX = (21.5, 29.7, 87.9, 97.6)
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MERGE_KM = 1.0       # detections closer than this on the same day are one fire
STEADY_KM, STEADY_DAYS = 0.75, 5


def parse(text, source):
    """Rows of one FIRMS file that are inside the box and not low confidence, and the time
    of the newest row anywhere in South Asia: the moment up to which the file is complete."""
    reader = csv.DictReader(io.StringIO(text))
    if "latitude" not in (reader.fieldnames or []):
        raise ValueError("not a FIRMS file")
    out, newest = [], None
    for r in reader:
        try:
            la, lo, power = float(r["latitude"]), float(r["longitude"]), float(r["frp"])
            conf = r["confidence"].strip().lower()
            when = dt.datetime.strptime(r["acq_date"] + r["acq_time"].strip().zfill(4), "%Y-%m-%d%H%M").replace(tzinfo=dt.timezone.utc)
        except (KeyError, TypeError, ValueError):
            continue                       # a damaged line, e.g. a file caught while being rewritten
        newest = max(newest or when, when)
        if not (BOX[0] <= la <= BOX[1] and BOX[2] <= lo <= BOX[3]):
            continue
        if conf in ("low", "l") or (conf.isdigit() and int(conf) < 30):
            continue
        out.append({"lat": la, "lon": lo, "power": power, "source": source,
                    "time": when})
    return out, newest


def merge(detections):
    """Join detections of the same fire: same Indian calendar day, linked by steps of up to 1 km."""
    groups = {}
    for d in detections:
        groups.setdefault(d["time"].astimezone(IST).date(), []).append(d)
    fires = []
    for day, ds in groups.items():
        la, lo = np.array([d["lat"] for d in ds]), np.array([d["lon"] for d in ds])
        left = set(range(len(ds)))
        while left:
            stack, members = [left.pop()], []
            while stack:
                i = stack.pop()
                members.append(i)
                rest = np.fromiter(left, int)
                if len(rest):
                    near = rest[km(la[i], lo[i], la[rest], lo[rest]) <= MERGE_KM].tolist()
                    left.difference_update(near)
                    stack.extend(near)
            hot = max(members, key=lambda i: ds[i]["power"])
            fires.append({"lat": round(float(la[hot]), 4), "lon": round(float(lo[hot]), 4), "day": day.isoformat(),
                          "power": round(ds[hot]["power"], 1), "detections": len(members),
                          "seen": max(ds[i]["time"] for i in members).isoformat(),
                          "by": sorted({ds[i]["source"] for i in members})})
    return fires


def mark_steady(fires):
    """Heat in the same spot on 5 or more days of the week is almost surely a gas flare,
    kiln or factory. A forest fire moves on or dies out."""
    la, lo = np.array([f["lat"] for f in fires]), np.array([f["lon"] for f in fires])
    day = np.array([f["day"] for f in fires])
    for f in fires:
        f["steady"] = len(set(day[km(f["lat"], f["lon"], la, lo) <= STEADY_KM].tolist())) >= STEADY_DAYS


def fetch_fires():
    """Returns fires in the eight states, newest first, plus what each feed delivered."""
    def one(item):
        name, url = item
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            return (name, *parse(r.text, name), None)
        except Exception as e:
            return name, [], None, type(e).__name__
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(one, FEEDS.items()))
    if all(err for *_, err in got):
        raise RuntimeError("no NASA fire feed could be reached")
    fires = merge([d for _, ds, _, _ in got for d in ds])
    for f, s in zip(fires, states_of([f["lat"] for f in fires], [f["lon"] for f in fires])):
        f["state"] = s
    mark_steady(fires)
    fires = sorted((f for f in fires if f["state"]), key=lambda f: f["seen"], reverse=True)
    feeds = [{"name": n, "ok": err is None, "error": err, "latest": new and new.isoformat()} for n, _, new, err in got]
    through = max(new for _, _, new, _ in got if new) if any(g[2] for g in got) else None
    return {"fires": fires, "feeds": feeds, "through": through and through.astimezone(IST).isoformat()}
