#!/usr/bin/env python3
"""Run the same standalone geometry converter that OPALX uses before Live starts."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "catalyst"))
from opalx_viz.geometry.converter import main

if __name__ == "__main__":
    main()
