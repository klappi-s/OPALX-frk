"""Supervise the loopback service for one OPALX Live session on rank zero."""
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from opalx_viz.live.launcher import listener_bound, paraview_environment, paraview_executable


def ports(mode, requested):
    # trame binds its own HTTP port, including port zero. Only choose the Catalyst
    # port here. Keep it distinct even if the kernel picks the requested HTTP port.
    if mode == "TRAME":
        with socket.socket() as internal:
            internal.bind(("127.0.0.1", 0))
            port = internal.getsockname()[1]
            if port != requested:
                return requested, port
            with socket.socket() as alternate:
                alternate.bind(("127.0.0.1", 0))
                return requested, alternate.getsockname()[1]

    # pvserver needs a known port for the independent desktop client.
    with socket.socket() as public, socket.socket() as internal:
        public.bind(("127.0.0.1", requested))
        internal.bind(("127.0.0.1", 0))
        return public.getsockname()[1], internal.getsockname()[1]


def stop(process):
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=4)
    except ProcessLookupError:
        process.wait()
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def finish_trame(session, process):
    """Allow long recordings to finish while FFmpeg continues to report progress."""
    progress = session / "captures" / "encoding.progress"
    (session / "finish").touch()
    while True:
        before = progress.stat().st_mtime_ns if progress.is_file() else None
        try:
            process.wait(timeout=15)
            return
        except subprocess.TimeoutExpired:
            if not progress.is_file() or progress.stat().st_mtime_ns == before:
                return


def host(session, mode, requested, wait, owner, xml=None):
    public, internal = ports(mode, requested)
    (session / "port").write_text(str(internal))
    executable = paraview_executable("pvpython" if mode == "TRAME" else "pvserver")
    env = paraview_environment(executable)
    if mode == "TRAME":
        app = Path(__file__).resolve().parents[1] / "trame/app.py"
        args = [executable, "--no-mpi", "--force-offscreen-rendering", app]
        env.update(OPALX_LIVE_SESSION=str(session), OPALX_WEB_PORT=str(public), OPALX_WAIT_FOR_CLIENT=str(wait))
        if xml:
            env["OPALX_LIVE_PROXY_XML"] = xml
        else:
            env.pop("OPALX_LIVE_PROXY_XML", None)
    else:
        args = [executable, "--bind-address=127.0.0.1", f"--server-port={public}",
                "--force-offscreen-rendering"]
        endpoint = f"cs://127.0.0.1:{public} (arm Catalyst Live on port {internal})"

    stopping = False

    def shutdown(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    log = session / "service.log"
    with log.open("a") as output:
        if mode == "TRAME" and not env.get("OPALX_TRAME_PYTHONPATH"):
            # Probe site packages in a separate interpreter. A partial import must
            # not contaminate the fallback when the site installation is incomplete.
            probe = [args[0], "--no-mpi", "--disable-registry", app.with_name("dependencies.py"), "check"]
            result = subprocess.run(probe, env=env, capture_output=True, text=True, timeout=30)
            if result.returncode:
                print(f"Checking OPALX bundle. Site packages unavailable. {result.stderr.strip()}", file=output, flush=True)
                args.append("--opalx-bundle")
        process = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=output,
                                   stderr=subprocess.STDOUT, start_new_session=True)
    try:
        started = False
        deadline = time.monotonic() + 55
        while not stopping and os.getppid() == owner:
            if process.poll() is not None:
                if started and mode == "PVSERVER" and process.returncode == 0:
                    # A single-client pvserver normally exits when its desktop disconnects.
                    return
                raise RuntimeError(f"{mode} exited with status {process.returncode}. See {log}")
            if not started:
                listening = ((session / "web-ready").exists() if mode == "TRAME"
                             else listener_bound(public))
                if listening:
                    if mode == "TRAME":
                        bound_port = int((session / "web-ready").read_text())
                        endpoint = f"http://127.0.0.1:{bound_port}"
                    (session / "endpoint").write_text(endpoint + "\n")
                    print(f"OPALX {mode}: {endpoint}", flush=True)
                    started = True
                    deadline = time.monotonic() + wait
                elif time.monotonic() >= deadline:
                    raise RuntimeError(f"Service startup timed out. See {log}")
            if started and not (session / "ready").exists():
                client = ((session / "client-ready").exists() if mode == "TRAME" else listener_bound(internal))
                if client or time.monotonic() >= deadline:
                    (session / "ready").touch()
            time.sleep(.05)
    finally:
        if mode == "TRAME" and process.poll() is None and (session / "web-ready").exists():
            finish_trame(session, process)
        stop(process)


if __name__ == "__main__":
    session, mode, port, wait, owner, *xml = sys.argv[1:]
    try:
        host(Path(session), mode, int(port), int(wait), int(owner), *xml)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        with (Path(session) / "service.log").open("a") as log:
            print(error, file=log)
        sys.exit(f"OPALX {mode}: {error}")
