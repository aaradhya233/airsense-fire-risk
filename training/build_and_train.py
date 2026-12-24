"""Build the AirSense training set and train the fire-weather model.

Question the model answers: at a given place, how much does this day's weather
look like the weather on days when satellites saw vegetation fires there?

  fire days      NASA FIRMS MODIS, confidence >= 70, vegetation fires, inside the
                 eight Northeast states, one per 0.1 degree cell and day
  ordinary days  the same place on a random day of the same year
  weather        Open-Meteo archive (ERA5-based), the day and the 27 before it

Place cannot give the answer away, because each fire day and its ordinary day
share it. Every score below is on a year the model did not see.

A second, harder test compares fire days with other days at the same place
within 4 to 15 days, so the season cannot give the answer away either.
"""
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import shapely
from scipy.optimize import minimize
from scipy.special import expit
from shapely.geometry import shape
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import LeaveOneGroupOut

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from airsense.features import DAILY, FEATURES, WINDOW, window_features  # noqa: E402
from airsense.model import transform  # noqa: E402

DATA = Path(os.environ.get("AIRSENSE_DATA", ROOT / "training" / "data"))
CACHE = DATA / "weather.jsonl"
YEARS = list(range(2016, 2025))
PER_YEAR = 100
SEASON_TEST_PER_YEAR = 36
rng = np.random.default_rng(42)


# ------------------------------------------------------------------ points
def fire_days():
    det = pd.read_csv(DATA / "modis_2016_2024.csv")
    states = json.loads((ROOT / "web/data/ne_states.json").read_text())["features"]
    outline = shape(states[-1]["geometry"])
    det = det[shapely.contains_xy(outline, det.longitude, det.latitude)]
    f = det[(det.confidence >= 70) & (det.type == 0)].copy()
    f["cell"] = (f.latitude // 0.1).astype(int) * 10000 + (f.longitude // 0.1).astype(int)
    f = f.drop_duplicates(["cell", "acq_date"])
    f["year"] = f.acq_date.str[:4].astype(int)
    print("fire cell-days in the eight states:", len(f))
    print("by month:", f.acq_date.str[5:7].value_counts().sort_index().to_dict())
    return f


def make_points():
    f, rows = fire_days(), []
    for y in YEARS:
        pick = f[f.year == y].sample(PER_YEAR, random_state=int(rng.integers(1e9)))
        first, last = dt.date(y, 1, 1), dt.date(y, 12, 31)
        for i, (_, p) in enumerate(pick.iterrows()):
            day = dt.date.fromisoformat(p.acq_date)
            base = {"lat": round(p.latitude, 3), "lon": round(p.longitude, 3), "year": y}
            rows.append({**base, "kind": "fire", "date": day})
            other = day
            while abs((other - day).days) <= 1:
                other = first + dt.timedelta(days=int(rng.integers((last - first).days + 1)))
            rows.append({**base, "kind": "ordinary", "date": other})
            if i < SEASON_TEST_PER_YEAR:
                gap = int(rng.integers(4, 16)) * int(rng.choice([-1, 1]))
                rows.append({**base, "kind": "same_season", "date": day + dt.timedelta(days=gap)})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ weather
BATCH = 40


def fetch(batch):
    """Up to 40 places in one request, each with its own dates."""
    params = {"latitude": ",".join(str(p.lat) for p in batch), "longitude": ",".join(str(p.lon) for p in batch),
              "start_date": ",".join(str(p.date - dt.timedelta(days=WINDOW - 1)) for p in batch),
              "end_date": ",".join(str(p.date) for p in batch), "daily": ",".join(DAILY), "timezone": "Asia/Kolkata"}
    for _ in range(40):
        try:
            r = requests.get("https://archive-api.open-meteo.com/v1/archive", params=params, timeout=90)
        except requests.RequestException as e:
            print("retry", type(e).__name__, flush=True)
            time.sleep(5)
            continue
        if r.status_code == 429:
            print("rate limit:", r.json().get("reason"), flush=True)
            time.sleep(3 if "concurrent" in r.text else 61)
        elif r.status_code >= 500:
            time.sleep(5)
        else:
            r.raise_for_status()
            return [{"key": f"{p.lat},{p.lon},{p.date}", "w": [j["daily"][v] for v in DAILY]}
                    for p, j in zip(batch, r.json(), strict=True)]
    raise RuntimeError("weather archive not reachable")


def add_weather(pts):
    done = {}
    if CACHE.exists():
        done = {j["key"]: j["w"] for j in map(json.loads, CACHE.read_text().splitlines())}
    keys = [f"{p.lat},{p.lon},{p.date}" for p in pts.itertuples()]
    todo = [p for k, p in zip(keys, pts.itertuples()) if k not in done]
    print("weather windows to fetch:", len(todo), flush=True)
    with CACHE.open("a", buffering=1) as out:
        for i in range(0, len(todo), BATCH):
            started = time.time()
            for j in fetch(todo[i:i + BATCH]):
                done[j["key"]] = j["w"]
                out.write(json.dumps(j) + "\n")
            print(min(i + BATCH, len(todo)), "of", len(todo), flush=True)
            time.sleep(max(0, 9 - (time.time() - started)))     # free limit: 600 units a minute, a window costs 2
    w = np.array([done[k] for k in keys], dtype=float)
    pts[FEATURES] = window_features(w[:, 0], w[:, 1], w[:, 2], w[:, 3])
    return pts.dropna(subset=FEATURES)


# ------------------------------------------------------------------ model
class SignedLogistic:
    """Logistic regression where each input may only push the way physics says:
    dry air and wind raise the risk, rain lowers it. Without this, overlapping
    inputs trade off against each other and the explanations stop making sense."""
    SIGN = np.array([1, 1, -1, -1])          # in FEATURES order

    def fit(self, X, y):
        X, s = transform(X), np.where(y == 1, 1.0, -1.0)
        self.mean, self.scale = X.mean(axis=0), X.std(axis=0)
        Z = np.c_[(X - self.mean) / self.scale, np.ones(len(X))]
        ridge = np.r_[np.full(X.shape[1], 1 / 0.3), 0]

        def loss(w):
            m = s * (Z @ w)
            return np.logaddexp(0, -m).sum() + (ridge * w * w).sum() / 2, -Z.T @ (s * expit(-m)) + ridge * w
        bounds = [(0, None) if k > 0 else (None, 0) for k in self.SIGN] + [(None, None)]
        w = minimize(loss, np.zeros(Z.shape[1]), jac=True, bounds=bounds, method="L-BFGS-B").x
        self.coef, self.intercept = w[:-1], w[-1]
        return self

    def predict_proba(self, X):
        p = expit((transform(X) - self.mean) / self.scale @ self.coef + self.intercept)
        return np.c_[1 - p, p]


def candidates():
    return {
        "logistic regression": SignedLogistic(),
        "random forest": RandomForestClassifier(400, min_samples_leaf=8, random_state=42, n_jobs=4),
        "gradient boosting": HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                                            random_state=42),
    }


