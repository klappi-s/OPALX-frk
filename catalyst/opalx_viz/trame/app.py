"""Browser entry point launched by pvpython."""
import sys
from pathlib import Path
import errno
import os
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from opalx_viz.trame.dependencies import bundle, check


def load_viewer(session):
    packages = os.getenv("OPALX_TRAME_PYTHONPATH")
    source = "OPALX_TRAME_PYTHONPATH" if packages else "ParaView site packages"
    try:
        if "--opalx-bundle" in sys.argv:
            sys.argv.remove("--opalx-bundle")
            source = "OPALX bundle"
            packages = bundle(Path(__file__).resolve().parents[2])
        paths = check(packages)
        print(f"Trame source: {source}. Interpreter: {sys.executable}. Modules: {paths}", flush=True)
    except Exception as error:
        message = (f"Cannot load Trame from {source} {packages or ''}: {error}. "
                   "Check OPALX_TRAME_PYTHONPATH and the selected pvpython.")
        (session / "startup-error").write_text(message)
        sys.exit(message)


if __name__ == "__main__":
    session = Path(os.environ["OPALX_LIVE_SESSION"])
    load_viewer(session)
    from trame.app import get_server
    from opalx_viz.trame.viewer import BeamViewer
    server = get_server(client_type="vue3")
    viewer = BeamViewer(server, session, os.getenv("OPALX_LIVE_PROXY_XML"))
    port = int(os.environ["OPALX_WEB_PORT"])
    try:
        server.start(host="127.0.0.1", port=port, open_browser=False,
                     show_connection_info=False, timeout=0)
    except OSError as error:
        if error.errno != errno.EADDRINUSE:
            raise
        message = f"Browser port {port} is already in use. Choose another SERVICE_PORT or use 0 for automatic allocation."
        (viewer.session / "startup-error").write_text(message)
        sys.exit(message)
