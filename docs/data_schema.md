# Observation tables

CSV is UTF-8 with a header. JSON is UTF-8 with finite numbers, ordered arrays and
unique keys. `icus.io.read_csv` returns strings and can require named columns.
`read_observations` and `write_observations` validate the adjustment JSON.

A pixel pair is `[u, v]`, positive to the right and down. The centre of the
top-left pixel is `[0, 0]`. A full image of width W and height H has geometric
centre `[(W-1)/2, (H-1)/2]`. Registered clips use their saved reference
canvas and can have a principal point outside the source crop. An image
segment has shape `[2, 2]` in endpoint order. Coordinates and camera heights
in world space are in metres. Camera rotations are radians, and the tilt
SD of a structure group is in degrees. Numeric CSV suffixes `_px`, `_m`,
`_s`, `_ms`, `_deg` and `_pct` specify units. A bare relative SD is a
fraction.

## Single-image adjustment

Pass the following object to `icus.adjust.solve`.

| Key | Meaning |
|---|---|
| `c` | Principal point in image pixels. |
| `V` | Ordered vertical segments. |
| `H` | Ordered dictionary mapping horizontal group ID to `[segments, tilt_sd_deg]`. Each group describes one set of parallel lines. |
| `water` | Point ID to water-contact pixel. |
| `base` | `[point_a, point_b, length_m, sd_m]`. A zero length SD fixes the actual length while the endpoint image coordinates remain observations. |
| `survey` | Optional point IDs with local EN coordinates in metres. Each point must have a corresponding entry in `water`. |
| `objects` | Object IDs with `kind` and `px`. For `s` use upper, lower and water-contact pixels. For `c` use two silhouette pixels and the two water-contact tangencies. For `horizontal` use two horizontal endpoints and the water contact underneath the first endpoint. For `width` use left and right endpoints and the water contact underneath their midpoint. |
| Object options | `size` is an optional known dimension in metres. `family` groups repeat objects by a common dimension. `sd` and `dev` are log-size standard deviations for the dimension and individual deviations. `angle` and `angle_sd` are the horizontal object's azimuth and its SD in radians. `water` can refer to a shared water point by ID. |
| Optional priors | `vtilt` assigns a tilt SD in degrees to vertical-line indices. `pp` is principal-point SD in pixels. `slope` is the SD of each slope component in m/m. `meta` is focal centre ± one SD in pixels, given as its two endpoints. `prior` gives triples of parameter index, nominal value and SD in parameter units. |

`standard_deviations` accepts weights as SDs for `S` (structure, px), `O`
(object, px), `W` (water contact, px), `M` (survey coordinate, m) and `P`
(unitless multiplier for normalized priors). The returned fit uses local
right, forward and up axes, with the origin on the surface beneath the
camera. The first eight entries of `fit.x` are log focal, depression, roll,
log height, two principal-point offsets, and two components of slope.
`fit.C` uses the same parameter order. Check `diagnostics["solved"]` before
using a candidate. For level water, pass the fitted parameter vector and
principal point to `Camera.from_single_fit` for metric sampling.

## Registered adjustment and Kamishizu tables

`adjustment.json` uses schema `icus.registered/1`.

