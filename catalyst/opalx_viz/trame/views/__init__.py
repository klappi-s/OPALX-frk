"""Choose a remote view without changing installed scripts."""
import os
from importlib.util import find_spec

mode = os.getenv("OPALX_TRAME_VIEW", "auto").lower()
if mode not in ("auto", "jpeg", "native"):
    raise ValueError("OPALX_TRAME_VIEW must be auto, jpeg or native")
jpeg_view = mode == "jpeg" or (mode == "auto" and find_spec("paraview.modules.vtkPVClientWeb") is None)

if jpeg_view:
    from . import jpeg as web
else:
    from trame.widgets import paraview as web
