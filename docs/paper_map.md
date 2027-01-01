# Numerical code and paper map

References use the numbering of the accompanying article and its Supporting Information.

| Equation or result | Function or entry point |
|---|---|
| (1) Camera rotation | `icus.camera.rot`, `Camera.rotation` |
| (2)–(3) Water-plane mapping and metric length | `icus.camera.ground`, `Camera.water`, `water_length` |
| (4)–(6) Vanishing points, horizon and focal length | `icus.camera.vanishing_point`, `horizon`, `closed_start` |
| (7)–(8), Text S1 Scale from a baseline, a dimension or cylinder tangencies | `icus.camera.baseline_height`, `dimension_height`, `closed_start` |
| (9) Local spatial resolution | `icus.camera.distance_per_pixel` |
| (10) Horizon shift sensitivity | `icus.uncertainty.horizon_shift_bias` and the water mapping used in the length Jacobian. |
| (11), §2.6 Weighted adjustment | `icus.adjust.solve` and the single-image and registered observation builders |
| (12), §2.7 Covariance and admissibility | `icus.uncertainty.covariance`, `length_sd`, `propagate`, `network`, `accept` |
| (13), §2.8 Metric STI sampling and trend velocity | `icus.sti.sample_line`, `projective_fraction`, `velocity` |
| (14), Text S4 (S8) and (S9) | `icus.uncertainty.slope_bias_first_order`, `level_from_sloped`, `slope_magnification`, `registered_slope_bias` |
| Chapter 3 and Figure 4 design, 1 px B2 blocks | `paper/run_synthetic.py` |
| §3.5, Figure 7, Text S5.4 and Figure S5 Ground control point conditions | `paper/run_gcp_conditions.py` replays Figure 7. `paper/data/synthetic/gcp_conditions/success_counts.csv` includes the Figure S5 counts and the front-depth sensitivity values. |
| §3.5, Figure 8 Synthetic velocity distributions | `icus.sti` provides metric sampling and streak-to-velocity functions. The bundled synthetic scripts cover geometry and lengths. |
| Figures 9 and S6a, Text S6.3 Kamishizu site and input observations | `paper/data/kamishizu/`, documented in the [data schema](data_schema.md). |
| §4.4, Figures 10 and S6b, Text S6.4 Registered camera fit and line geometry | `paper/run_kamishizu.py` K1–K2 replays the adopted R3 fit, the common reference for the calibration stages in Figure S7 and Table S4. |
| §4.5, Figure 10 and Text S6.5 Plate dimension ratios and uncertainties | `paper/run_kamishizu.py` K3 |
| Text S6.6 Calibration history | [Kamishizu calibration record](../paper/records/kamishizu_calibration_record.md) |
| Text S6.8 and Table S5 Slope bias | `paper/run_kamishizu.py` K4 |
| §4.6, Figure 11, Text S6.7, Figure S8 and Table S5 Streak and line velocities | `paper/run_kamishizu.py` K5 uses the streak coordinates in `paper/data/kamishizu/streak_readings.csv`. |
| Worked examples in §2.5, §3.4 and Text S4 | `paper/run_equations.py` E1 |

From the checkout, use an existing Python with NumPy and SciPy.

```sh
export PYTHONPATH=src
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
python -B -m unittest discover -s tests
python -B paper/run_kamishizu.py --regression kamishizu.csv --line-table line_table.csv
python -B paper/run_synthetic.py
python -B paper/run_synthetic.py --full-check --regression synthetic.csv
python -B paper/run_gcp_conditions.py
python -B paper/run_gcp_conditions.py --full
python -B paper/run_equations.py
```

The numerical reference environment was Python 3.9.6, NumPy 2.0.2 and
SciPy 1.13.1 on macOS. The default synthetic command runs five repeats of
main/H7/V6 at 1 px with B2. The full check covers the first five repetitions
of each available H1–H7 or HX block with V2, V6 and Vall in the four views
at the same noise and baseline. `--repeats` can raise the replay to 100.
The bundled per-segment references cover the first five. A 100-repeat run also
checks the saved condition counts. The V1 archive comparison uses a relative
tolerance of 1e-9 in the reference environment and 1e-5 in other environments,
matching the public virtual checks across numerical library builds. Adoption
flags, fit decisions, and counts require exact agreement. Use the reference
environment for the full archive replay at the archived precision. The field
runs start from stabilized reading coordinates, with the adoption of the
stabilization models recorded in the clip table.

The Figure 7 replay starts from the saved synthetic point layouts, camera
design and unscaled ICUS direction matrices. It generates image and map
coordinate errors, fits the homographies, applies the ICUS baseline
scale and scores the 56 common segments for each trial. The default
uses the first 100 trials with the archived Figure 7 fitters. With
`--full`, the replay uses all 1,000 trials and selects the homography
with the most successes for each condition.

