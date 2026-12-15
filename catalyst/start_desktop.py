"""Start one local ParaView desktop and wait for its Live listener before OPALX tracks."""
import errno
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time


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


def start(session, steering_xml=None):
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise RuntimeError("ParaView autostart requires a local desktop display on MPI rank zero.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    (session / "port").write_text(str(port))
    # The desktop is a separate application, outside the OPALX MPI job.
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PMI_", "PMIX_", "OMPI_", "MPI_LOCAL"))
           and k not in ("LD_PRELOAD", "PYTHONHOME", "PYTHONPATH")}
    script = Path(__file__).resolve().parent / "profiles/opalx_live.py"
    env.update(OPALX_LIVE_SESSION=str(session), OPALX_LIVE_PROFILES=str(script.parent))
    if steering_xml:
        env["OPALX_LIVE_PROXY_XML"] = str(steering_xml)
    else:
        env.pop("OPALX_LIVE_PROXY_XML", None)
    log = session / "paraview.log"
    with log.open("w") as output:
        process = subprocess.Popen([paraview_executable(), "--no-splash", f"--live={port}",
                                    f"--script={script}"], stdin=subprocess.DEVNULL, stdout=output,
                                   stderr=subprocess.STDOUT, env=env, start_new_session=True)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"ParaView exited during startup. See {log}")
            if (session / "ready").exists() and listener_bound(port):
                print(f"ParaView Live listening on localhost:{port}. Session log: {log}", flush=True)
                return
            time.sleep(.05)
        raise RuntimeError(f"Timed out waiting for the ParaView Live listener. See {log}")
    except BaseException:
        # Binary distributions can start a second GUI process. Both belong to
        # this launcher's private process group. Clean up even if the wrapper exited.
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=3)
        except ProcessLookupError:
            pass
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        raise


if __name__ == "__main__":
    try:
        start(Path(sys.argv[1]), *sys.argv[2:])
    except (OSError, RuntimeError) as error:
        sys.exit(f"PARAVIEW_AUTOSTART: {error}")
