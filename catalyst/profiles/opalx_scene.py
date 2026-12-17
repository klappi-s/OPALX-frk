"""Compatibility import for existing external pipeline.py scripts."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opalx_viz.scene.controller import SceneController as Scene
