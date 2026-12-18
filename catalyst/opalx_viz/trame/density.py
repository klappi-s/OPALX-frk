"""Bunch-frame number-weighted charge histogram, computed only for a requested slice."""
import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonDataModel import vtkImageData
from paraview import simple as pv
from opalx_viz.trame.trails import leaves


class ChargeDensity:
    N = 32
    ARRAY = "Binned charge density (C/m3)"

    def __init__(self):
        self.grid = vtkImageData()
        self.source = pv.TrivialProducer(registrationName="Browser binned charge density")
        self.source.GetClientSideObject().SetOutput(self.grid)

    def update(self, particles, charge):
        bounds = np.array(particles.GetDataInformation().GetBounds()).reshape(3, 2)
        span = bounds[:,1] - bounds[:,0]
        self.grid.Initialize()
        if np.all(np.isfinite(bounds)) and np.all(span > 0):
            spacing = span / self.N
            edges = [np.linspace(lo, hi, self.N+1) for lo, hi in bounds]
            bins = np.zeros((self.N,)*3)
            for dataset in leaves(particles):
                if not dataset.GetNumberOfPoints():
                    continue
                points = vtk_to_numpy(dataset.GetPoints().GetData())
                q = dataset.GetPointData().GetArray("Q")
                weights = vtk_to_numpy(q).ravel() if q is not None else None
                counts, _ = np.histogramdd(points, bins=edges, weights=weights)
                bins += counts if weights is not None else counts * charge
            # Cells are physical histogram bins. Preserve the cell-integrated charge exactly.
            self.grid.SetDimensions(self.N+1,self.N+1,self.N+1)
            self.grid.SetOrigin(*bounds[:,0])
            self.grid.SetSpacing(*spacing)
            values = numpy_to_vtk((bins / np.prod(spacing)).ravel(order="F"),deep=True)
            values.SetName(self.ARRAY)
            self.grid.GetCellData().SetScalars(values)
        self.grid.Modified()
        self.source.GetClientSideObject().Modified()
        self.source.UpdatePipeline()
