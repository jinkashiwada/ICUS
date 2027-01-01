"""Fixed-raster media input adapted from the v2 local workspace."""

import hashlib
from pathlib import Path

import av
import numpy as np
from PIL import Image

VIDEO = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
IMAGE = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


class Media:
    def __init__(self, path):
        self.path = Path(path).expanduser().absolute()
        ext = self.path.suffix.lower()
        self.stat = self.path.stat()
        if not self.path.is_file() or ext not in VIDEO | IMAGE or self.stat.st_size > 2 * 1024**3:
            raise ValueError("Choose a supported image or video up to 2 GiB.")
        checksum = hashlib.sha256()
        with self.path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                checksum.update(block)
        self.id = checksum.hexdigest()
        self.kind = "image" if ext in IMAGE else "video"
        self.rotation = 0
        if self.kind == "image":
            with Image.open(self.path) as image:
                self.width, self.height = image.size
                image.verify()
            self.times = [0.0]
        else:
            self.width, self.height, self.times, self.rotation = self.video_info()
        if min(self.width, self.height) < 2 or self.width * self.height > 40_000_000:
            raise ValueError("Raster must be at least 2 × 2 and at most 40 million pixels.")
        self.verify()

    def video_info(self):
        with av.open(str(self.path)) as container:
            if not container.streams.video:
                raise ValueError("The file does not contain a video stream.")
            stream = container.streams.video[0]
            stream.thread_count = 2
            if stream.sample_aspect_ratio not in (None, 0, 1):
                raise ValueError("Render the video with square pixels before opening it.")
            width, height = stream.width, stream.height
            times, rotations = [], set()
            for frame in container.decode(stream):
                if frame.pts is None or frame.time_base is None:
                    raise ValueError("The video is missing decoded frame timestamps.")
                rotations.add(getattr(frame, "rotation", 0) % 360)
                times.append(float(frame.pts * frame.time_base))
        if not times or any(b <= a for a, b in zip(times, times[1:])):
            raise ValueError("Video timestamps must strictly increase.")
        if len(rotations) != 1 or not rotations <= {0, 90, 180, 270}:
            raise ValueError("Render the video with a fixed orientation first.")
        rotation = rotations.pop()
        if rotation in (90, 270):
            width, height = height, width
        return width, height, [t - times[0] for t in times], rotation

    def gray_frames(self, start, end):
        self.verify()
        with av.open(str(self.path)) as container:
            stream = container.streams.video[0]
            stream.thread_count = 2
            for index, frame in enumerate(container.decode(stream)):
                if index < start:
                    continue
                if index > end:
                    break
                image = frame.to_ndarray(format="gray")
                yield index, np.rot90(image, self.rotation // 90)

    def descriptor(self):
        return dict(id=self.id, name=self.path.name, width=self.width, height=self.height,
                    kind=self.kind, times=self.times, reference=0)

    def verify(self):
        stat = self.path.stat()
        if (stat.st_mtime_ns, stat.st_size) != (self.stat.st_mtime_ns, self.stat.st_size):
            raise ValueError("The media file changed. Reopen it before continuing.")
