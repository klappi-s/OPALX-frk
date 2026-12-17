"""Browser entry point launched by pvpython."""
import sys
from pathlib import Path
import errno
import os
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trame.app import get_server
from opalx_viz.trame.viewer import BeamViewer

if __name__ == "__main__":
    server = get_server(client_type="vue3")
    viewer = BeamViewer(server, Path(os.environ["OPALX_LIVE_SESSION"]), os.getenv("OPALX_LIVE_PROXY_XML"))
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
