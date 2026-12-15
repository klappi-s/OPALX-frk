"""Index completed captures using relative paths so the gallery travels with the run."""
import csv
import html
import json
from pathlib import Path
import re
import shutil


class CaptureGallery:
    def __init__(self, directory):
        self.directory = directory
        self.entries = {}
        self.last_serial = 0
        for path in directory.iterdir():
            self.index(path)
        script = Path(__file__).with_name("browser") / "capture-gallery.js"
        shutil.copyfile(script, directory / script.name)
        self.save()

    def index(self, path):
        snapshot = re.fullmatch(r"view-(\d+)-(\d+)\.png", path.name)
        recording = re.fullmatch(r"recording-(\d+)", path.name)
        if snapshot:
            step, serial = map(int, snapshot.groups())
            self.last_serial = max(self.last_serial, serial)
            if path.is_file() and path.stat().st_size:
                self.entries[serial] = {"id": path.name, "label": f"Snapshot {serial} · step {step}",
                                        "preview": path.name, "movies": None}
        elif recording:
            serial = int(recording[1])
            self.last_serial = max(self.last_serial, serial)
            manifest = path / "frames.csv"
            if not manifest.is_file() or not (path / "0000.png").is_file():
                return
            with manifest.open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            if not rows:
                return
            movies = {}
            for movie in path.glob("view*.webm"):
                match = re.fullmatch(r"view(?:-(\d+)fps)?\.webm", movie.name)
                if match and movie.is_file() and movie.stat().st_size:
                    movies[int(match[1] or 10)] = f"{path.name}/{movie.name}"
            label = f"Recording {serial} · steps {rows[0]['step']}–{rows[-1]['step']} · {len(rows)} frames"
            self.entries[serial] = {"id": path.name, "label": label, "preview": f"{path.name}/0000.png",
                                    "movies": movies}

    def save(self):
        self.history = [self.entries[key] for key in sorted(self.entries, reverse=True)]
        entries = html.escape(json.dumps(self.history), quote=True)
        page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>OPALX capture gallery</title><style>
body {{ max-width: 58rem; margin: 2rem auto; padding: 0 1rem; font: 16px system-ui,sans-serif; color: #17333e; }}
h1 {{font-size: 1.5rem;}}
</style><script defer src="capture-gallery.js"></script></head><body><h1>OPALX capture gallery</h1>
<opalx-capture-history entries="{entries}"></opalx-capture-history></body></html>
"""
        tmp = self.directory / "index.html.tmp"
        tmp.write_text(page, encoding="utf-8")
        tmp.replace(self.directory / "index.html")
