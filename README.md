# Where is Northeast India burning today, and where is the weather ready for fire?

NASA satellites look for heat over the eight Northeast states several times a day. AirSense puts those fires on a live map, next to the real satellite photo of the day, and scores how fire-prone the weather is at every place, from six days ago to six days ahead.

**[Open the live app](https://huggingface.co/spaces/aaradhya233/forestfireprediction)** · no account or API key needed

![Fires over Northeast India on 23 December 2026, drawn on that day's NASA satellite photo](docs/app_photo.jpg)

*23 December 2026: 47 fires on that day's NASA photo, 32 of them in Assam. Everything on screen is live data.*

## Repository structure

```
├── app.py                      web server: the page and three small data routes
├── airsense/                   the live part
│   ├── fires.py                NASA fire feeds: joins detections, spots steady heat
│   ├── weather.py              forecast for 432 grid points and any clicked place
│   ├── features.py             air dryness, wind and recent rain from daily weather
│   ├── model.py                the fire weather score and what drives it
│   ├── geo.py                  which state a point is in, the grid, distances
│   └── live.py                 background refresh, keeps the last real data
├── web/                        the page: plain HTML, CSS and JavaScript
│   ├── data/                   state borders, neighbours, towns
│   └── vendor/                 MapLibre map library and the font
│
├── model/
│   ├── model.json              the trained model, readable as text
│   └── training_data.csv       2,124 days with their weather
├── training/
│   ├── download_firms.py       nine years of satellite fires
│   ├── build_and_train.py      training set, model comparison, final model
│   └── make_*.py               the map files in web/data
│
├── reports/                    output files
│   ├── fires_week.csv          every fire of one week, with place, time and power
│   ├── outlook_states.csv      fire weather by state and day
│   ├── fires_by_month.csv      satellite fire counts, 2016 to 2024
│   └── test_scores.csv         the score of all 1,800 test days
├── docs/                       pictures on this page
├── tools/                      scripts that make the pictures and reports
├── tests/                      15 tests, no internet needed
└── legacy/                     the first version: notebook, model, plots
```

## In one minute

- **Live fires:** four NASA feeds, checked every 10 minutes. New satellite passes appear within hours.
- **Fire weather:** a score from 0 to 100 for any place in the region, renewed every 6 hours.
- **How good is the score?** It tells a fire day from an ordinary day with **AUC 0.87** in years it had never seen (0.5 is guessing). **79% of past fires** fell on days it rates High or Very high.
- **What it cannot do:** say where a fire will start. People light most fires here.

## One week, day by day

![The app stepping through 13 days: seven days of satellite fires, then six days of forecast](docs/week.gif)

*Press play in the app and it steps from the past week into the forecast. Red dots are fires; the colours are fire weather.*

## The app

<table>
  <tr>
    <td width="50%"><img src="docs/app_weather.jpg" alt="Terrain map with fires and fire weather colours"></td>
    <td width="50%"><img src="docs/app_3d.jpg" alt="The same map tilted to show the hills in 3D"></td>
  </tr>
  <tr>
    <td align="center"><b>Terrain:</b> fires over the day's fire weather</td>
    <td align="center"><b>3D:</b> the same day, tilted over the hills</td>
  </tr>
  <tr>
    <td><img src="docs/app_place.jpg" alt="Panel for Kaziranga with its score, forecast line, weather and reasons"></td>
    <td><img src="docs/app_steady.jpg" alt="Four places with steady heat, listed and marked with rings"></td>
  </tr>
  <tr>
    <td align="center"><b>Any place:</b> its score, 13-day line, weather and reasons</td>
    <td align="center"><b>Steady heat:</b> likely gas flares and kilns, kept out of the count</td>
  </tr>
</table>

<p align="center">
  <img src="docs/app_phone.jpg" width="32%" alt="The app on a phone, terrain view">
  &nbsp;&nbsp;
  <img src="docs/app_phone_photo.jpg" width="32%" alt="The app on a phone, satellite photo view">
</p>

<p align="center"><i>The same app on a phone.</i></p>

If a source stops answering, the page says so and shows the last real data with its age. It never fills a gap with made-up values.

## From satellite pixels to a map

![One real day in four steps: raw detections, joined fires, steady heat set aside, fire weather added](docs/pipeline.png)

*23 December 2026, step by step.*

1. **Collect.** Heat detections from NOAA-20, NOAA-21, Suomi NPP and MODIS. Low-confidence ones are dropped.
2. **Join.** Detections within 1 km on the same Indian calendar day count as one fire, so a big fire is not counted many times.
3. **Set aside steady heat.** A spot that glows on five or more days of the week is most likely a gas flare, kiln or factory. Upper Assam's oil fields have several.
4. **Score the weather.** For each grid point the model reads four things: how dry the air is, the wind, and the rain of the last 7 and 28 days. Ground above 4,000 m gets no score, because little grows there.

## Results

![Left: 56% of past fires fell on days scored 90 or more. Right: AUC for each of nine unseen years](docs/results.png)

The model compares **900 days with a satellite-seen fire** with **900 ordinary days at the same places** (2016 to 2024). Each year is scored by a model trained only on the other eight.

| Model | Fire day or ordinary day? | Harder test: days from the same weeks |
|---|---:|---:|
| **Logistic regression (used here)** | **0.867** | **0.667** |
| Random forest | 0.865 | 0.627 |
| Gradient boosting | 0.867 | 0.640 |

*AUC: 1 is perfect, 0.5 is guessing.* The simple model does as well as the others, holds up better on the harder test, and can say why it gave a score. Each input may only push the way physics says: dry air and wind raise the score, rain lowers it.

| Score | Level | Share of past fires |
|---|---|---:|
| 90 to 100 | Very high | 56% |
| 75 to 89 | High | 23% |
| 50 to 74 | Moderate | 16% |
| 0 to 49 | Low | 5% |

A score of 80 means the weather is more fire-prone than on 80 of 100 ordinary days.

### Why the season matters so much

![Average fires per month: 2,025 in March, 735 in April, 338 in February, almost none from June to September](docs/season.png)

*91% of the region's fires come from February to April (MODIS satellites, one count per 0.1° square and day).* So most of the score's skill is knowing the season. The harder test, against days from the same weeks, shows what is left without it: 0.667.

## Limitations

- **Weather, not ignition.** The score is not the chance that a fire will start. In one December week, places with fires scored barely higher than places without (AUC 0.53).
- **Heat is not always forest.** A satellite cannot tell a forest fire from a burning field. Some gas flares glow on fewer than five days and are still counted as fires.
- **Sikkim is thinly covered in training.** The fire archive starts at 88.5° E, so the state's western part is missing from it.
- **Clouds hide fires,** and small or short ones can fall between two passes.
- **Not an official warning.** This is a student project. For alerts, follow the [Forest Survey of India](https://fsi.nic.in/).

## How to run

```bash
pip install -r requirements.txt
python app.py                      # opens at http://localhost:7860
```

```bash
pip install pytest httpx
python -m pytest                   # the tests

pip install matplotlib pandas scipy scikit-learn
python tools/make_figures.py       # reports/ and the charts
node tools/take_pictures.mjs       # the app pictures, with the app running
```

<details>
<summary>Train the model again</summary>

Get a free [NASA FIRMS key](https://firms.modaps.eosdis.nasa.gov/api/map_key/). The scripts explain their inputs at the top.

```bash
pip install -r training/requirements.txt
python training/download_firms.py       # nine years of fires; waits when it reaches NASA's limit
python training/build_and_train.py      # weather, comparison of three models, model/model.json
```

</details>

<details>
<summary>Deploy as a Hugging Face Space</summary>

Create a Gradio Space and upload `app.py`, `requirements.txt`, `airsense/`, `model/` and `web/`. The Space's `README.md` needs this header at the top:

```yaml
---
title: AirSense Northeast India Fires
emoji: 🟧
colorFrom: yellow
colorTo: red
sdk: gradio
sdk_version: 6.34.0
python_version: '3.13'
app_file: app.py
pinned: false
---
```

</details>

## Data and credits

- Fires: [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov/). Satellite photo: [NASA GIBS](https://nasa-gibs.github.io/gibs-api-docs/) (VIIRS, NOAA-20)
- Weather: [Open-Meteo](https://open-meteo.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- State boundaries: [DataMeet India community](https://github.com/datameet/maps), CC BY 4.0, following the official Survey of India outline
- Place names: [GeoNames](https://www.geonames.org/), CC BY 4.0. Terrain: [Mapzen terrain tiles on AWS](https://registry.opendata.aws/terrain-tiles/)
- Map library: [MapLibre GL JS](https://maplibre.org/) (BSD). Font: Public Sans (SIL Open Font License)
- Layout ideas: [Algeria Fire Map](https://github.com/MoussaabBadla/algeria-fire-map), [World Wildfire Locator](https://github.com/nagix/world-wildfire-locator), [Zoom Earth](https://zoom.earth/). No code was copied.

## Author

**Aaradhya Sahu** · [github.com/aaradhya233](https://github.com/aaradhya233)
