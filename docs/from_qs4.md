# From QS4 to ICUS

1. In QS4, select a contiguous set of valid frames that can be held in one
   camera view. Render the selected transformations onto a fixed raster, with
   the chosen reference frame as the first frame of the resulting video. Make
   separate videos for separate reference rasters. If the useful reference
   frame is inside a longer clip, select a continuous interval beginning there
   or perform stabilization with the first frame as its reference.
2. Keep the source-to-output frame and timestamp record. Check that each
   output timestamp preserves the elapsed time between source frames and
   that each inspection line lies inside valid image support throughout its
   selected interval. Use a square-pixel fixed-orientation MP4. Apply any
   stabilization transforms during rendering.
3. Open the rendered video in ICUS. The first decoded frame is the reference.
   Place all observations on its raster. If QS4 cropped, shifted or resized
   the image, express the principal point in those same output coordinates.
   Enter it under **Principal point and uncertainties** if it differs from
   the raster centre.
4. Enter structural edges and a baseline, run calibration, and inspect the
   grid. Under **Flow velocity**, choose the valid frame range and read streaks
   on the space–time image. Save the project and CSV in **Output**.

ICUS reads the timing of the rendered video. QS4 transform tables, per-frame
validity masks and support polygons stay with the QS4 records. Check validity
in QS4 before measuring near black borders or across replacement frames.