| Key | Meaning |
|---|---|
| `clips` | Ordered list of clip records. `r` is the clip ID. `pp` is the principal point in pixels. `focal_group` specifies which clips share a log focal parameter. `focal_scale` maps nominal group focal length to canvas pixels. |
| Clip `xy`, `uv`, `points` | Baseline endpoint offsets from the study's local EN origin (m), original baseline pixels, and numeric endpoint IDs. The adopted fit uses the corresponding `baseline_px` row. The original baseline order is left to right in the source reading. |
| Clip `V`, `H`, `obj` | Original ordered structure and repeat-object readings used to initialize the fit. Vertical marks have `number` and `points`. Horizontal groups are `[tilt_sd_deg, marks]`. A repeated vertical object's three pixels are upper, lower and water contact. |
| Clip `lines` | Inspection line ID to its two canvas endpoints. |
| Clip `map_group` | Clips sharing a group ID share a map-coordinate error component. `map_sd_m` is the SD of the independent component and the shared component. |
| `edge_px`, `baseline_px`, `repeat_px` | Adopted R3 canvas observations, ordered by clip, then by observation in the clip. Edges are vertical first, then horizontal groups in JSON order. The RF510 rereads are adopted for the objective. Starting azimuths use the original drawn segments. |
| `edge_sd_px`, `shift_sd_m` | SD per normalized edge. Clip offsets from their shared reference use the E, N, height SD triplet. |
| `vertical_principal_point_clip`, `vertical_principal_point_sd_px` | Optional clip whose vertical principal point is allowed to move around the initial value. |
| `pairs` | Clip pairs with scene, wide and portrait IDs, a 3×3 map from wide reference canvas to portrait reference canvas, and two portrait columns `x_ends_px`. `position_sd_m` applies to each E, N and height difference and `horizon_sd_px` to each horizon row difference. Match and reference identifiers are zero-based frames, with a signed time difference in seconds. |

The registered fit returns `camera_parameters` by clip, in order E, N,
height, yaw, depression, roll, focal length, principal point u and v.
`camera_factors` propagate the shared parameter covariance into these
nine quantities. `fit.values` and `fit.sd` begin with the inspection lines
in clip/line order. `fit.factor` is the nominal covariance factor and
`fit.scale = sqrt(max(1, RSS/df))` is the SD expansion factor.

| File | Columns or fields |
|---|---|
| `clips.csv` | `clip`, `scene`, `local_reference_frame`, `public_reference_frame`, `public_pts_ms`, `transform`. M2 is similarity, M3 rotation and M4 rotation plus scale. |
| `image_observations.csv` | `clip`, `kind`, `id`, `frame`, `public_frame`, `initial_u_px`, `initial_v_px`, `adopted_u_px`, `adopted_v_px`. On RF510 the structure reading's initial columns here are the reread pixels in the earlier canvas, before transfer. The separate initialization geometry is in `adjustment.json`. |
| `checks.json` | Plate endpoint pixels, plate reading SD by clip and nominal length (m), inspection endpoints, local road edge and baseline EN offsets, slope (%) and downhill bearing (degrees clockwise from north). The road edge is ordered along-road with positive cross-road distance toward the opposite side. The slope check uses the saved road-band frame for the baseline pivot and the R3 camera frame for camera coordinates, preserving the legacy finite-slope calculation. |
| `box_tracks.csv` | Clip ID `rf`, `frame`, `public_frame`, elapsed `t_s`, `x_px`, `y_px`. The two selected tracks contain 40 and 51 frames. |
| `streak_readings.csv` | Clip ID `rf`, inspection `line` and per-line `streak` IDs, then distances and times at endpoints `a` and `b`. Distances are along the metric STI from the line's first endpoint. Seconds use the STI time origin. |
| `reference_*.csv/json` | Frozen comparison values from the archived Kamishizu calibration and streak readings (Section 4). They contain fitted quantities, uncertainty, length, slope bias and velocity. The reproduction reads them only for comparison. Blank velocity statistics indicate no readable streaks for that line. |

## Virtual street

`design.json` contains the base street solids and observation coordinates for four camera
views. `K` has focal lengths and principal point in pixels, `R` maps world
vectors into the camera, and `C` is the camera centre in the street's
metric frame. `grid` lists the true positions of the validation endpoints
and their visibility. Each cell contributes two 1 m segments in stored
order. Within a view, `lines` contains ideal image segments and optional
`noise_key` endpoint aliases, `points` contains projected baseline endpoints,
`baselines.B2` defines the two IDs and true length, `vertical` lists the
vertical edge IDs, and `specs` lists ordered horizontal groups by H and V set.
The example renderer loads the rotated solids for the oblique roadside view
from `examples/street_scene.json`.

