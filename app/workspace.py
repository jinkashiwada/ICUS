"""Open and save v2 projects, retaining fields outside the public workflow."""

import csv
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from icus.io import read_json, write_json
from measurement import line_results


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "gcp-stiv-1"


def citation():
    # Keep all outputs tied directly to the two literal citation lines in CFF.
    lines = (ROOT / "CITATION.cff").read_text(encoding="utf-8").splitlines()
    index = lines.index("message: |-")
    return dict(software=lines[index + 1].strip(), paper=lines[index + 2].strip())


def empty_project(media):
    return dict(schema=SCHEMA, mediaKind=media.kind, video=dict(
        id=media.id, name=media.path.name, width=media.width, height=media.height,
        frameCount=len(media.times) if media.kind == "video" else None),
        points=[], scales=[], lines=[], pointPair=[], start=0, end=len(media.times) - 1,
        velocityMode="water", velocityScale=None, water=dict(version=1, marks=[], options={}, result=None),
        results=[], samplingVersion=2)


def merge(previous, current):
    if isinstance(previous, dict) and isinstance(current, dict):
        value = deepcopy(previous)
        for key, item in current.items():
            value[key] = merge(value.get(key), item)
        return value
    return deepcopy(current)


def restore_number_types(previous, current):
    """Keep untouched numbers used by legacy provenance checks on JSON reload."""
    numeric = (int, float)
    if type(previous) in numeric and type(current) in numeric:
        if previous == current or float(previous) == float(current):
            return previous
    if isinstance(previous, dict) and isinstance(current, dict):
        return {key: restore_number_types(previous.get(key), value) for key, value in current.items()}
    if isinstance(previous, list) and isinstance(current, list):
        by_id = {item["id"]: item for item in previous if isinstance(item, dict) and isinstance(item.get("id"), str)}
        values = []
        for index, value in enumerate(current):
            if isinstance(value, dict) and isinstance(value.get("id"), str):
                old = by_id.get(value["id"])
            else:
                old = previous[index] if index < len(previous) else None
            values.append(restore_number_types(old, value))
        return values
    return current


def write_project(path, project):
    with NamedTemporaryFile(dir=path.parent, prefix=".save-", delete=False) as stream:
        temporary = Path(stream.name)
    write_json(temporary, project)
    temporary.replace(path)


class Workspace:
    def __init__(self, media, project_path=None):
        self.media = media
        self.token = uuid4().hex
        self.folder = media.path.with_name(media.path.name + "_STIV")
        self.project_path = self.folder / "project.json"
        if self.folder.is_symlink() or self.project_path.is_symlink():
            raise ValueError("The workspace must not be a symbolic link.")
        self.sti = {}
        self.project, self.revision = self.read()
        if project_path is not None:
            if self.revision is not None:
                raise ValueError("A saved workspace already exists. Open the media without a separate project path.")
            template = read_json(Path(project_path).expanduser())
            if template.get("video", {}).get("id") == "generated-at-open":
                expected = empty_project(media)["video"]
                if any(template["video"].get(key) != expected[key] for key in ("name", "width", "height", "frameCount")):
                    raise ValueError("The example project and media do not match.")
                template["video"]["id"] = media.id
            self.validate(template)
            self.project = template

    def validate(self, project):
        if project.get("schema") != SCHEMA or project.get("video", {}).get("id") != self.media.id:
            raise ValueError("The v2 project does not match this media file.")
        if not all(isinstance(project.get(field), list) for field in ("points", "scales", "lines")):
            raise ValueError("The v2 project is missing its observations.")

    def prepare(self, project):
        self.validate(project)
        if project.get("water") is None:
            project["water"] = {}
        water = project["water"]
        water.setdefault("options", {})
        water.setdefault("marks", [])
        return project

    def read(self):
        if not self.project_path.exists():
            return empty_project(self.media), None
        project = read_json(self.project_path)
        self.validate(project)
        return project, sha256(self.project_path.read_bytes()).hexdigest()

    def descriptor(self):
        return dict(self.media.descriptor(), url=f"/media/{self.token}", token=self.token,
                    project=self.prepare(deepcopy(self.project)), revision=self.revision)

    def save(self, project, expected):
        self.media.verify()
        self.validate(project)
        previous, revision = self.read()
        if expected != revision:
            raise ValueError("The saved project changed. Reopen it before saving.")
        project = restore_number_types(previous, project)
        water = project.get("water") or {}
        result = water.get("result")
        prior = (previous.get("water") or {}).get("result")
        if prior is not None and result is not None:
            merged = merge(prior, result)
            # A legacy result remains in place for the old reader. The public
            # time-series path uses only the new single-image 'icus' data.
            if result.get("icus") and not prior.get("icus"):
                merged["legacyBeforePublicCalibration"] = prior
            project["water"]["result"] = merged
        rows = line_results(project, self.media, result)
        references = citation()
        project = {"citation": references, **{key: value for key, value in project.items() if key != "citation"}}
        for line in project["lines"]:
            if line["id"] in rows:
                line["icusUncertainty"] = rows[line["id"]]
            elif "icusUncertainty" in line:
                line["icusUncertainty"] = None
        self.folder.mkdir(exist_ok=True)
        csv_path = self.folder / "icus_measurements.csv"
        if csv_path.is_symlink():
            raise ValueError("The CSV destination must not be a symbolic link.")
        self.write_csv(csv_path, project, rows, references)
        write_project(self.project_path, project)
        self.project = project
        self.revision = sha256(self.project_path.read_bytes()).hexdigest()
        return dict(project=project, revision=self.revision, folder=str(self.folder), csv=str(csv_path))

    @staticmethod
    def write_csv(path, project, rows, refs):
        with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", newline="", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(f"# {refs['software']}\n# {refs['paper']}\n")
            writer = csv.writer(stream)
            writer.writerow(("line", "length_m", "length_sd_m", "relative_sd", "decision", "pass_5_percent",
                             "pass_10_percent", "interior", "full_rank", "unique_solution", "min_corrected_p",
                             "streak", "start_distance_m", "end_distance_m", "start_time_s", "end_time_s", "velocity_m_s"))
            for line in project["lines"]:
                row = rows.get(line["id"], {})
                conditions = row.get("conditions", {})
                prefix = [line["number"], row.get("lengthM"), row.get("sdM"), row.get("relativeSd"), row.get("decision"),
                          row.get("accept5"), row.get("accept10"), conditions.get("interior"), conditions.get("full_rank"),
                          conditions.get("distinct_solution"), conditions.get("group_p")]
                readings = (line.get("icusReadings") or [None]) if row.get("lengthM") else [None]
                for index, streak in enumerate(readings, 1):
                    fields = [index, streak["a"]["distanceM"], streak["b"]["distanceM"], streak["a"]["time"],
                              streak["b"]["time"], streak["velocity"]] if streak else [None] * 6
                    writer.writerow(prefix + fields)
        temporary.replace(path)
