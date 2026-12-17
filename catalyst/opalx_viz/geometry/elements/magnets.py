import numpy as np
import pyvista as pv
import math
from .base import OpalXElementSource
from ..shapes import build_quadrupole, cylinder, elliptical_loop, hollow_tube, place, pose_matrix, rectangular_loop, sweep_profile


class OpalXBendSource(OpalXElementSource):
    """Bend vacuum chamber swept along the design path."""

    def execute(self):
        (semi_x, semi_y), clamped = self._effective_transverse()
        if self.args.simple_geometry:
            return self._build_tube(semi_x, semi_y, clamped)
        return self._build_swept(semi_x, semi_y, clamped)

    def _build_tube(self, semi_x, semi_y, clamped):
        points = np.asarray(self.element.get('design_path', []), dtype=float)
        if len(points) < 2:
            return None
        # Circular tube whose area approximates the aperture area
        radius = math.hypot(semi_x, semi_y) / math.sqrt(2.0)
        points = (
            pose_matrix(self.element)
            @ np.hstack([points, np.ones((len(points), 1))]).T
        ).T[:, :3]
        mesh = pv.lines_from_points(points).tube(radius=radius, n_sides=24)
        return self._add_metadata(mesh, clamped)

    def _build_swept(self, semi_x, semi_y, clamped):
        points = np.asarray(self.element.get('design_path', []), dtype=float)
        if len(points) < 2:
            return self._build_tube(semi_x, semi_y, clamped)
        kind = self.element.get('transverse', {}).get('kind', 'elliptical')
        if kind == 'rectangular':
            loop = rectangular_loop(semi_x, semi_y)
        else:
            loop = elliptical_loop(semi_x, semi_y)
        mesh = sweep_profile(points, [loop], caps=self.args.capped)
        if mesh is None:
            return self._build_tube(semi_x, semi_y, clamped)
        mesh = place(mesh, self.element)
        return self._add_metadata(mesh, clamped)


class OpalXSolenoidSource(OpalXElementSource):
    """Solenoid support envelope: hollow tube by default, solid with --simple-geometry."""

    def execute(self):
        (semi_x, semi_y), clamped = self._effective_transverse()
        length = self.element.get('length', 0.0)
        if length <= 0.0:
            return None
        if self.args.simple_geometry:
            mesh = self._build_solid(length, semi_x, semi_y)
        else:
            mesh = self._build_hollow(length, semi_x, semi_y, self.element.get("inner_scale", 0.45))
        if mesh is None:
            return None
        mesh = place(mesh, self.element)
        return self._add_metadata(mesh, clamped)

    def _build_solid(self, length, semi_x, semi_y):
        body = cylinder(length, semi_x, semi_y, capped=self.args.capped)
        collar_length = min(0.18 * length, 0.8 * min(semi_x, semi_y))
        if collar_length <= 1e-12 or 2.0 * collar_length >= length:
            return body
        mesh = body
        for z0 in (0.0, length - collar_length):
            mesh = mesh + cylinder(
                collar_length, semi_x * 1.18, semi_y * 1.18,
                capped=self.args.capped, z0=z0
            )
        return mesh

    def _build_hollow(self, length, semi_x, semi_y, inner_scale=0.45):
        body = hollow_tube(
            length, semi_x, semi_y, inner_scale=inner_scale
        )
        collar_length = min(0.18 * length, 0.8 * min(semi_x, semi_y))
        if collar_length <= 1e-12 or 2.0 * collar_length >= length:
            return body
        mesh = body
        for z0 in (0.0, length - collar_length):
            mesh = mesh + hollow_tube(
                collar_length, semi_x * 1.18, semi_y * 1.18,
                inner_scale=inner_scale, z0=z0
            )
        return mesh


class OpalXMultipoleSource(OpalXElementSource):
    """MULTIPOLE / MULTIPOLET element. Order 2 is drawn as four poles."""

    def execute(self):
        (semi_x, semi_y), clamped = self._effective_transverse()
        length = self.element.get('length', 0.0)
        if length <= 0.0:
            return None
        if self.element.get('multipole_order') == 2:
            mesh = build_quadrupole(length, semi_x, semi_y, self.element.get("pole_depth"))
        else:
            mesh = cylinder(length, semi_x, semi_y, capped=self.args.capped)
        mesh = place(mesh, self.element)
        return self._add_metadata(mesh, clamped)