`conditions.csv` identifies view, horizontal/vertical set, pixel SD, baseline,
and archived block ID. V2, V6 and Vall use 2, 6 and 24 vertical edges,
respectively. `reference.csv` contains the first five saved repetitions,
with zero-based inspection `segment`, metric estimate, signed error,
absolute and relative SD, 5% and 10% adoption flags, fit validity, competing
minimum flag, minimum group p value and common-visibility flag. NaN means a
quantity was unavailable in the archived synthetic experiment. Longer replays can use the
`reference_conditions.csv` archive of 100-trial condition counts.

The view order in `design.json` is the seed index. Repetition starts at 1.
The synthetic replay spawns three children from
`SeedSequence([design.seed, view_index, repetition])` and uses the first two
PCG64 streams for independent standard-normal draws on points and edges.
Point IDs sort lexically. Edge endpoints sort lexically as coordinate pairs
rounded to nine decimal places, after resolving aliases. The third stream is
reserved by the archived design.

### Ground control point conditions (Section 3.5, Figures 7 and S5)

The files below are in `paper/data/synthetic/gcp_conditions/`. The pool
codes distinguish the presence of near-side control points and the depth
of the far-side points.

| Pool | Near side | Far side |
|---|---|---|
| NB | Included | All depths |
| NF | Included | Building front |
| B | Excluded | All depths |
| F | Excluded | Building front |

The building-front pool extends from the smallest far-side x coordinate to
that coordinate plus `front_width_m`, including both boundaries.
Figures 7 and S5 use the 2.5 m design. Text S5.4 also compares 1.0 and
4.5 m in NF and F. In NB and B, 2.5 m labels the main design and far-side
membership uses all depths.

| File | Columns |
|---|---|
| `pools.csv` | `view`, `pool` and `front_width_m` identify the condition. `point_index` and `point_id` identify the candidate within a view. `side` is `camera` or `opposite`. `x_m` and `y_m` are true water-plane coordinates. `u_px` and `v_px` are their ideal image coordinates. `opposite_count` and `opposite_x_span_m` describe the members on the far side. |
| `layouts.csv` | One row per `view`, `pool`, `front_width_m`, `design` and zero-based `layout_id`. `point_indices` and `point_ids` are space-separated sequences in selected order. `point_count` is their size. `image_area_px2` is the convex hull area in the image. `good_min_area_px2` is the selection threshold for `H4-good`. `ground_hull_area_m2` and `ground_hull_vertices` describe the four-point hull on the water plane. `covered_cells` counts common cell centers inside or on the hull, `covered_fraction` divides that count by 28, and `farthest_cell_center_m` is the distance from the farthest outside center to the hull, or zero if all centers are covered. Blank diagnostics are inapplicable. |
| `success_counts.csv` | `view`, `pool`, `front_width_m`, `method` and `coordinate_sd_m` identify each condition. `fitter` records the selected homography fit or ICUS structural-edge set. `trials` and `successes` are the archived 1,000-trial denominator and count. `trials_first_100` and `successes_first_100` give the prefix for that same fitter. |
| `across_h7_directions.csv` | One-based `trial` and row-major coefficients `m11` through `m33` of the archived unscaled ICUS transform for the roadside transverse view. These are fitted synthetic direction-only inputs from H7 horizontal groups and V6 vertical edges at 1 px reading SD. They precede the noisy baseline and the length test. |

`H(4)` uses the `H4-best` layout, `H(all)` uses `Hall`, and `ICUS` uses
the farthest ideal image pair (`ICUS-H7`). The archive of layouts also
includes sampled four-point layouts (`H4-good`), the selected eight-point
layout where available (`H8-best`) and the two-point layout for H2
(`ICUS-H2`). A trial succeeds if all 56 common 1 m segments map to
the water plane with at most 10% absolute relative length error.
`H_dlt` is normalized direct linear transformation. `H_img` and
`H_world` minimize residuals in the image and on the water plane,
respectively. The full comparison selects the largest success count,
breaking ties in that order. The short check uses the fitter selected
for the full archived sample.
