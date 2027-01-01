"""Generate a 1920 × 1080 practice image, a 4 s video and its v2 workspace."""

import argparse
import hashlib
import json
from pathlib import Path
import time

import av
import numpy as np

from render_street import render

HERE = Path(__file__).resolve().parent
DESIGN = HERE.parent / "paper/data/synthetic/design.json"
FPS = 30
FRAMES = 120
SPEED = 1.0
LINE_XY = np.array([[0, -2.0], [0, 3.0]])
RIDGES = np.array([-3.25, -2.85, -2.12, -1.55, -0.65, 0.54, 1.28, 2.75, 3.46])


def project(camera, xyz):
    local = (np.asarray(xyz) - camera["C"]) @ np.asarray(camera["R"]).T
    pixel = local @ np.asarray(camera["K"]).T
    return (pixel[..., :2] / pixel[..., 2:3]).tolist()


def inputs(scene, design):
    camera = scene["camera"]
    view = design["views"][scene["view"]]
    base = view["baselines"]["B2"]
    ids = base["point_ids"]
    points = [dict(id=key, number=i, frame=0, xy=view["points"][key]["uv"])
              for i, key in enumerate(ids, 1)]
    groups = next(row["groups"] for row in view["specs"] if (row["h"], row["v"]) == ("H7", "V6"))
    coordinates = {edge["id"]: edge["uv"] for edge in view["lines"]}
    marks = [dict(id=key, number=i, kind="edge", role="vertical",
                  parallel=False, enabled=True, frame=0, points=coordinates[key])
             for i, key in enumerate(view["vertical"]["V6"], 1)]
    for wall, edges in enumerate(groups, 1):
        for key in edges:
            marks.append(dict(id=key, number=len(marks) + 1, kind="edge", role="horizontal",
                              parallel=True, enabled=True, frame=0, points=coordinates[key],
                              horizontal_group=f"Wall {wall}"))
    line_world = np.c_[LINE_XY, [scene["water_z_m"]] * 2]
    line = project(camera, line_world)
    project_doc = dict(schema="gcp-stiv-1", mediaKind="video",
                       video=dict(id="generated-at-open", name="example.mp4", width=camera["width"],
                                  height=camera["height"], frameCount=FRAMES),
                       points=points, scales=[], pointPair=ids,
                       lines=[dict(id="line-1", number=1, frame=0, a=line[0], b=line[1], conversion="water", slopes=[])],
                       start=0, end=FRAMES - 1, velocityMode="water", velocityScale=None, results=[], samplingVersion=2,
                       water=dict(version=1, options=dict(baselineA=ids[0], baselineB=ids[1],
                                                         baselineLengthM=round(base["length_m"], 12), baselineSdM=0.02,
                                                         readingSdPx=1.0, tiltSdDeg=0.5),
                                  marks=marks, result=None))
    truth = dict(view=scene["view"], vertical_set="V6", horizontal_set="H7", baseline_set="B2",
                 focal_px=camera["K"][0][0], height_m=camera["C"][2]-scene["water_z_m"],
                 length_m=float(np.linalg.norm(LINE_XY[1] - LINE_XY[0])), velocity_m_s=SPEED,
                 frame_width=camera["width"], frame_height=camera["height"], frame_count=FRAMES,
                 fps=FPS, baseline_m=round(base["length_m"], 12), baseline_point_ids=ids,
                 line_world_m=line_world.tolist(), line_image_px=line,
                 tracking_example=dict(crest_y_at_zero_m=-1.55, frames_zero_based=[15, 90], distance_from_line_start_m=[0.95, 3.45]))
    return project_doc, truth


def animate(still, water_pixels, destination):
    xs, ys, x, y = water_pixels
    contrast = np.clip((2.75 - np.abs(x)) / 0.65, 0, 1) * np.clip((7 - y) / 1.5, 0, 1)
    static = np.asarray(still)
    colors = static[ys, xs].astype(float)
    # Suppress static ripples in the stripe band so that its moving peaks
    # are easy to read while preserving the rendered scene outside that band.
    background = colors * (1 - 0.86 * contrast[:, None]) + [84, 103, 105] * (0.86 * contrast[:, None])
    with av.open(str(destination), "w", options={"movflags": "+faststart"}) as output:
        stream = output.add_stream("libx264", rate=FPS, options={"preset": "fast", "crf": "20"})
        stream.width, stream.height = still.size
        stream.pix_fmt = "yuv420p"
        stream.codec_context.thread_count = 2
        for index in range(FRAMES):
            carrier = y - SPEED * index / FPS + 0.09 * np.sin(2.2 * x)
            crest = np.zeros_like(carrier)
            for ridge in RIDGES:
                crest += np.exp(-0.5 * ((carrier - ridge) / 0.063) ** 2)
            frame = static.copy()
            frame[ys, xs] = np.clip(background + crest[:, None] * contrast[:, None] * [106, 112, 112], 0, 255)
            for packet in stream.encode(av.VideoFrame.from_ndarray(frame, format="rgb24")):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New directory for generated media and workspace")
    args = parser.parse_args()
    start = time.perf_counter()
    scene = json.loads((HERE / "street_scene.json").read_text(encoding="utf-8"))
    project_doc, _ = inputs(scene, json.loads(DESIGN.read_text(encoding="utf-8")))
    args.out.mkdir(parents=True, exist_ok=True)
    still_path, video_path = (args.out / name for name in ("example.png", "example.mp4"))
    workspace = args.out / "example.mp4_STIV"
    if any(path.exists() or path.is_symlink() for path in (still_path, video_path, workspace)):
        parser.error("Use a fresh output directory to protect the existing example.")
    still, water_pixels = render(scene)
    still.save(still_path)
    animate(still, water_pixels, video_path)
    project_doc["video"]["id"] = hashlib.sha256(video_path.read_bytes()).hexdigest()
    workspace.mkdir()
    write(workspace / "project.json", project_doc)
    print(f"{still_path.stat().st_size:,} bytes PNG, {video_path.stat().st_size:,} bytes MP4, "
          f"{time.perf_counter() - start:.1f} s elapsed")


if __name__ == "__main__":
    main()
