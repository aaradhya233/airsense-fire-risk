"""README figures and output files, made from the real data.

    python tools/make_figures.py            everything
    python tools/make_figures.py results    only the parts named: results, season, live, week

results   reports/test_scores.csv      the score of all 1,800 test days, each from a model that never saw its year
          docs/results.png
season    reports/fires_by_month.csv   satellite fire counts, 2016 to 2024 (needs the archive from training/download_firms.py;
          docs/season.png              without it the stored counts are drawn)
live      reports/fires_week.csv       every fire of the past week, with steady heat marked
          reports/outlook_states.csv   fire weather per state and day
          docs/pipeline.png            one day, from raw detections to the map
week      docs/week.gif                from docs/frames (tools/take_pictures.mjs)
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "training")]
DOCS, REPORTS = ROOT / "docs", ROOT / "reports"
PAPER, INK, SOFT, LINE, FIRE, GREY = "#fffcf5", "#2b241a", "#6a5f4e", "#e4d8c0", "#c81e0f", "#8d8371"
LEVELS = [(0, "#d8a672", "Low"), (50, "#c96f38", "Moderate"), (75, "#a23b1e", "High"), (90, "#5f1512", "Very high")]
plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 12, "text.color": INK, "axes.labelcolor": SOFT,
                     "xtick.color": SOFT, "ytick.color": SOFT, "axes.edgecolor": "#b9ab90", "figure.facecolor": PAPER,
                     "axes.facecolor": PAPER, "axes.spines.top": False, "axes.spines.right": False})


def title(ax, text):
    ax.set_title(text, loc="left", fontsize=14, fontweight="bold", color=INK, pad=12)


def save(fig, name):
    fig.savefig(DOCS / name, dpi=150, bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)
    print("docs/" + name)


# ------------------------------------------------------------------ test results
def results():
    from build_and_train import SignedLogistic
    from airsense.features import FEATURES
    d = pd.read_csv(ROOT / "model/training_data.csv")
    d = d[d.kind != "same_season"].reset_index(drop=True)
    X, y, p = d[FEATURES].to_numpy(), (d.kind == "fire").to_numpy().astype(int), np.zeros(len(d))
    for year in sorted(d.year.unique()):
        te = (d.year == year).to_numpy()
        p[te] = SignedLogistic().fit(X[~te], y[~te]).predict_proba(X[te])[:, 1]
    ordinary = np.sort(p[y == 0])
    d["score"] = (np.searchsorted(ordinary, p) / len(ordinary) * 100).round(1)
    d.rename(columns={"kind": "day_type"}).to_csv(REPORTS / "test_scores.csv", index=False)
    fire = d.score[y == 1]
    share = np.histogram(fire, bins=np.arange(0, 101, 10))[0] / len(fire) * 100
    print("fires above 50/75/90:", [round((fire >= k).mean() * 100) for k in (50, 75, 90)], "by tens:", share.round(1))

    card = json.loads((ROOT / "model/model.json").read_text())["card"]
    r = card["results"][card["chosen"]]
    fig, (a, b) = plt.subplots(1, 2, figsize=(13, 4.6), gridspec_kw={"width_ratios": [1.25, 1], "wspace": 0.22})
    title(a, "Past fires pile up on the days the score calls risky")
    colour = [[c for floor, c, _ in LEVELS if floor <= k][-1] for k in (0, 10, 20, 30, 40, 50, 60, 72, 80, 90)]
    a.bar(np.arange(5, 100, 10), share, width=9.2, color=colour)
    a.axhline(10, color=INK, lw=1.2, ls=(0, (4, 3)))
    a.text(1, 11.2, "if the weather told us nothing: 10% each", fontsize=11, color=INK)
    for x, v in zip(np.arange(5, 100, 10), share):
        if x > 70:
            a.text(x, v + 0.9, f"{v:.0f}%", ha="center", fontsize=12, fontweight="bold")
    a.set(xlabel="Fire weather score on the day of the fire", xticks=range(0, 101, 10), xlim=(0, 100), yticks=[])
    a.spines["left"].set_visible(False)

    title(b, "Nine years, each scored without having seen it")
    years, auc = [int(k) for k in r["auc_by_year"]], list(r["auc_by_year"].values())
    b.axhline(0.5, color=GREY, lw=1.2, ls=(0, (4, 3)))
    b.text(2015.6, 0.512, "guessing (0.50)", fontsize=11, color=SOFT)
    b.axhline(r["auc_same_season"], color=GREY, lw=1.2)
    b.text(2015.6, r["auc_same_season"] + 0.012, f"harder test, days from the same weeks ({r['auc_same_season']:.2f})", fontsize=11, color=SOFT)
    b.plot(years, auc, "o-", color=FIRE, ms=8, lw=2, mec=PAPER, mew=1.5)
    b.text(2015.6, 0.925, f"fire day or ordinary day? (average {r['auc_unseen_year']:.2f})", fontsize=11, color=INK)
    b.set(ylim=(0.45, 1), xlim=(2015.5, 2024.5), xticks=years, ylabel="AUC (1 is perfect)")
    save(fig, "results.png")


# ------------------------------------------------------------------ the fire season
def season():
    out = REPORTS / "fires_by_month.csv"
    from build_and_train import DATA, fire_days
    if (DATA / "modis_2016_2024.csv").exists():
        f = fire_days()
        t = f.groupby(["year", f.acq_date.str[5:7].astype(int).rename("month")]).size().unstack(fill_value=0)
        t.stack().rename("fires").reset_index().to_csv(out, index=False)
    t = pd.read_csv(out).pivot(index="year", columns="month", values="fires")
    mean = t.mean()
    print("share in Feb to Apr:", round(mean.loc[2:4].sum() / mean.sum() * 100), "% total", int(t.values.sum()))
    fig, ax = plt.subplots(figsize=(13, 3.7))
    top = mean.idxmax()
    ax.bar(mean.index, mean, width=0.72, color=[FIRE if m in (2, 3, 4) else "#d9c9a8" for m in mean.index])
    for m, v in mean.items():
        ax.text(m, v + mean.max() * 0.02, f"{v:,.0f}", ha="center", fontsize=12, color=INK, fontweight="bold" if m == top else "normal")
    title(ax, "Fires seen by satellite in an average year, by month (2016 to 2024)")
    ax.set(yticks=[], xticks=range(1, 13), xticklabels="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())
    ax.spines["left"].set_visible(False)
    ax.tick_params(length=0)
    save(fig, "season.png")


# ------------------------------------------------------------------ one real day, step by step
def live():
    import requests
    from airsense import fires as F, weather
    from airsense.geo import states_of
    with ThreadPoolExecutor(4) as pool:
        texts = list(pool.map(lambda u: requests.get(u, timeout=40).text, F.FEEDS.values()))
        outlook = pool.submit(weather.fetch_outlook)
        raw = [d for text, name in zip(texts, F.FEEDS) for d in F.parse(text, name)[0]]
        outlook = outlook.result()
    for d, s in zip(raw, states_of([d["lat"] for d in raw], [d["lon"] for d in raw])):
        d["state"], d["day"] = s, d["time"].astimezone(F.IST).date().isoformat()
    got = F.fetch_fires()["fires"]
    pd.DataFrame([{"date": f["day"], "state": f["state"], "latitude": f["lat"], "longitude": f["lon"], "power_mw": f["power"],
                   "detections": f["detections"], "satellites": " + ".join(f["by"]), "last_seen_utc": f["seen"],
                   "steady_heat": f["steady"]} for f in got]).to_csv(REPORTS / "fires_week.csv", index=False)
    days = outlook["days"]
    pd.DataFrame(outlook["states"], index=pd.Index(days, name="date")).to_csv(REPORTS / "outlook_states.csv")

    day = days[days.index(outlook["today"]) - 1]
    points = [d for d in raw if d["day"] == day and d["state"]]
    today = [f for f in got if f["day"] == day]
    fires, steady = [f for f in today if not f["steady"]], [f for f in today if f["steady"]]
    print(day, "detections", len(points), "joined", len(today), "steady", len(steady), "fires", len(fires))
    states = [s for s in json.loads((ROOT / "web/data/ne_states.json").read_text(encoding="utf-8"))["features"] if s["properties"]["name"] != "outline"]
    fig, axes = plt.subplots(1, 4, figsize=(17, 4.7), gridspec_kw={"wspace": 0.03})
    for ax in axes:
        for s in states:
            c = s["geometry"]["coordinates"]
            for poly in c if s["geometry"]["type"] == "MultiPolygon" else [c]:
                x, yy = np.array(poly[0]).T
                ax.fill(x, yy, fc="#efe4cd", ec="none", zorder=1)
                ax.plot(x, yy, c="#a4937a" if ax is not axes[3] else "#4a3c26", lw=0.7, zorder=3)
        ax.set(aspect=1 / np.cos(np.radians(26)), xlim=(87.8, 97.7), ylim=(21.7, 29.7))
        ax.axis("off")
    heads = [("1  Raw heat detections", f"{len(points)} pixels from {len({d['source'] for d in points})} satellite feeds"),
             ("2  Joined into fires", f"{len(today)} spots: pixels within 1 km are one"),
             ("3  Steady heat set aside", f"{len(fires)} fires left, {len(steady)} likely flares or kilns"),
             ("4  Fire weather added", f"{len(outlook['cells'])} grid points scored from 0 to 100")]
    for ax, (head, sub) in zip(axes, heads):
        ax.text(0, 1.13, head, transform=ax.transAxes, fontsize=15, fontweight="bold", va="bottom")
        ax.text(0, 1.115, sub, transform=ax.transAxes, fontsize=12, color=SOFT, va="top")
    size = lambda fs: [18 + min(f["power"], 60) * 1.3 for f in fs]  # noqa: E731
    dot = dict(ec=PAPER, lw=0.8, zorder=4)
    axes[0].scatter([d["lon"] for d in points], [d["lat"] for d in points], s=7, c=FIRE, alpha=0.55, lw=0, zorder=4)
    axes[1].scatter([f["lon"] for f in today], [f["lat"] for f in today], s=size(today), c=FIRE, **dot)
    i = days.index(day)
    for cell in outlook["cells"]:
        if cell["s"][i] is not None:
            colour = [c for floor, c, _ in LEVELS if floor <= cell["s"][i]][-1]
            axes[3].scatter(cell["lon"], cell["lat"], s=52, marker="s", c=colour, lw=0, zorder=2)
    for ax in axes[2:]:
        ax.scatter([f["lon"] for f in fires], [f["lat"] for f in fires], s=size(fires), c=FIRE, **dot)
        ax.scatter([f["lon"] for f in steady], [f["lat"] for f in steady], s=60, fc=PAPER, ec=INK, lw=1.8, zorder=5)
    for k, (_, c, name) in enumerate(LEVELS):
        axes[3].text([0, 0.17, 0.45, 0.64][k], -0.02, "■", color=c, transform=axes[3].transAxes, fontsize=13, va="center")
        axes[3].text(0.05 + [0, 0.17, 0.45, 0.64][k], -0.02, name, transform=axes[3].transAxes, fontsize=11, color=SOFT, va="center")
    save(fig, "pipeline.png")


# ------------------------------------------------------------------ the week as a moving picture
def week():
    from PIL import Image
    frames = [Image.open(p).convert("RGB") for p in sorted((DOCS / "frames").glob("*.png"))]
    if not frames:
        return print("no docs/frames: week.gif skipped")
    frames = [f.resize((960, round(960 * f.height / f.width)), Image.LANCZOS) for f in frames]
    strip = Image.new("RGB", (960, frames[0].height * len(frames)))
    for k, f in enumerate(frames):
        strip.paste(f, (0, k * f.height))
    palette = strip.quantize(255, method=Image.Quantize.MEDIANCUT)      # one palette for all, so colours do not flicker
    small = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    small[0].save(DOCS / "week.gif", save_all=True, append_images=small[1:], duration=[1100] * (len(small) - 1) + [2200], loop=0, optimize=True)
    print("docs/week.gif", (DOCS / "week.gif").stat().st_size // 1024, "KB")


if __name__ == "__main__":
    for part in sys.argv[1:] or ["results", "season", "live", "week"]:
        globals()[part]()
