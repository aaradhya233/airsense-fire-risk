"""Download NASA FIRMS MODIS (standard processing) fire detections for the
Northeast India box, 2016-2024, all months, in 5-day chunks (the API maximum).

Needs a free FIRMS MAP_KEY in the environment variable FIRMS_MAP_KEY, or a text
file whose path is in FIRMS_MAP_KEY_FILE. Finished chunks are kept, so the
script can be stopped and started again.
"""
import datetime as dt
import io
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

AREA = "88.5,21.5,97.5,29.5"
YEARS = range(2016, 2025)
DATA = Path(os.environ.get("AIRSENSE_DATA", Path(__file__).parent / "data"))
CHUNKS = DATA / "firms_chunks"


def map_key():
    key = os.environ.get("FIRMS_MAP_KEY")
    if not key and os.environ.get("FIRMS_MAP_KEY_FILE"):
        key = Path(os.environ["FIRMS_MAP_KEY_FILE"]).read_text()
    if not key:
        sys.exit("Set FIRMS_MAP_KEY (free: https://firms.modaps.eosdis.nasa.gov/api/map_key/)")
    return key.strip()


def fetch(job):
    key, start, days = job
    path = CHUNKS / f"{start}_{days}.csv"
    if path.exists():
        return
    url = f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/MODIS_SP/{AREA}/{days}/{start}"
    for attempt in range(30):
        try:
            r = requests.get(url, timeout=60)
            if r.status_code in (400, 403, 429):   # FIRMS allows 5,000 units per 10 minutes
                print("limit reached, waiting a minute at", start, flush=True)
                time.sleep(60)
                continue
            r.raise_for_status()
            if not r.text.startswith("latitude,"):
                raise ValueError("unexpected reply")
            path.write_text(r.text)
            return
        except Exception as e:  # never print the URL: it holds the key
            print("retry", start, type(e).__name__, flush=True)
            time.sleep(5)
    raise RuntimeError(f"gave up on {start}")


def main():
    CHUNKS.mkdir(parents=True, exist_ok=True)
    key, jobs = map_key(), []
    for year in YEARS:
        d, end = dt.date(year, 1, 1), dt.date(year, 12, 31)
        while d <= end:
            n = min(5, (end - d).days + 1)
            jobs.append((key, d.isoformat(), n))
            d += dt.timedelta(days=n)
    with ThreadPoolExecutor(6) as pool:
        for i, _ in enumerate(pool.map(fetch, jobs), 1):
            if i % 60 == 0:
                print(i, "of", len(jobs), flush=True)
    frames = [pd.read_csv(io.StringIO(p.read_text())) for p in sorted(CHUNKS.glob("*.csv"))]
    out = pd.concat([f for f in frames if len(f)], ignore_index=True)
    out.to_csv(DATA / "modis_2016_2024.csv", index=False)
    print("detections:", len(out))


if __name__ == "__main__":
    main()
