"""The fire-weather model, stored as plain numbers in model/model.json.

No pickle: the old app broke whenever scikit-learn changed version."""
import hashlib
import json
from pathlib import Path

import numpy as np

LEVELS = [(90, "Very high"), (75, "High"), (50, "Moderate"), (0, "Low")]
# Inputs that say the same kind of thing are explained together.
GROUPS = {"Hot, dry air": ["vpd"], "Recent rain": ["rain_7d", "rain_28d"], "Wind": ["wind_speed"]}


def transform(x):
    """Dryness and rain are very skewed, so the model sees their root and logarithm."""
    x = np.array(x, dtype=float)
    x[..., 0] = np.sqrt(np.maximum(x[..., 0], 0))
    x[..., 2:4] = np.log1p(x[..., 2:4])
    return x


def level(score):
    return next(name for floor, name in LEVELS if score >= floor)


class FireWeatherModel:
    def __init__(self, path=Path(__file__).resolve().parent.parent / "model/model.json"):
        text = Path(path).read_text()
        m = json.loads(text)
        self.version = hashlib.sha256(text.encode()).hexdigest()[:12]
        self.features, self.card = m["features"], m["card"]
        self.mean, self.scale, self.coef = (np.array(m[k]) for k in ("mean", "scale", "coef"))
        self.intercept = m["intercept"]
        self.reference = np.array(m["ordinary_day_scores"])
        self.typical = np.array(m["typical"])

    def probability(self, x):
        z = (transform(x) - self.mean) / self.scale
        return 1 / (1 + np.exp(-(z @ self.coef + self.intercept)))

    def score(self, x):
        """0-100: the share of ordinary days (2016-2024) that were less fire-prone than this one."""
        p = self.probability(x)
        return np.where(np.isnan(p), np.nan, np.interp(p, self.reference, np.linspace(0, 100, 101)))

    def reasons(self, x):
        """How much each group of inputs pushes this day above (+) or below (-) a typical day."""
        push = (transform(x) - transform(self.typical)) / self.scale * self.coef
        return {g: float(sum(push[self.features.index(f)] for f in fs)) for g, fs in GROUPS.items()}
