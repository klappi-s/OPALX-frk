"""Remote views for the ParaView installations without vtkPVClientWeb."""
import base64
import math

from trame.app import get_server
from trame_client.widgets.core import HtmlElement
from vtkmodules.vtkIOImage import vtkJPEGWriter
from vtkmodules.vtkImagingCore import vtkImageExtractComponents


class VtkRemoteView:
    """Send the current ParaView camera image to a trame pane, keeping the data on the server."""

    def __init__(self, view, **_):
        self.view = view
        self.state = get_server().state
        self.key = "jpeg_image_" + view.GetGlobalIDAsString()
        self.state[self.key] = ""
        self.visible = False
        self.writer = vtkJPEGWriter()
        self.writer.WriteToMemoryOn()
        self.writer.SetQuality(88)
        HtmlElement("opalx-pane", raw_attrs=[f':image="{self.key}"'],
                    v_on_interact=(self.interact, "[$event]"))

    def interact(self, event):
        kind, dx, dy = event
        if not all(math.isfinite(v) for v in (dx, dy)):
            return
        if kind == "size":
            self.visible = min(dx, dy) > 0
            if not self.visible:
                return
            scale = min(1, 1600 / dx, 1200 / dy)
            self.view.ViewSize = [max(2, round(v * scale)) for v in (dx, dy)]
        else:
            camera = self.view.GetActiveCamera()
            if kind == "rotate":
                camera.Azimuth(-180 * dx)
                camera.Elevation(180 * dy)
                camera.OrthogonalizeViewUp()
            elif kind == "zoom":
                scale = math.exp(max(-1, min(1, -dy)))
                if camera.GetParallelProjection():
                    camera.SetParallelScale(camera.GetParallelScale() / scale)
                else:
                    camera.Dolly(scale)
            elif kind == "pan":
                import numpy as np
                up = np.array(camera.GetViewUp())
                right = np.cross(camera.GetDirectionOfProjection(), up)
                radius = (camera.GetParallelScale() if camera.GetParallelProjection() else
                          camera.GetDistance() * math.tan(math.radians(camera.GetViewAngle()) / 2))
                w, h = self.view.ViewSize
                shift = 2 * radius * (up * dy - right * dx * w / h)
                camera.SetPosition(*(camera.GetPosition() + shift))
                camera.SetFocalPoint(*(camera.GetFocalPoint() + shift))
            self.view.SynchronizeCameraProperties()
        self.update()

    def update(self):
        if not self.visible:
            return
        image = self.view.CaptureWindow(1)
        if image is None:
            return
        if image.GetNumberOfScalarComponents() == 4:
            rgb = vtkImageExtractComponents()
            rgb.SetInputData(image)
            rgb.SetComponents(0, 1, 2)
            rgb.Update()
            image = rgb.GetOutput()
        self.writer.SetInputData(image)
        self.writer.Write()
        data = base64.b64encode(memoryview(self.writer.GetResult())).decode("ascii")
        self.state[self.key] = "data:image/jpeg;base64," + data
