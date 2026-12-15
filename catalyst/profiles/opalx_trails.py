"""Store a bounded sample of identified particle trajectories in laboratory coordinates."""
from collections import deque
from typing import NamedTuple
import math
import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy, numpy_to_vtk, numpy_to_vtkIdTypeArray
from vtkmodules.vtkCommonCore import VTK_COLOR_MODE_MAP_SCALARS, VTK_RGBA, vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from paraview import simple as pv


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


class TrailFrame(NamedTuple):
    step: int
    ids: np.ndarray
    lab: np.ndarray
    quantity: tuple
    values: np.ndarray | None


class ParticleTrails:
    def __init__(self, view):
        self.source = pv.TrivialProducer(registrationName="Sampled trajectories")
        self.data = vtkPolyData()
        self.source.GetClientSideObject().SetOutput(self.data)
        self.displays = {}
        self.visible = False
        self.add_view(view)
        self.reset()

    def add_view(self, view):
        if view not in self.displays:
            display = pv.Show(self.source, view)
            display.Set(ColorArrayName=["POINTS", "TrailRGBA"], MapScalars=0, LineWidth=1.5,
                        Ambient=1., Diffuse=0., Visibility=self.visible)
            self.displays[view] = display

    def publish(self):
        self.data.Modified()
        self.source.GetClientSideObject().Modified()
        # Live renders are driven by the server-manager proxy. A VTK Modified() alone leaves its geometry cached.
        self.source.SMProxy.MarkModified(self.source.SMProxy)
        self.source.UpdatePipeline()
        self.visible = bool(self.data.GetNumberOfLines())
        for display in self.displays.values():
            display.Visibility = self.visible

    def hide(self):
        self.visible = False
        for display in self.displays.values():
            display.Visibility = 0

    def reset(self):
        self.history = deque()
        self.data.Initialize()
        self.publish()

    def sample(self, step, particles, frame, mode="Count", amount=24, length=64,
               quantity=("Solid", -1), lut=None, solid=(.95, .70, .27), redraw=False, resample=False):
        if self.history and step < self.history[-1].step:
            self.history.clear()
        same_step = bool(self.history and self.history[-1].step == step)
        replace = same_step and (resample or self.history[-1].quantity != quantity)
        if same_step and not replace and not redraw and len(self.history) <= length:
            return
        tf = transform(frame)
        if tf is None:
            self.reset()
            return
        origin, rotation = tf
        if not same_step or replace:
            ids, points, values = sample_points(particles, mode, amount, quantity)
            if replace:
                self.history.pop()
            if resample:
                # Retain known paths of IDs that remain selected when the user edits the sample while paused.
                kept = deque()
                for f in self.history:
                    mask = np.isin(f.ids, ids, assume_unique=True)
                    kept.append(TrailFrame(f.step, f.ids[mask], f.lab[mask], f.quantity,
                                           f.values[mask] if f.values is not None else None))
                self.history = kept
            self.history.append(TrailFrame(step, ids, (points - origin) @ rotation.T, quantity, values))
        while len(self.history) > length:
            self.history.popleft()
        self.draw(origin, rotation, quantity, lut, solid)

    def draw(self, origin, rotation, quantity, lut, solid):
        records = list(self.history)
        n = len(records)
        first = records[0].ids
        offsets = np.array([0], dtype=np.int64)
        points = np.empty((0, 3))
        times = np.empty(0, dtype=np.intp)
        scalars = None
        if lut is not None:
            scalars = [f.values if f.quantity == quantity and f.values is not None else np.full(len(f.ids), np.nan)
                       for f in records]
        if n >= 2 and all(np.array_equal(first, f.ids) for f in records[1:]):
            # Same IDs in all frames. Put all positions of each particle next to one another.
            points = np.stack([f.lab for f in records], axis=1).reshape(-1, 3)
            times = np.tile(np.arange(n), len(first))
            offsets = np.arange(0, len(points) + 1, n, dtype=np.int64)
            if scalars is not None:
                scalars = np.stack(scalars, axis=1).ravel()
        elif n >= 2:
            ids = np.concatenate([f.ids for f in records])
            frames = np.repeat(np.arange(n), [len(f.ids) for f in records])
            order = np.lexsort((frames, ids))
            frames, ids = frames[order], ids[order]
            breaks = (ids[1:] != ids[:-1]) | (np.diff(frames) != 1)
            starts = np.r_[0, np.flatnonzero(breaks) + 1]
            lengths = np.diff(np.r_[starts, len(ids)])
            # Missing IDs start a new polyline. Single observations have no drawable segment.
            keep = np.repeat(lengths >= 2, lengths)
            times, order = frames[keep], order[keep]
            points = np.concatenate([f.lab for f in records])[order]
            offsets = np.r_[0, np.cumsum(lengths[lengths >= 2])].astype(np.int64)
            if scalars is not None:
                scalars = np.concatenate(scalars)[order]

        colours = np.empty((len(points), 4), dtype=np.uint8)
        if lut is not None and len(points):
            mapped = lut.MapScalars(numpy_to_vtk(np.ascontiguousarray(scalars)), VTK_COLOR_MODE_MAP_SCALARS, 0, VTK_RGBA)
            colours[:, :3] = vtk_to_numpy(mapped)[:, :3]
        else:
            colours[:, :3] = np.rint(255 * np.asarray(solid))
        colours[:, 3] = np.rint(255 * (.12 + .88 * times / max(1, n - 1)))
        rgba = numpy_to_vtk(colours, deep=True)
        rgba.SetName("TrailRGBA")

        vtk_points = vtkPoints()
        vtk_points.SetData(numpy_to_vtk(points @ rotation + origin, deep=True))
        lines = vtkCellArray()
        lines.SetData(numpy_to_vtkIdTypeArray(offsets, deep=True),
                      numpy_to_vtkIdTypeArray(np.arange(len(points), dtype=np.int64), deep=True))
        self.data.SetPoints(vtk_points)
        self.data.SetLines(lines)
        self.data.GetPointData().SetScalars(rgba)
        self.publish()


