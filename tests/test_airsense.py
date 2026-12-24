import datetime as dt

import numpy as np
import pytest
import requests

from airsense import fires, live, weather
from airsense.features import FEATURES, WINDOW, days_without_rain, vpd, window_features
from airsense.geo import states_of
from airsense.model import FireWeatherModel, level

HEAD = "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,confidence,version,bright_ti5,frp,daynight\n"


def row(lat, lon, date="2026-03-10", time="0730", conf="nominal", frp="5.0"):
    return f"{lat},{lon},330,0.4,0.4,{date},{time},N20,{conf},2.0NRT,290,{frp},D\n"


# ---- fires
def test_parse_filters_and_survives_damaged_lines():
    text = HEAD + row(25.5, 93.0) + row(25.5, 93.1, conf="low") + row(10, 77, time="0900") + "25.5,93.2,33"
    got, newest = fires.parse(text, "NOAA-20")
    assert [d["lon"] for d in got] == [93.0]
    assert newest == dt.datetime(2026, 3, 10, 9, 0, tzinfo=dt.timezone.utc)   # counts rows outside the box too


def test_parse_refuses_an_error_page():
    with pytest.raises(ValueError):
        fires.parse("<html>Service unavailable</html>", "NOAA-20")


def test_merge_joins_neighbours_but_not_other_days():
    text = HEAD + row(25.5, 93.0) + row(25.507, 93.0, frp="9") + row(25.514, 93.0) + row(25.6, 93.0)
    text += row(25.5, 93.0, date="2026-03-11")
    got = fires.merge(fires.parse(text, "NOAA-20")[0])
    assert sorted((f["day"], f["detections"]) for f in got) == [("2026-03-10", 1), ("2026-03-10", 3), ("2026-03-11", 1)]
    assert max(f["power"] for f in got) == 9


def test_day_is_the_indian_calendar_day():
    got = fires.merge(fires.parse(HEAD + row(25.5, 93.0, time="2000"), "NOAA-20")[0])   # 01:30 next day in India
    assert got[0]["day"] == "2026-03-11"


def test_steady_heat_is_told_apart():
    text = HEAD + "".join(row(27.38, 95.33, date=f"2026-03-{d}") for d in range(10, 15)) + row(27.38, 95.40, date="2026-03-12")
    got = fires.merge(fires.parse(text, "NOAA-20")[0])
    fires.mark_steady(got)
    assert sorted((f["lon"], f["steady"]) for f in got) == [(95.33, True)] * 5 + [(95.40, False)]


def test_no_feed_reachable_is_an_error_not_zero_fires(monkeypatch):
    def down(*a, **k):
        raise requests.ConnectionError
    monkeypatch.setattr(fires.requests, "get", down)
    with pytest.raises(RuntimeError):
        fires.fetch_fires()


# ---- weather and model
def test_features():
    rain = np.zeros(WINDOW)
    rain[0], rain[-4] = 10, 5
    x = dict(zip(FEATURES, window_features(np.full(WINDOW, 30.0), rain, np.full(WINDOW, 8.0), np.full(WINDOW, 60.0))))
    assert (x["rain_7d"], x["rain_28d"], days_without_rain(rain)) == (5, 15, 3)
    assert days_without_rain(np.zeros(WINDOW)) == WINDOW


def test_missing_weather_gives_no_score():
    rain = np.zeros(WINDOW)
    rain[5] = np.nan
    x = window_features(np.full(WINDOW, 30.0), rain, np.full(WINDOW, 8.0), np.full(WINDOW, 60.0))
    assert np.isnan(FireWeatherModel().score(x))


def test_hot_dry_day_beats_wet_monsoon_day():
    m = FireWeatherModel()
    dry, wet = m.score([vpd(33, 40), 14, 0, 2]), m.score([vpd(29, 92), 8, 120, 480])
    assert dry > 90 and wet < 40 and level(float(dry)) == "Very high"


def test_each_input_pushes_the_way_physics_says():
    c = dict(zip(FEATURES, FireWeatherModel().coef))
    assert c["vpd"] > 0 and c["wind_speed"] >= 0 and c["rain_7d"] <= 0 and c["rain_28d"] <= 0


def test_freezing_dry_mountain_air_is_not_very_high():
    assert FireWeatherModel().score([vpd(-2, 35), 15, 0, 5]) < 75


def test_states():
    assert states_of([26.15, 25.57, 23.8], [91.75, 91.88, 90.4]) == ["Assam", "Meghalaya", None]   # the last is Dhaka


def test_outlook_days_line_up(monkeypatch):
    """The value shown for a day must come from that day's own weather."""
    def fake(lats, lons, first, last):
        n = (last - first).days + 1
        w = np.zeros((len(lats), 4, n))
        w[:, 0], w[:, 3] = 25, 95
        w[:, 0, WINDOW - 1 + weather.BACK], w[:, 3, WINDOW - 1 + weather.BACK] = 38, 20   # only today is hot and dry
        heights = np.full(len(lats), 200.0)
        heights[0] = 5200
        return w, heights
    monkeypatch.setattr(weather, "_daily", fake)
    o = weather.fetch_outlook()
    assert len(o["days"]) == 13 and o["days"][int(np.argmax(o["region"]))] == o["today"]
    assert set(o["cells"][0]["s"]) == {None}           # nothing to burn at 5200 m


# ---- failures must stay visible
def test_failed_refresh_keeps_last_real_data(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "CACHE", tmp_path)
    answers = iter([{"v": 1}, RuntimeError("down")])

    def fetch():
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a
    f = live.Feed("t", fetch, every=60)
    assert f.view()["data"] is None
    assert f.refresh() and not f.refresh()
    assert f.view()["data"] == {"v": 1} and f.view()["error"] is True
    f.updated -= 1000
    assert f.view()["stale"] is True
    assert live.Feed("t", fetch, every=60).data == {"v": 1}       # survives a restart


def test_api(monkeypatch):
    from fastapi.testclient import TestClient

    import app
    c = TestClient(app.app)
    assert c.get("/api/place?lat=23.8&lon=90.4").status_code == 404
    assert c.get("/api/place?lat=abc&lon=90.4").status_code == 422

    def down(*a):
        raise requests.ConnectionError
    monkeypatch.setattr(live, "fetch_place", down)
    assert c.get("/api/place?lat=26.2&lon=92.9").status_code == 503
    assert c.get("/").status_code == 200 and "AirSense" in c.get("/").text
