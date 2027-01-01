"""Run the ICUS measurement workspace on the loopback interface."""

import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import re
import shutil
from threading import Lock
from urllib.parse import urlsplit
from uuid import uuid4
import webbrowser

import av

from media import Media
from measurement import calibrate, line_results, read_streaks, sample_sti
from workspace import Workspace, citation

WEB = Path(__file__).resolve().with_name("web")
STATIC = {"/": "index.html", "/app.js": "app.js", "/canvas.js": "canvas.js", "/styles.css": "styles.css"}


class LocalServer(ThreadingHTTPServer):
    request_queue_size = 32
    daemon_threads = True

    def __init__(self, port=0, startup=None):
        super().__init__(("127.0.0.1", port), Handler)
        self.startup = startup
        self.workspaces = {startup.token: startup} if startup else {}
        self.lock = Lock()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    def same_host(self):
        return self.headers.get("Host") == urlsplit(self.server.url).netloc

    def send_json(self, value, status=200):
        body = json.dumps(value, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.same_host():
            return self.send_error(403)
        path = urlsplit(self.path).path
        try:
            if path in STATIC:
                return self.stream(WEB / STATIC[path])
            if path == "/api/startup":
                startup = self.server.startup
                return self.send_json(dict(citation=citation(), media=startup.descriptor() if startup else None))
            if path.startswith("/media/"):
                return self.stream(self.server.workspaces[path[7:]].media.path)
            self.send_error(404)
        except (KeyError, FileNotFoundError):
            self.send_error(404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def stream(self, path):
        size = path.stat().st_size
        first, last = 0, size - 1
        range_header = self.headers.get("Range")
        if range_header:
            found = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header)
            if found and found[1]:
                first = int(found[1])
                last = min(last, int(found[2])) if found[2] else last
            elif found and found[2]:
                first = max(0, size - int(found[2]))
            else:
                return self.send_error(416)
            if first > last or first >= size:
                return self.send_error(416)
        self.send_response(206 if range_header else 200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(last - first + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        if range_header:
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with path.open("rb") as stream:
            stream.seek(first)
            if not range_header:
                return shutil.copyfileobj(stream, self.wfile)
            remaining = last - first + 1
            while remaining:
                data = stream.read(min(remaining, 65536))
                if not data:
                    break
                self.wfile.write(data)
                remaining -= len(data)

    def do_POST(self):
        path = urlsplit(self.path).path
        origin = self.headers.get("Origin")
        if not self.same_host() or origin not in (None, self.server.url) or self.headers.get("Sec-Fetch-Site") in ("same-site", "cross-site"):
            return self.send_json({"error": "Use the local ICUS page."}, 403)
        if self.headers.get_content_type() != "application/json":
            return self.send_json({"error": "Send a JSON object."}, 415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 32_000_000:
                raise ValueError("Invalid request size.")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("Send a JSON object.")
            self.send_json(self.route(path, payload))
        except (ValueError, TypeError, KeyError, OSError, av.error.FFmpegError) as error:
            self.send_json({"error": str(error)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def route(self, path, payload):
        if path == "/api/open-media":
            workspace = Workspace(Media(payload["path"]), payload.get("projectPath"))
            with self.server.lock:
                self.server.workspaces[workspace.token] = workspace
            return workspace.descriptor()
        workspace = self.server.workspaces[payload["token"]]
        media = workspace.media
        if path == "/api/velocity":
            with self.server.lock:
                sti = workspace.sti[payload["sti"]]
            return dict(readings=read_streaks(sti, payload["readings"]))
        project = workspace.prepare(payload["project"])
        result = project["water"].get("result")
        if path == "/api/water":
            return calibrate(project, media)
        if path == "/api/lines":
            return dict(lines=line_results(project, media, result))
        if path == "/api/sti":
            line = next((value for value in project["lines"] if value["id"] == payload["line"]), None)
            if line is None:
                raise ValueError("Choose an inspection line.")
            sti = sample_sti(media, project, line, result)
            key = uuid4().hex
            with self.server.lock:
                # Only the latest image's numeric axes are needed for reading.
                workspace.sti = {key: {field: sti[field] for field in ("times", "distanceM", "imageDistancePx")}}
            formatted = {**sti, "id": key}
            for field in ("pixels", "contrast"):
                formatted[field] = base64.b64encode(sti[field]).decode("ascii")
            return formatted
        if path == "/api/workspace/save":
            with self.server.lock:
                return workspace.save(project, payload["revision"])
        raise ValueError("Unknown ICUS operation.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, help="Video or still image to open")
    parser.add_argument("--project", type=Path, help="Optional initial v2 project for the specified media")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if args.project and not args.video:
        parser.error("--project requires --video")
    startup = Workspace(Media(args.video), args.project) if args.video else None
    with LocalServer(args.port, startup) as server:
        print(server.url, flush=True)
        if not args.no_browser:
            webbrowser.open(server.url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
