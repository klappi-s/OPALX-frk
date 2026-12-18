# script-version: 2.0
"""Drive the real scalar steering proxy for the RF group and analytic-field regression."""
import argparse
import sys

from paraview import catalyst

parser = argparse.ArgumentParser(add_help=False)
parser.add_argument("--ippl-steering-dir", required=True)
args, _ = parser.parse_known_args(catalyst.get_args())
sys.path.insert(0, args.ippl_steering_dir)
from ippl_steering import create_scalar_controls

options = catalyst.Options()
controls = create_scalar_controls()


def catalyst_execute(info):
    # Stage a mixed phase without confirmation, then explicitly select its first member's value.
    if info.cycle == 2:
        controls.GetProperty("RF1").SetData(1.0)
    elif info.cycle == 3:
        controls.GetProperty("RF1").SetData(0.1 * 3)
        controls.GetProperty("RF1Apply").SetData(1)
    elif info.cycle == 4:
        controls.GetProperty("RF1").SetData(0.4)
        controls.GetProperty("RF2").SetData(2.5)
    elif info.cycle == 5:
        controls.GetProperty("RF1").SetData(0.8)
        controls.GetProperty("RF2").SetData(float("nan"))
