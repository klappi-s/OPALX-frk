"""Prepare or validate the VTM overlay once, before ParaView opens it."""
import argparse
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET


def check_blocks(path):
    root = ET.parse(path).getroot()
    if root.get("type") != "vtkMultiBlockDataSet":
        raise ValueError(f"Expected a VTK multiblock geometry in {path}")
    for dataset in root.iter("DataSet"):
        name = dataset.get("file")
        if name and not (path.parent / name).is_file():
            raise FileNotFoundError(path.parent / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-json", type=Path)
    parser.add_argument("--style", type=Path)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    if args.from_json:
        converter = Path(__file__).with_name("element_positions.py")
        command = [sys.executable, converter, args.from_json, "--out", args.model]
        if args.style:
            command.extend(["--style", args.style])
        subprocess.run(command, check=True)
    check_blocks(args.model)