def sample_points(particles, mode, amount, quantity):
    """Sample IDs, positions and the selected colour quantity together, independent of rank or point order."""
    name, component = quantity
    chunks = []
    for block in leaves(particles):
        data = block.GetPointData()
        ids = data.GetArray("ParticleIDs")
        if ids is not None and block.GetNumberOfPoints():
            chunks.append((vtk_to_numpy(ids).ravel(), vtk_to_numpy(block.GetPoints().GetData()),
                           data.GetArray(name) if name != "Solid" else None))
    total = sum(len(ids) for ids, _, _ in chunks)
    count = min(total, int(amount) if mode == "Count" else math.ceil(total * amount / 100))
    if not count:
        return np.empty(0, dtype=np.uint64), np.empty((0, 3)), None
    candidates, positions, weights, values = [], [], [], []
    for ids, points, field in chunks:
        local = slice(None)
        if count < total:
            # SplitMix64 permutes the ID bits. Each rank supplies at most count candidates.
            priority = ids.astype(np.uint64) + np.uint64(0x9E3779B97F4A7C15)
            priority = (priority ^ (priority >> 30)) * np.uint64(0xBF58476D1CE4E5B9)
            priority = (priority ^ (priority >> 27)) * np.uint64(0x94D049BB133111EB)
            priority ^= priority >> 31
            if count < len(ids):
                local = np.argpartition(priority, count - 1)[:count]
            weights.append(priority[local])
        candidates.append(ids[local])
        positions.append(points[local])
        if name != "Solid":
            if field is None:
                values.append(np.full(len(candidates[-1]), np.nan))
            else:
                v = vtk_to_numpy(field)[local]
                if v.ndim == 2:
                    v = np.linalg.norm(v, axis=1) if component < 0 else v[:, component]
                values.append(v)

    ids = np.concatenate(candidates)
    order = np.arange(len(ids))
    if count < len(ids):
        order = np.argpartition(np.concatenate(weights), count - 1)[:count]
    order = order[np.argsort(ids[order])]
    return ids[order], np.concatenate(positions)[order], np.concatenate(values)[order] if values else None
