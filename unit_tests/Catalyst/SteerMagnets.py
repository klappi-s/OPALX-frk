# script-version: 2.0
"""Edit the actual ParaView scalar properties for a group and a single bend."""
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
    if info.cycle == 2:
        controls.GetProperty("Magnet1").SetData(-0.25)
        controls.GetProperty("Magnet2").SetData(0.75)
    elif info.cycle == 3:
        controls.GetProperty("Magnet1").SetData(0.125)
        controls.GetProperty("Magnet2").SetData(sys.float_info.max)
