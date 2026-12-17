"""Start one local ParaView desktop and wait for its Live listener before OPALX tracks."""
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from opalx_viz.live.launcher import listener_bound, paraview_executable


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
    script = Path(__file__).resolve().with_name("startup.py")
    env.update(OPALX_LIVE_SESSION=str(session), OPALX_LIVE_PROFILES=str(script.parents[2]))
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
        sys.exit(f"ParaView desktop startup failed. {error}")
