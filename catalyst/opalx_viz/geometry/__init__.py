"""Helpers for OPALX beamline geometry."""


def prefer_vtk_libraries():
    """Run a standalone geometry script with its Python wheel's native VTK libraries."""
    import os
    from importlib.util import find_spec
    from pathlib import Path
    import sys

    # Linux searches LD_LIBRARY_PATH before the ARM wheel's $ORIGIN RUNPATH.
    # Only change geometry processes. ParaView and Trame need their own VTK.
    search = os.environ.get("LD_LIBRARY_PATH")
    if not search or sys.platform != "linux":
        return
    spec = find_spec("vtkmodules")
    if not spec or not spec.origin:
        return
    modules = Path(spec.origin).parent
    if str(modules) == search.partition(os.pathsep)[0] or not (modules / "libvtkCommonCore.so").is_file():
        return

    # The loader reads the path at startup. Keep the venv interpreter, -I, -B and script arguments.
    env = dict(os.environ, LD_LIBRARY_PATH=str(modules) + os.pathsep + search)
    os.execve(sys.executable, [sys.executable, *sys.orig_argv[1:]], env)
