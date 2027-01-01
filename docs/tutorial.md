# Practice with a synthetic flooded street

From the release checkout, generate the files and open the video.

```sh
python -B examples/make_example.py --out practice
python -B app/run_tool.py --video practice/example.mp4
```

The generator renders the paper's oblique roadside view (Figure 3b) at
1920 × 1080, including the rotated building footprints.
The four-second video contains 120 frames at 30 fps. Its synthetic surface
pattern moves along the inspection line at 1.00 m/s.
For a screen-independent reference, see [the design truth](../examples/truth.json).

The generator places `project.json` in `practice/example.mp4_STIV/` with the
media fingerprint for that run. The accompanying
[example project template](../examples/example_project.json) contains the
same annotations. Open that template with the generated video only when no
project is already saved beside it.

## Calibrate and inspect the grid

1. Open **Calibration**. The example has six vertical edges (V6), three wall
   groups with two horizontal edges each (H7), and two waterline points
   spanning 4.00 m (B2). The coordinates come from the synthetic design
   without added reading noise.
2. Select **Run calibration**. The screen reports roughly 1228.74 px focal
   length and 1.650 m height above water. The 1 m grid appears over the frame.
3. To annotate your own fixed-view video, construct the observations on the
   first frame. For each structural edge, drag along the edge or click its
   two endpoints. Put parallel horizontal edges from one wall face of one
   building in each group. Give every other wall face its own group, even
   when its edges look parallel. Use long edges with a large vertical
   separation on faces seen obliquely, where their projections clearly
   converge. The projected horizontal edges of a head-on wall remain
   parallel and leave the horizon position undetermined, even when the
   edges are long and easy to see. Use building corners or columns for
   vertical edges.
4. Use **Set first point** and **Set second point** for the waterline baseline,
   then enter its length. With no drawing tool active, drag a drawn endpoint
   to refine it. Review the image-reading and baseline uncertainties before
   running calibration.

## Read velocity

1. Open **Flow velocity** and select **Line 1**. The line should measure
   approximately 5.000 m. With the saved uncertainty settings, its length SD
   is approximately 0.137 m (2.74%), and it passes both decision levels.
2. Use frames 1 to 120 and choose **Create space–time image**. Distance
   increases to the right and time increases down the image. You can switch
   on **Enhance contrast**.
3. Match two points on one bright streak. For example, pick its crest near
   0.95 m at 0.50 s and 3.45 m at 3.00 s. The browser should report about
   +1.00 m/s, generally within ±0.03 m/s when reading this clear streak at
   those locations. Reversing the inspection line reverses the sign of the
   velocity. For several readings the app also shows their median.
4. Under **Output**, select **Save project and CSV**. The workspace contains
   `project.json` and `icus_measurements.csv`. The CSV includes one record
   per streak and one record for each line without a reading. Its first two
   lines are citation comments. The JSON starts with a `citation` object.

The length SD represents calibration inputs held to the specified uncertainty
model, with inspection endpoints fixed. Read several streaks to assess the
spread of manual readings. The reported length precision criterion is distinct
from the spread of velocities from different streaks.

To practice calibration only, open `practice/example.png` and draw the
observations on the same raster. Space–time sampling requires a video.

## Exercise — merge three walls into one group

Generate a separate practice project or save the correct grouping before
starting. In **Calibration**, use the selector beside each horizontal edge
to move the four edges from **Wall 2** and **Wall 3** into **Wall 1**. Run
calibration again, then read the group p value under **Calibration** and the
length under **Flow velocity**. Use the same exact input coordinates and the
same uncertainties (1 px reading SD, 0.02 m baseline length SD and 0.5°
horizontal group tilt SD) for both fits.

| Grouping | Horizontal group p values | Inspection length | Error from 5.000 m | Decisions |
|---|---|---:|---:|---|
| One group per wall | 1.0000 for each of the three walls | 5.0000 m | 0.0000 m (0.00%) | Pass at 5% and 10% |
| All six edges in Wall 1 | 3.84 × 10⁻¹⁴² | 5.0388 m | +0.0388 m (+0.78%) | Fail at 5% and 10% |

The merged group fails the 0.01 group test. Its length relative SD is 4.11%,
and both decisions fail because they also require group consistency.

In this oblique view the length error of the merged fit happens to be small.
Do not read that as permission to merge walls. In the paper's transverse and
in-lane forward views, the same merging reduced the number of successful
trials from 100 and 97 to 2 out of 100 (Section 3.2). The group test is what
reveals the problem from the image alone, so keep one group per wall face.
