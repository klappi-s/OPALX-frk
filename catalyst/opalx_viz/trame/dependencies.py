"""Check the actual ParaView interpreter before starting a browser session."""
from importlib.util import find_spec
import json
import os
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


def check(packages=None):
    roots = [Path(p).resolve() for p in packages.split(os.pathsep) if p] if packages else []
    for root in roots:
        if not root.is_dir() or any((root / name).exists() for name in ("vtk.py", "vtkmodules", "paraview")):
            raise RuntimeError(f"Expected a Trame package directory without VTK or ParaView at {root}")
    # Some VTK modules import NumPy during initialization. Keep the site probe
    # independent of the bundle by passing an empty list when packages is unset.
    numpy = load_numpy(roots)
    import paraview
    from vtkmodules import vtkCommonCore
    if Path(vtkCommonCore.__file__).resolve().parent.parent != Path(paraview.__file__).resolve().parent.parent:
        raise RuntimeError(f"VTK at {vtkCommonCore.__file__} does not belong to ParaView at {paraview.__file__}")
    sys.path[:0] = list(map(str, roots))

    from importlib.metadata import version
    for name, major in (("trame", "3"), ("trame-vtk", "2"), ("trame-vuetify", "3")):
        if version(name).split(".")[0] != major:
            raise RuntimeError(f"Expected {name} {major}.x, found {version(name)}")
    from trame.app import get_server
    from trame.widgets import vtk, vuetify3
    from opalx_viz.trame.viewer import BeamViewer
    import trame, trame_vtk, trame_vuetify
    if packages:
        for module in (trame, trame_vtk, trame_vuetify):
            if not any(Path(module.__file__).resolve().is_relative_to(root) for root in roots):
                raise RuntimeError(f"Missing {module.__name__} in {packages}")
    return {"trame": trame.__file__, "numpy": numpy.__file__,
            "vtk": vtkCommonCore.__file__, "paraview": paraview.__file__}


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    info = target()
    if sys.argv[1] == "check":
        try:
            info.update(check(sys.argv[2] if len(sys.argv) > 2 else None))
        except Exception as error:
            sys.exit(str(error))
    print(json.dumps(info))
