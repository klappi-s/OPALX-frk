# script-version: 2.0
"""OPALX bundled Catalyst entry point."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from opalx_viz.scene.controller import SceneController

scene = SceneController()
options = scene.options
catalyst_execute = scene.update
catalyst_finalize = scene.finalize
