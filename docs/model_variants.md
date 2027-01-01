# Observation models behind the common adjustment

Both replays call `icus.adjust.solve`. They minimize a vector of whitened
residuals through the same SciPy least-squares function, use the same
pinhole rotation and calibrate metric lengths from water-plane intersections.
The release includes the two observation builders that produced the
paper's saved results.

| | Archived synthetic experiment (Section 3) | Archived Kamishizu calibration R3 (Section 4) |
|---|---|---|
| Observations | Vertical edges, grouped horizontal edges and water contact pixels. The block uses B2 and its fixed length. The single-image builder also supports surveyed points, known dimensions and repeat objects. | Eight clips, 57 edges, local map baselines, repeats of unknown size, within-clip inspection endpoints, and three pairs with position, height and horizon ties. Plate and box coordinates serve as downstream checks. |
| Unknowns | Log focal, depression, roll, log height, baseline point/bearing and group azimuth/tilt. Optional survey, object and prior inputs add variables. | Five log focal lengths, common EN/height and clip shifts, clip yaw/depression/roll, local baseline offsets, azimuth/tilt groups, clip-specific shared object dimensions and per-object geometry, and one principal-point offset. |
| Weights | Structural and water reading SD 1 px in V1 and the horizontal group tilt SD 0.5°. Baseline length is exact in the simulated blocks. | The fit uses measured edge SDs, 2.5 px for the image baseline and water contact, 2 px for repeat endpoints, 0.5° for group tilt, and 0.03 for repeat log-size deviations. Map errors are whitened in blocks with shared and independent components of 0.15 m each. Global position/height shifts have SD 2 m/0.2 m. Ties have 0.02 m position and height SD and 2 px horizon SD. |
| Initial values | 800 and 1800 px, plus Eqs. (4)–(8) when a finite candidate exists. | 450, 850, 1500 and 2600 nominal px. A map baseline provides a starting range and bearing. The legacy starting geometry uses earlier stabilized readings and the objective uses the adopted R3 readings. |
| Stopping and selection | 300 evaluations per start, `ftol=1e-10`, `xtol=1e-10`, `gtol=1e-8`. Select minimum RSS among converged, interior and full-rank candidates. Test competing valid minima by RSS and camera parameters. | 500 evaluations per start, `ftol=1e-10`, `xtol=1e-11`, `gtol=1e-9`. Select minimum RSS among converged, physically valid, full-rank candidates with positive residual degrees of freedom and forward intersections for inspection lines. Bound status is reported separately. The R3 solution is interior and all four starts agree. |
| Uncertainty and use | Nominal covariance propagated to lengths. Admission uses corrected group tests and 5% and 10% relative-SD limits. For HX, the archive stores length and error, and leaves the prediction SD unavailable. | Nominal covariance factor with optional RSS-based expansion. The Kamishizu analysis compares line relative SDs against 5% and 10% and reports the cross-clip fit. The single-image group test was omitted for these tied clips as stated in Text S6.4. |

## Reading the paper alongside the code

- Section 2.6 describes one weighted adjustment. Each replay fits its full observation vector jointly. R3 uses correlated local-map coordinates and finite SDs on paired camera differences. These are the specific observation choices behind the general description in §2.6 and the tie widths in Text S6.4. The code forms some differences in prediction-minus-observation order. Their squares and the covariance calculation are unchanged by that sign choice.
- Text S2 names the 800 and 1800 px starts. The archived synthetic experiment also tries the closed-form start. The choice of successful start is part of the saved numerical procedure.
- The registered variant uses the associated field parameterization for scale, including height in metres. The single-image model uses log height and can use a scalar known baseline or object size. These variants yield the reported K1 and V1 values through the common entry point.
