"""Keeps the live data fresh in the background and remembers the last good copy.

If a source fails, visitors keep seeing the last real data with its age. Nothing
is ever replaced with typical or invented values."""
import datetime as dt
import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path

from .fires import fetch_fires
from .weather import MODEL, fetch_outlook, fetch_place, today

log = logging.getLogger("airsense")
CACHE = Path(os.environ.get("AIRSENSE_CACHE", Path(tempfile.gettempdir()) / "airsense"))


class Feed:
    def __init__(self, name, fetch, every, retry=120, version=""):
        self.version = version           # data saved by another model version is not reused
        self.name, self.fetch, self.every, self.retry = name, fetch, every, retry
        self.data = self.updated = self.error = None
        self._lock = threading.Lock()
        self._file = CACHE / f"{name}.json"
        try:
            saved = json.loads(self._file.read_text())
            if saved["version"] == version:
                self.data, self.updated = saved["data"], saved["updated"]
        except (OSError, ValueError, KeyError):
            pass

    @property
    def age(self):
        return time.time() - self.updated if self.updated else float("inf")

    def refresh(self):
        with self._lock:
            try:
                data = self.fetch()
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"[:200]
                log.warning("%s refresh failed: %s", self.name, self.error)
                return False
            self.data, self.updated, self.error = data, time.time(), None
            try:
                CACHE.mkdir(parents=True, exist_ok=True)
                tmp = self._file.with_suffix(".tmp")
                tmp.write_text(json.dumps({"data": data, "updated": self.updated, "version": self.version}))
                tmp.replace(self._file)
            except OSError as e:
                log.warning("could not save %s: %s", self.name, e)
            return True

    def due(self):
        return self.age >= self.every

    def run(self):
        while True:
            ok = self.refresh() if self.due() else True
            time.sleep(30 if ok else self.retry)

    def view(self):
        return {"data": self.data, "stale": self.age > 3 * self.every, "error": self.error is not None,
                "updated": self.updated and dt.datetime.fromtimestamp(self.updated, dt.timezone.utc).isoformat()}


class Outlook(Feed):
    def due(self):                       # a new day needs a new outlook, however fresh the old one is
        return super().due() or self.data["today"] != today().isoformat()


FIRES = Feed("fires", fetch_fires, every=10 * 60)
OUTLOOK = Outlook("outlook", fetch_outlook, every=6 * 3600, retry=300, version=MODEL.version)


def start():
    for feed in (FIRES, OUTLOOK):
        threading.Thread(target=feed.run, name=feed.name, daemon=True).start()


_places, _places_lock = {}, threading.Lock()


def place(lat, lon):
    """Weather and score for one spot, remembered for an hour (0.05 degree steps, about 5 km)."""
    key = (round(round(lat / 0.05) * 0.05, 2), round(round(lon / 0.05) * 0.05, 2), today())
    with _places_lock:
        hit = _places.get(key)
        if hit and time.time() - hit[0] < 3600:
            return hit[1]
    found = fetch_place(key[0], key[1])
    with _places_lock:
        if len(_places) > 2000:
            _places.clear()
        _places[key] = (time.time(), found)
    return found
