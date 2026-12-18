"""Prepare or validate the VTM overlay once, before ParaView opens it."""
import argparse
from pathlib import Path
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
    parser.add_argument("--hints", type=Path)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    if args.from_json:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from opalx_viz.geometry import prefer_vtk_libraries
        prefer_vtk_libraries()
        from opalx_viz.geometry.converter import main
        command = [str(args.from_json), "--illustrated", "--out", str(args.model)]
        if args.style:
            command.extend(["--style", str(args.style)])
        if args.hints:
            command.extend(["--hints", str(args.hints)])
        main(command)
    check_blocks(args.model)