def main():
    data = add_weather(make_points())
    data.round(3).to_csv(ROOT / "model/training_data.csv", index=False)
    main_set = data[data.kind != "same_season"].reset_index(drop=True)
    season = data[data.kind == "same_season"]
    print(data.groupby("kind")[FEATURES].mean().round(1).to_string())
    X, y = main_set[FEATURES].to_numpy(), (main_set.kind == "fire").astype(int).to_numpy()
    results, oof = {}, {}
    for name, m in candidates().items():
        p, hard, by_year = np.zeros(len(y)), [], {}
        for tr, te in LeaveOneGroupOut().split(X, y, main_set.year):
            m.fit(X[tr], y[tr])
            p[te] = m.predict_proba(X[te])[:, 1]
            year = int(main_set.year.iloc[te[0]])
            by_year[year] = round(roc_auc_score(y[te], p[te]), 3)
            s = season[season.year == year]
            ps, pf = m.predict_proba(s[FEATURES].to_numpy())[:, 1], p[te][y[te] == 1]
            hard.append(roc_auc_score([1] * len(pf) + [0] * len(ps), np.r_[pf, ps]))
        v = np.array(list(by_year.values()))
        results[name] = {"auc_unseen_year": round(float(v.mean()), 3), "auc_sd": round(float(v.std()), 3),
                         "auc_same_season": round(float(np.mean(hard)), 3), "auc_by_year": by_year}
        oof[name] = p
        print(name, results[name])
    top = max(r["auc_unseen_year"] for r in results.values())
    # The simple model wins ties (within 0.02): it can say exactly why it gave a score.
    chosen = "logistic regression"
    if results[chosen]["auc_unseen_year"] < top - 0.02:
        print("NOTE: a tree model is clearly better")
    print("weights:", dict(zip(FEATURES, candidates()[chosen].fit(X, y).coef.round(2))))
    m = candidates()[chosen].fit(X, y)
    ordinary, fires = np.sort(oof[chosen][y == 0]), oof[chosen][y == 1]
    ranks = np.searchsorted(ordinary, fires) / len(ordinary) * 100
    share = {k: round(float((ranks >= k).mean()) * 100) for k in (50, 75, 90)}
    print("share of fires on days ranked above 50/75/90:", share)
    (ROOT / "model/model.json").write_text(json.dumps({
        "features": FEATURES, "mean": m.mean.tolist(), "scale": m.scale.tolist(),
        "coef": m.coef.tolist(), "intercept": float(m.intercept),
        "ordinary_day_scores": np.quantile(ordinary, np.linspace(0, 1, 101)).round(5).tolist(),
        "typical": np.median(X[y == 0], axis=0).round(2).tolist(),
        "card": {"years": [YEARS[0], YEARS[-1]], "fire_days": int(y.sum()), "ordinary_days": int((y == 0).sum()),
                 "same_season_days": len(season), "chosen": chosen, "results": results,
                 "fires_above_rank": share, "trained_on": dt.date.today().isoformat()}}, indent=1))


if __name__ == "__main__":
    main()
