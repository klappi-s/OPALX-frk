"""Laboratory z–x projection of the static lattice and the selected bunch frame."""
import base64
import math
from pathlib import Path

from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkIOImage import vtkPNGWriter
from vtkmodules.vtkIOXML import vtkXMLMultiBlockDataReader
from vtkmodules.vtkRenderingCore import (vtkActor, vtkDataSetMapper, vtkRenderer,
                                        vtkRenderWindow, vtkWindowToImageFilter)

from opalx_viz.rendering.geometry import BACKGROUND, element_colours, field_string, rgb
from opalx_viz.trame.trails import transform


def frame_position(source):
    """Project the local point (0, 0, 0) using OPALX's lab = R @ (local - origin)."""
    frame = transform(source) if source is not None else None
    if frame is None:
        return None
    origin, rotation = frame
    x, _, z = -(rotation @ origin)
    return [float(z), float(x)] if math.isfinite(z) and math.isfinite(x) else None


def lattice_projection(model, defaults, hidden_types):
    """Render once with parallel projection. Bounds describe the PNG edges in lab metres."""
    if not model or not Path(model).is_file():
        return None
    reader = vtkXMLMultiBlockDataReader()
    reader.SetFileName(str(model))
    reader.Update()
    leaves = reader.GetOutput().NewIterator()
    leaves.InitTraversal()
    blocks = []
    coils = set()
    while not leaves.IsDoneWithTraversal():
        leaf = leaves.GetCurrentDataObject()
        if leaf and leaf.IsA("vtkDataSet") and leaf.GetNumberOfPoints():
            kind = field_string(leaf, "element_type")
            coil = field_string(leaf, "coil_group")
            if kind not in hidden_types and (not coil or coil not in coils):
                blocks.append((kind, leaf))
                if coil:
                    coils.add(coil)
        leaves.GoToNextItem()
    if not blocks:
        return None

    palette = element_colours([{"type": kind} for kind, _ in blocks], defaults)
    if any(not kind for kind, _ in blocks):
        palette[""] = "#667984"
    renderer = vtkRenderer()
    renderer.SetBackground(*BACKGROUND)
    for kind, leaf in blocks:
        mapper = vtkDataSetMapper()
        mapper.SetInputData(leaf)
        mapper.ScalarVisibilityOff()
        actor = vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        colour = rgb(palette[kind])
        prop.SetColor(*colour)
        prop.LightingOff()
        if field_string(leaf, "display_part") == "face":
            prop.SetOpacity(.22)
        else:
            prop.SetLineWidth(1.5)
            prop.EdgeVisibilityOn()
            prop.SetEdgeColor(*colour)
        renderer.AddActor(actor)

    xmin, xmax, ymin, ymax, zmin, zmax = renderer.ComputeVisiblePropBounds()
    if not all(math.isfinite(v) for v in (xmin, xmax, ymin, ymax, zmin, zmax)) or xmin > xmax:
        return None
    x, y, z = (xmin + xmax)/2, (ymin + ymax)/2, (zmin + zmax)/2
    span = max(xmax - xmin, zmax - zmin, 1e-6)
    metres_per_pixel = span / 1200
    width = max(32, math.ceil((zmax - zmin) / metres_per_pixel) + 4)
    height = max(32, math.ceil((xmax - xmin) / metres_per_pixel) + 4)
    depth = max(span, ymax - ymin, 1.)
    camera = renderer.GetActiveCamera()
    camera.SetPosition(x, ymax + depth, z)
    camera.SetFocalPoint(x, y, z)
    camera.SetViewUp(1, 0, 0)
    camera.ParallelProjectionOn()
    camera.SetParallelScale(height * metres_per_pixel / 2)
    renderer.ResetCameraClippingRange()

    window = vtkRenderWindow()
    try:
        window.SetOffScreenRendering(1)
        window.SetSize(width, height)
        window.AddRenderer(renderer)
        window.Render()
        image = vtkWindowToImageFilter()
        image.SetInput(window)
        image.ReadFrontBufferOff()
        writer = vtkPNGWriter()
        writer.SetInputConnection(image.GetOutputPort())
        writer.WriteToMemoryOn()
        writer.Write()
        png = base64.b64encode(vtk_to_numpy(writer.GetResult())).decode("ascii")
    finally:
        window.Finalize()
    dz, dx = width * metres_per_pixel / 2, height * metres_per_pixel / 2
    return {"bounds": [z - dz, z + dz, x - dx, x + dx], "image": "data:image/png;base64," + png,
            "legend": palette}
