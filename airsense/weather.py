"""Live weather and the fire-weather outlook: 7 days back, today, 6 days ahead."""
import datetime as dt
import time

import numpy as np
import requests

from .features import DAILY, WINDOW, days_without_rain, window_features
from .fires import IST
from .geo import grid
from .model import FireWeatherModel, level

URL = "https://api.open-meteo.com/v1/forecast"
BACK, AHEAD = 6, 6                 # shown days before and after today
TREE_LINE_M = 4000                 # above this there is little to burn in the eastern Himalaya
CELLS = grid()
MODEL = FireWeatherModel()


def today():
    return dt.datetime.now(IST).date()


def _daily(lats, lons, first, last):
    params = {"latitude": ",".join(map(str, lats)), "longitude": ",".join(map(str, lons)),
              "daily": ",".join(DAILY), "timezone": "Asia/Kolkata",
              "start_date": first.isoformat(), "end_date": last.isoformat()}
    for attempt in range(3):
        r = requests.get(URL, params=params, timeout=40)
        if r.status_code != 429 and r.status_code < 500:
            break
        time.sleep(2 * (attempt + 1))
    r.raise_for_status()
    j = r.json()
    j = j if isinstance(j, list) else [j]
    return (np.array([[p["daily"][v] for v in DAILY] for p in j], dtype=float),
            np.array([p["elevation"] for p in j], dtype=float))


def _outlook(w):
    """w: (places, 4 variables, days). Returns features and scores for each shown day."""
    n = w.shape[-1] - WINDOW + 1
    x = np.stack([window_features(*(w[:, v, d:d + WINDOW] for v in range(4))) for d in range(n)], axis=1)
    return x, MODEL.score(x)


def _span(day):
    return day - dt.timedelta(days=BACK + WINDOW - 1), day + dt.timedelta(days=AHEAD)


def fetch_outlook():
    day = today()
    first, last = _span(day)
    parts = [_daily([c[0] for c in CELLS[i:i + 100]], [c[1] for c in CELLS[i:i + 100]], first, last)
             for i in range(0, len(CELLS), 100)]
    _, s = _outlook(np.concatenate([p[0] for p in parts]))
    if np.isnan(s).mean() > 0.2:
        raise RuntimeError("the weather service sent too many gaps")
    s[np.concatenate([p[1] for p in parts]) > TREE_LINE_M] = np.nan
    days = [(day + dt.timedelta(days=i)).isoformat() for i in range(-BACK, AHEAD + 1)]
    names = np.array([c[2] for c in CELLS])
    states = {n: [_clean(v) for v in np.nanmean(s[names == n], axis=0)] for n in sorted(set(names))}
    return {"days": days, "today": day.isoformat(),
            "cells": [{"lat": la, "lon": lo, "s": [_clean(v) for v in row]} for (la, lo, _), row in zip(CELLS, s)],
            "states": states, "region": [_clean(v) for v in np.nanmean(s, axis=0)]}


def _clean(v):
    return None if np.isnan(v) else round(float(v))


def fetch_place(lat, lon):
    day = today()
    first, last = _span(day)
    w, elevation = _daily([lat], [lon], first, last)
    x, s = _outlook(w)
    out = []
    for i in range(x.shape[1]):
        if np.isnan(s[0, i]):
            continue
        at = WINDOW - 1 + i
        tmax, rain, wind, humidity = (float(w[0, v, at]) for v in range(4))
        out.append({"day": (day + dt.timedelta(days=i - BACK)).isoformat(), "score": round(float(s[0, i])),
                    "level": level(s[0, i]), "reasons": {k: round(v, 2) for k, v in MODEL.reasons(x[0, i]).items()},
                    "temperature": round(tmax, 1), "rain": round(rain, 1), "wind_speed": round(wind, 1),
                    "humidity": round(humidity), "dry_days": days_without_rain(w[0, 1, i:at + 1])})
    if not out:
        raise RuntimeError("no weather for this place")
    return {"elevation": round(float(elevation[0])), "above_trees": bool(elevation[0] > TREE_LINE_M), "days": out}
