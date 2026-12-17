import numpy as np
import pyvista as pv
from .base import OpalXElementSource
from .straight import OpalXMonitorSource
from ..shapes import place, rectangular_loop


def probe_marker(plane):
    """Outline the passive probe with evenly spaced dots on all four edges."""
    # OPALX probes extend indefinitely in y. Only the display has a finite height.
    edges = []
    for start, end in zip(plane.points, np.roll(plane.points, -1, axis=0)):
        count = max(1, round(np.linalg.norm(end - start) / 0.08))
        edges.append(np.linspace(start, end, count, endpoint=False))
    dot = pv.Sphere(radius=0.016, theta_resolution=8, phi_resolution=6)
    return pv.PolyData(np.vstack(edges)).glyph(geom=dot, scale=False, orient=False)


def rf_gap(record, width, height):
    """Show the full RF field length as an open rectangular pipe."""

    # Keep the illustrative wall outside the field aperture.
    wall = min(0.04, height / 10)
    x, y = width / 2, height / 2
    corners = np.vstack([rectangular_loop(x, y), rectangular_loop(x + wall, y + wall)])
    faces = [[i, i + 4, (i + 1) % 4 + 4, (i + 1) % 4] for i in range(4)]
    rim = pv.PolyData.from_regular_faces(np.column_stack([corners, np.zeros(8)]), faces)
    pipe = rim.extrude((0, 0, record["length"]), capping=True).triangulate()
    return place(pipe, record)


class OpalXProbeSource(OpalXElementSource):
    def execute(self):
        path = np.asarray(self.element.get("design_path", ()))
        if len(path) != 2:
            return OpalXMonitorSource(self.element, self.args, self.reference).execute()
        # The probe endpoints are already in laboratory coordinates.
        vertical = np.array([0., .5, 0.])
        a, b = path
        plane = pv.PolyData(np.array([a - vertical, b - vertical, b + vertical, a + vertical]))
        return self._add_metadata(probe_marker(plane), False)


class OpalXVariableRFSource(OpalXElementSource):
    def execute(self):
        (x, y), clamped = self._effective_transverse()
        return self._add_metadata(rf_gap(self.element, 2 * x, 2 * y), clamped)


class OpalXScalingFFASource(OpalXElementSource):
    def execute(self):
        surface = self.element.get("surface")
        if not surface:
            return None
        mesh = pv.PolyData.from_regular_faces(np.asarray(surface["vertices"], dtype=float),
                                              np.asarray(surface["triangles"], dtype=int))
        return self._add_metadata(place(mesh, self.element), False)
