# ICUS

<p align="center"><img src="demo.gif" width="720" alt="ICUS demo"></p>

The only calibration inputs are vertical edges, groups of horizontal edges
on individual wall faces, and one known length between two waterline points.
This animation was generated from the bundled synthetic street (guardrail not drawn) using
`examples/make_demo.py`.
The example uses noise-free projected observations, and ± denotes the
predicted standard deviation for a reading uncertainty of 1 pixel.

ICUS (Image Calibration Guided by Urban Structure) measures lengths on a
level water surface in fixed-view urban flood video when four ground control
points are unavailable. It uses vertical and grouped horizontal structural
edges and a single known length between two waterline points. Inspection-line
lengths let you turn streak slopes in space–time images into signed surface
velocities.

## What is included

| Path | Contents |
|---|---|
| `src/icus/` | Camera geometry, weighted adjustment, uncertainty, and metric space–time sampling |
| `app/` | Local browser workspace for one fixed-view clip or a still image |
| `examples/` | Synthetic street generator, example observations and exact design values |
| `paper/` | Archived reading coordinates and scripts to reproduce the paper's numerical results |

The author does not redistribute the Kamishizu video, which is absent from
this repository and identified in the paper's Open Research section. The
Kamishizu materials here consist of coordinates read from frames of that
video, lengths, and numerical results.

## Install and run

From this directory, create an environment and install the numerical
library. The reference environment for the paper is Python 3.9.6 with NumPy
2.0.2 and SciPy 1.13.1. Other tested versions reproduce the main results.
Numerical differences can be on the order of one part per million. The checks
below use the tolerances given under **Reproduce the paper**.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install "numpy==2.0.2" "scipy==1.13.1"
python -m pip install .
```

On Windows, activate the environment with `.venv\Scripts\activate`.
The browser workspace and generator were exercised on Python 3.12 with
PyAV 16.1.0 and Pillow 13.0.0. Install PyAV and Pillow in the environment
that runs the app. The PyAV build must include the libx264 encoder to
generate the example.

```sh
python -m pip install av Pillow
python -B examples/make_example.py --out practice
python -B app/run_tool.py --video practice/example.mp4
```

The app serves on the local loopback interface and opens your browser.
Run it without `--video` to enter a local file path in **Open media**.
Use a fixed-view, square-pixel H.264 MP4 for browser playback. For a photo,
open a still image and use the calibration page. Stop the local server with
Ctrl+C. See the [tutorial](docs/tutorial.md) for calibration, the 1 m grid,
inspection lines, streak reading and saving.

## Paper methods and scope

The app uses the single-image structure and baseline model in Sections 2.3–2.6.
Each horizontal group contains only parallel edges on one wall face of one building.
It displays the propagated length standard deviation and Section 2.7
decisions for each line. It samples the video at equal water-plane distances
and uses decoded frame times for the Section 2.8 velocity calculation.
The same library handles registered multi-clip adjustment with shared
parameters and inter-clip observations. Use the library and `paper/` for that
workflow. The [paper map](docs/paper_map.md) links equations and results to their
implementations.

For a handheld recording, first create a clip stabilized to a single
reference raster. Follow the [QS4 handoff](docs/from_qs4.md) before annotating.

The app assumes a level water surface and a fixed pinhole camera. The fit and
its uncertainty depend on the reliability of the chosen directions, the
group-tilt allowance and the image and baseline readings. A line that passes
the criteria can still have a systematic error when the assumptions fail.
Section 5.4 discusses practical limits. Velocity also depends on tracing
a coherent water-surface streak and on preserving the source timing.

## Reproduce the paper

Run these commands from the source checkout after installing the library.
The public tests check the Kamishizu numerical comparisons at a relative
tolerance of 1e-6. Virtual checks use 1e-5 for the tested numerical values and
exact agreement for trial counts and decisions. They cover the main H7 and
H3 blocks at 1 pixel and a forward H2 stress case, where the numerical check
covers admitted lines and the adoption check covers the entire saved sample.
The per-segment archive contains the first five trials per block. Saved
success totals use 100 trials per block.

Test discovery also runs the archive checks. The V1 archive check uses a
relative tolerance of 1e-9 in the reference environment and 1e-5 in other
environments. The latter matches the public virtual checks and allows for
small differences in the fit and the propagated standard deviations across
numerical library builds. Decisions and counts require exact agreement in
either environment.

```sh
python -B -m unittest discover -s tests
python -B paper/run_kamishizu.py --line-table line_table.csv
python -B paper/run_synthetic.py --vertical V6 --view main --horizontal H7
python -B paper/run_gcp_conditions.py
python -B paper/run_gcp_conditions.py --full
python -B paper/run_equations.py
```

The ground control point replay compares the first 100 trials per condition
with the archive. Use `--full` for all 1,000 trials per condition in Figure 7.
The line table contains the Kamishizu results in Table S5. Text S6.6 refers to
the [Kamishizu calibration record](paper/records/kamishizu_calibration_record.md).

See the [paper map](docs/paper_map.md) for the reference environment's thread
settings and the full synthetic archive replay.

## Cite and license

Please cite both the software and the paper when you use ICUS. The
[citation file](CITATION.cff), app footer, project JSON and measurement CSV
carry the references. Replace the pending DOI markers when the identifiers
are assigned.

> Software: Kashiwada, J. (2027). ICUS (version 1.0.0). DOI: pending.  
> Paper: Kashiwada, J. (in preparation). ICUS: Image Calibration Guided by Urban Structure for Evaluating Water Surface Velocity from Urban Flood Videos with Insufficient Ground Control Points. DOI: pending.

Jin Kashiwada's affiliations in the paper are listed below.

- Department of Civil Engineering, Faculty of Science and Technology, Tokyo University of Science, Noda, Chiba, Japan
- Research Center for Multi-Hazard Urban Disaster Prevention, Research Institute for Science and Technology, Tokyo University of Science, Noda, Chiba, Japan

ICUS uses the [MIT License](LICENSE). NumPy and SciPy use BSD licenses, Pillow
uses the HPND license, and PyAV uses a BSD license. The bundled codecs of a
PyAV distribution and the separately installed browser are subject to their
own licenses. The example generator uses libx264 through PyAV.

## Contact

Jin Kashiwada (jin.kashiwada@rs.tus.ac.jp)
