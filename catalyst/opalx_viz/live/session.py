"""Exchange complete metadata files between rank zero and the Live client."""
import json


def pause_at(session):
    """Read the optional initial pause requested by the input deck."""
    path = session / "pause-at" if session else None
    return path.read_text().strip() if path and path.is_file() else ""


def read_json(path):
    return json.loads(path.read_text())


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value))
    temporary.replace(path)
