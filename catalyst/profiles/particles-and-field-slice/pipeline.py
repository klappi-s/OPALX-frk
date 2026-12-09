# script-version: 2.0
"""OPALX particles-and-field-slice scene."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from opalx_scene import Scene

scene = Scene("particles-and-field-slice", particles=True, field=True)
options = scene.options
catalyst_execute = scene.update
catalyst_finalize = scene.finalize
