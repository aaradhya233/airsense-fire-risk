# Earlier versions (kept for the record)

- `airsense_fire.ipynb`: the first two versions of the project, with their figures.
- `fire_rf_model_v2.pkl`, `fused_fire_weather.csv`: the model and data the app used until December 2026.

These numbers should not be quoted. The old model was tested on 12 points, and five of its nine inputs
(vegetation, aerosol, elevation, drought, land cover) were simulated differently for fire and non-fire
points, so its AUC of 0.958 mostly measured that difference.
