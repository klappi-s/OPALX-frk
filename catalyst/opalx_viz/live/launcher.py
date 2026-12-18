"""Locate the ParaView installation and check the shared Live listener."""
import os
from pathlib import Path
import errno
import shutil
import socket


def paraview_executable(name="paraview"):
    override = os.environ.get("OPALX_PARAVIEW_EXECUTABLE")
    if override:
        if name == "paraview":
            return override
        sibling = Path(override).resolve().with_name(name)
        if sibling.is_file() and os.access(sibling, os.X_OK):
            return str(sibling)
    for item in os.environ.get("CATALYST_IMPLEMENTATION_PATHS", "").split(os.pathsep):
        if item:
            for parent in Path(item).resolve().parents:
                binary = parent / "bin" / name
                if binary.is_file() and os.access(binary, os.X_OK):
                    return str(binary)
    binary = shutil.which(name)
    if not binary:
        raise RuntimeError(f"Cannot find {name} alongside Catalyst. Add the matching ParaView bin directory to PATH.")
    return binary


def paraview_environment(executable):
    """Keep the simulation's MPI and Python settings out of ParaView children."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PMI_", "PMIX_", "OMPI_", "MPI_LOCAL"))
           and k not in ("LD_PRELOAD", "PYTHONHOME", "PYTHONPATH")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # Kitware binary distributions ship their own MPI and Catalyst. A system
    # MPI directory on LD_LIBRARY_PATH can otherwise override just one of them.
    binary = Path(executable).resolve()
    lib = binary.parent.parent / "lib"
    if (env.get("LD_LIBRARY_PATH") and binary.with_name(binary.name + "-real").is_file()
            and (lib / "libcatalyst.so").is_file()):
        env["LD_LIBRARY_PATH"] = str(lib) + os.pathsep + env["LD_LIBRARY_PATH"]
    return env


def listener_bound(port):
    # Probing with connect() would consume the connection intended for Catalyst.
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError as error:
            if error.errno == errno.EADDRINUSE:
                return True
            raise
    return False
