"""Bunch-frame data access shared by projections and trajectories."""
import numpy as np


def leaves(proxy):
    data = proxy.GetClientSideObject().GetOutputDataObject(0)
    if data is None:
        return
    if not data.IsA("vtkCompositeDataSet"):
        yield data
        return
    iterator = data.NewIterator()
    iterator.SkipEmptyNodesOn()
    iterator.InitTraversal()
    while not iterator.IsDoneWithTraversal():
        yield iterator.GetCurrentDataObject()
        iterator.GoToNextItem()


def transform(proxy):
    for block in leaves(proxy):
        if not block.IsA("vtkDataSet"):
            continue
        arrays = block.GetPointData()
        origin = arrays.GetArray("BunchOrigin")
        if origin is not None and origin.GetNumberOfTuples() and origin.GetNumberOfComponents() == 3:
            rows = [arrays.GetArray(f"BunchRotRow{i}") for i in range(3)]
            if all(row is not None and row.GetNumberOfTuples() and row.GetNumberOfComponents() == 3 for row in rows):
                return np.array(origin.GetTuple3(0)), np.array([row.GetTuple3(0) for row in rows])
    return None
