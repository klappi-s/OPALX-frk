"""Display tracker loss records at fixed laboratory positions in the selected bunch's frame."""
import math

from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkCommonMath import vtkMatrix4x4
from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper


class ParticleLosses:
    def __init__(self, session):
        self.session = session
        self.bunch = self.step = None
        self.offsets = {}
        self.points = vtkPoints()
        self.points.SetDataTypeToDouble()
        self.vertices = vtkCellArray()
        self.data = vtkPolyData()
        self.data.SetPoints(self.points)
        self.data.SetVerts(self.vertices)
        self.matrix = vtkMatrix4x4()
        self.actors = {}
        self.visible = False

    def add_view(self, view):
        if view in self.actors:
            return
        mapper = vtkPolyDataMapper()
        mapper.SetInputData(self.data)
        mapper.ScalarVisibilityOff()
        actor = vtkActor()
        actor.SetMapper(mapper)
        actor.SetUserMatrix(self.matrix)
        actor.PickableOff()
        actor.SetVisibility(self.visible)
        prop = actor.GetProperty()
        prop.SetPointSize(13)
        prop.SetColor(1., .22, .20)
        prop.LightingOff()
        # A screen-facing X stays legible at both bunch and beamline magnifications.
        actor.GetShaderProperty().AddFragmentShaderReplacement(
            "//VTK::Color::Impl", True,
            "//VTK::Color::Impl\n vec2 p = abs(2.0 * gl_PointCoord - 1.0);\n"
            " if (abs(p.x - p.y) > 0.23) discard;\n", False)
        view.GetClientSideObject().GetRenderer().AddActor(actor)
        self.actors[view] = actor

    def set_visible(self, visible):
        self.visible = visible
        for actor in self.actors.values():
            actor.SetVisibility(visible)

    def reset(self):
        self.set_visible(False)
        self.offsets.clear()
        self.points.Reset()
        self.vertices.Reset()
        self.data.Modified()
        self.bunch = self.step = None

    def update(self, bunch, step, frame):
        if self.bunch != bunch or (self.step is not None and step < self.step):
            self.reset()
        self.bunch, self.step = bunch, step
        count = self.points.GetNumberOfPoints()
        for path in self.session.glob(f"losses-{bunch}-*.csv"):
            offset = self.offsets.get(path, 0)
            if path.stat().st_size <= offset:
                continue
            # Keep offsets rather than one open descriptor per MPI rank.
            with path.open("rb") as stream:
                stream.seek(offset)
                while True:
                    offset = stream.tell()
                    row = stream.readline()
                    if not row.endswith(b"\n"):
                        self.offsets[path] = offset
                        break
                    if row == b"step,id,x,y,z\n":
                        continue
                    record_step, _, x, y, z = row.split(b",")
                    if int(record_step) > step:
                        self.offsets[path] = offset
                        break
                    position = (float(x), float(y), float(z))
                    if all(math.isfinite(v) for v in position):
                        index = self.points.InsertNextPoint(*position)
                        self.vertices.InsertNextCell(1, [index])
        if count != self.points.GetNumberOfPoints():
            self.points.Modified()
            self.vertices.Modified()
            self.data.Modified()

        if frame is not None:
            origin, rotation = frame
            # OPALX maps lab points into bunch coordinates as R.T @ lab + origin.
            for i in range(3):
                for j in range(3):
                    self.matrix.SetElement(i, j, rotation[j, i])
                self.matrix.SetElement(i, 3, origin[i])
        count = self.points.GetNumberOfPoints()
        self.set_visible(bool(count and frame is not None))
        return count
