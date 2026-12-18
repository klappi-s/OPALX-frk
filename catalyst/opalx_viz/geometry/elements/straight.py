import numpy as np
import pyvista as pv
from .base import OpalXElementSource
from ..shapes import beam_tube_semis, build_cells, cylinder, elliptical_loop, hollow_rectangular_tube, hollow_tube, place, rectangular_loop, sweep_profile


class OpalXDriftSource(OpalXElementSource):
    """Drift / collimator / stop: hollow tube using the aperture shape.

    Rectangular apertures draw a box tube, circular/elliptical ones a
    cylinder. Each semi-axis is capped at the beam-tube scale so
    placeholder "open" apertures (e.g. rectangle(2.0, 0.21)) do not
    stretch the tube into a plate.
    """

    def execute(self):
        (semi_x, semi_y), clamped = self._effective_transverse()
        length = self.element.get('length', 0.0)
        if length <= 0.0:
            return None
        wall = self.element.get('wall_thickness')
        if wall is not None:
            if wall <= 0:
                raise ValueError("Pipe wall thickness must be positive")
            loop = rectangular_loop if self.element['transverse']['kind'] == 'rectangular' else elliptical_loop
            sections = [loop(semi_x + wall, semi_y + wall), loop(semi_x, semi_y)[::-1]]
            mesh = sweep_profile(np.array([[0., 0., 0.], [0., 0., length]]), sections, caps=False)
            return self._add_metadata(place(mesh, self.element), clamped)
        if not self.args.no_clamp:
            cap_x, cap_y = beam_tube_semis(self.args, self.reference)
            raw_x, raw_y = semi_x, semi_y
            semi_x = min(semi_x, cap_x)
            semi_y = min(semi_y, cap_y)
            clamped = bool(clamped or semi_x != raw_x or semi_y != raw_y)
        if (self.element.get('transverse') or {}).get('kind') == 'rectangular':
            mesh = hollow_rectangular_tube(length, semi_x, semi_y)
        else:
            mesh = hollow_tube(length, semi_x, semi_y)
        mesh = place(mesh, self.element)
        return self._add_metadata(mesh, clamped)


class OpalXCavitySource(OpalXElementSource):
    """RF / travelling-wave / constant-E-field cavity."""

    def execute(self):
        (semi_x, semi_y), clamped = self._effective_transverse()
        length = self.element.get('length', 0.0)
        if length <= 0.0:
            return None
        etype = self.element['type']
        if etype == 'RFCAVITY':
            profile = [0.78, 1.15, 0.82, 1.25, 0.82, 1.15, 0.78]
        elif etype == 'TRAVELINGWAVE':
            profile = [0.92, 1.05] * 4
        else:
            profile = [1.0]
        mesh = build_cells(length, semi_x, semi_y, profile)
        mesh = place(mesh, self.element)
        return self._add_metadata(mesh, clamped)


class OpalXMonitorSource(OpalXElementSource):
    """Monitor / marker / probe: thin annular disc for visual confirmation."""

    def execute(self):
        (semi_x, semi_y), clamped = self._effective_transverse()
        if semi_x <= 0.0 or semi_y <= 0.0:
            return None
        length = self.element.get('length', 0.0)
        if length <= 0.0:
            length = 0.01
        # Use VTK's disk source for a robust annular disc, then extrude it
        # slightly to make a thin washer. The hole radius is 90% of the
        # aperture so the beam pipe remains visible.
        disc = pv.Disc(
            inner=0.9 * semi_x, outer=semi_x,
            r_res=1, c_res=32, normal=(0.0, 0.0, 1.0)
        )
        if semi_y != semi_x:
            disc.scale([1.0, semi_y / semi_x, 1.0], inplace=True)
        mesh = disc.extrude((0.0, 0.0, length), capping=True)
        mesh = place(mesh, self.element)
        return self._add_metadata(mesh, clamped)


class OpalXBoxSource(OpalXElementSource):
    """Show the gap-facing surface and all twelve edges of paired jaws."""

    def execute(self):
        sx = self.element['transverse']['semi_x']
        sy = self.element['transverse']['semi_y']
        length = self.element['length']
        if min(sx, sy, length) <= 0:
            return None
        mesh = pv.Box(bounds=(-sx, sx, -sy, sy, 0, length))
        if 'jaw_face' in self.element:
            axis, sign = self.element['jaw_face']
            # Select the inward quad before placing the jaw in the laboratory.
            faces = mesh.faces.reshape(-1, 5)
            centres = mesh.points[faces[:, 1:], axis].mean(axis=1)
            face = faces[np.argmax(sign * centres)].copy()
            mesh.lines = mesh.extract_all_edges().lines
            mesh.faces = face
        return self._add_metadata(place(mesh, self.element), False)


class OpalXGenericSource(OpalXElementSource):
    """Fallback source for any unhandled element type."""

    def execute(self):
        (semi_x, semi_y), clamped = self._effective_transverse()
        length = self.element.get('length', 0.0)
        if length <= 0.0:
            return None
        mesh = cylinder(length, semi_x, semi_y, capped=self.args.capped,
                        z0=self.element.get('start_z', 0.0))
        mesh = place(mesh, self.element)
        return self._add_metadata(mesh, clamped)


# Map element type string to source class.
