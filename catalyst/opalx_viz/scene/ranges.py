import math
from paraview import simple as pv

def finite_component_range(info, component):
    if info is None or not info.GetNumberOfTuples():
        return None
    low, high = info.GetComponentFiniteRange(component)
    return (low, high) if math.isfinite(low) and math.isfinite(high) and low <= high else None


class ParticleRangeHistory:
    """Publish two extrema per particle quantity, including from before the browser connected."""

    def __init__(self, particles, bunch):
        from vtkmodules.vtkCommonCore import vtkDoubleArray, vtkPoints, vtkStringArray
        from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
        self.particles = particles
        # Catalyst Live merges polydata across ranks. Give every rank the same array schema,
        # including when a bunch is empty or an attribute is available on only some ranks.
        self.data = vtkPolyData()
        self.data.SetPoints(vtkPoints())
        self.data.SetVerts(vtkCellArray())
        self.quantities = vtkStringArray()
        self.quantities.SetName("Quantity")
        self.extrema = vtkDoubleArray()
        self.extrema.SetName("Extrema")
        self.extrema.SetNumberOfComponents(2)
        self.data.GetPointData().AddArray(self.quantities)
        self.data.GetPointData().AddArray(self.extrema)
        # vtkSMLiveInsituLinkProxy exposes the cycle but not the simulation time.
        self.time = vtkDoubleArray()
        self.time.SetName("OPALXTime")
        self.time.InsertNextValue(0.)
        self.data.GetFieldData().AddArray(self.time)
        self.indices = {}
        self.source = pv.TrivialProducer(registrationName=f"Bunch {bunch} particle colour ranges")
        self.source.GetClientSideObject().SetOutput(self.data)

    @staticmethod
    def limits(source, name, component):
        from vtkmodules.vtkCommonCore import vtkIdList
        data = source.GetClientSideObject().GetOutputDataObject(0)
        if data is None or not data.IsA("vtkPolyData"):
            return None
        quantities = data.GetPointData().GetAbstractArray("Quantity")
        extrema = data.GetPointData().GetArray("Extrema")
        if quantities is None or extrema is None:
            return None
        matches = vtkIdList()
        quantities.LookupValue(f"{component}:{name}", matches)
        if not matches.GetNumberOfIds():
            return None
        values = [extrema.GetTuple2(matches.GetId(i)) for i in range(matches.GetNumberOfIds())]
        return min(v[0] for v in values), max(v[1] for v in values)

    def update(self, time):
        self.time.SetValue(0, time)
        self.time.Modified()
        arrays = self.particles.GetDataInformation().GetPointDataInformation()
        for i in range(arrays.GetNumberOfArrays()):
            info = arrays.GetArrayInformation(i)
            name, size = info.GetName(), info.GetNumberOfComponents()
            if name in ("position", "vtkGhostType"):
                continue
            for component in range(-1 if size > 1 else 0, size):
                limits = finite_component_range(info, component)
                if limits is None:
                    continue
                key = f"{component}:{name}"
                index = self.indices.get(key)
                if index is None:
                    index = self.data.GetPoints().InsertNextPoint(0., 0., 0.)
                    self.data.GetVerts().InsertNextCell(1, [index])
                    self.indices[key] = index
                    self.quantities.InsertNextValue(key)
                    self.extrema.InsertNextTuple2(*limits)
                else:
                    low, high = self.extrema.GetTuple2(index)
                    self.extrema.SetTuple2(index, min(low, limits[0]), max(high, limits[1]))
        self.extrema.Modified()
        self.data.Modified()
        self.source.SMProxy.MarkModified(self.source.SMProxy)
        self.source.UpdatePipeline(time)
