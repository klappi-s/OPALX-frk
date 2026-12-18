"""Resolve the NumPy installation for the ParaView interpreter."""
from importlib.util import find_spec
import json
from pathlib import Path
import sys
import sysconfig


def target():
    return {"python": sys.version.split()[0], "abi": sysconfig.get_config_var("SOABI"),
            "platform": sysconfig.get_platform()}


def bundle(resources):
    manifest = resources / "python-dependencies.json"
    record = json.loads(manifest.read_text()).get("trame") if manifest.exists() else None
    if not record:
        raise RuntimeError("No Trame bundle. Build with OPALX_INSTALL_TRAME=ON or set OPALX_TRAME_PYTHONPATH.")
    current = target()
    for key in ("abi", "platform"):
        if record[key] != current[key]:
            raise RuntimeError(f"Trame requires {record[key]}, but pvpython uses {current[key]}. "
                               "Rebuild with OPALX_PVPYTHON_EXECUTABLE set to this pvpython.")
    return str((resources / record["path"]).resolve())


def load_numpy(roots=None):
    """Prefer ParaView's NumPy. A minimal ParaView can use the matching OPALX bundle."""
    if find_spec("numpy") is None:
        if roots is None:
            roots = [bundle(Path(__file__).resolve().parents[2])]
        # Only expose the fallback during this import. The Catalyst process must
        # keep its own VTK and must not inherit the browser's other packages.
        original = sys.path[:]
        try:
            sys.path.extend(map(str, roots))
            import numpy
        finally:
            sys.path[:] = original
    else:
        import numpy
    return numpy
