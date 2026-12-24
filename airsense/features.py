"""Turn 28 days of daily weather into the model inputs. Training and the live app
both use this file, so the two can never drift apart."""
import numpy as np

WINDOW = 28          # days of weather needed: the day itself and the 27 before it
WET_DAY_MM = 1.0
DAILY = ["temperature_2m_max", "precipitation_sum", "wind_speed_10m_max", "relative_humidity_2m_mean"]
FEATURES = ["vpd", "wind_speed", "rain_7d", "rain_28d"]


def vpd(tmax, humidity):
    """Vapour pressure deficit in kPa: how hard the air pulls water out of plants.
    Relative humidity alone calls freezing mountain air "dry"; this does not."""
    return 0.6108 * np.exp(17.27 * tmax / (tmax + 237.3)) * (1 - humidity / 100)


def window_features(tmax, rain, wind, humidity):
    """Four arrays shaped (..., 28), oldest day first. Returns (..., 4) in FEATURES order.
    Missing weather stays NaN: nothing is filled in."""
    tmax, rain, wind, humidity = (np.asarray(a, dtype=float) for a in (tmax, rain, wind, humidity))
    if tmax.shape[-1] != WINDOW:
        raise ValueError(f"need {WINDOW} days, got {tmax.shape[-1]}")
    return np.stack([vpd(tmax[..., -1], humidity[..., -1]), wind[..., -1],
                     rain[..., -7:].sum(axis=-1), rain.sum(axis=-1)], axis=-1)


def days_without_rain(rain):
    """Days since the last wet day, 28 when there was none in the window. Shown to people, not a model input."""
    wet = np.asarray(rain, dtype=float)[::-1] >= WET_DAY_MM
    return int(wet.argmax()) if wet.any() else WINDOW
