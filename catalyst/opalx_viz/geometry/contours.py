"""Explicit contours and translucent surfaces for the Catalyst beamline.

The two parts share a placement ID. Keeping them separate lets ParaView draw
strong contours without displaying the edges of the surface triangulation.
"""
import numpy as np
import pyvista as pv

from .shapes import elliptical_loop, rectangular_loop


def loop(x, y, z, box=False):
    points = rectangular_loop(x, y) if box else elliptical_loop(x, y, 48)
    return np.column_stack((points, np.full(len(points), z)))


class Contours:
    def __init__(self):
        self.paths = []
        self.strips = []
        self.surface = None
        self.label = ""

    def line(self, points, *, closed=False, dashes=0):
        points = np.asarray(points, dtype=float)
        if closed:
            points = np.vstack((points, points[0]))
        if not dashes:
            self.paths.append(points)
            return
        distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
        if not distance[-1]:
            return
        # Equal arc-length dashes even on curved or non-uniformly sampled paths.
        s = (np.arange(dashes)[:, None] + [.0, .64]) * distance[-1] / dashes
        self.paths.extend(np.stack([np.interp(s, distance, a) for a in points.T], axis=-1))

    def strip(self, first, second, *, closed=False):
        pair = np.stack([first, second], axis=1)
        if closed:
            pair = np.concatenate([pair, pair[:1]])
        self.strips.append(pair)

    def tube(self, x, y, start, stop, *, box=False, fill=True, rails=True, dashed=False):
        a, b = (loop(x, y, z, box) for z in (start, stop))
        for rim in (a, b):
            if dashed and box:
                for p, q in zip(rim, np.roll(rim, -1, axis=0)):
                    self.line([p, q], dashes=5)
            else:
                self.line(rim, closed=True, dashes=18 if dashed else 0)
        if rails:
            for i in range(0, len(a), len(a)//4):
                self.line([a[i], b[i]], dashes=8 if dashed else 0)
        if fill:
            self.strip(a, b, closed=True)
        return a, b

    def parts(self):
        if not self.paths:
            return
        # MPI compositing clips the geometry. VTK's table-based clipper
        # supports line segments, but falls back for multi-point polylines.
        points = np.vstack(self.paths)
        ends = np.cumsum([len(p) for p in self.paths]) - 1
        starts = np.delete(np.arange(len(points)), ends)
        lines = np.column_stack((np.full_like(starts, 2), starts, starts + 1))
        yield "outline", pv.PolyData(points, lines=lines.ravel())
        if self.surface is not None:
            yield "face", self.surface
        elif self.strips:
            vertices, faces = [], []
            start = 0
            for strip in self.strips:
                vertices.append(strip.reshape(-1, 3))
                idx = start + 2 * np.arange(len(strip)-1)
                faces.append(idx[:, None] + [0, 1, 3, 2])
                start += 2 * len(strip)
            yield "face", pv.PolyData.from_regular_faces(np.vstack(vertices), np.vstack(faces))
