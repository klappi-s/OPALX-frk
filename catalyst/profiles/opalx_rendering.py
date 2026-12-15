"""ParaView representations and colour ranges for the OPALX browser's primary view."""
import math

import numpy as np

from paraview import simple as pv

from opalx_scene import _camera_axes


PALETTES = ("Cool to Warm", "Viridis", "Inferno", "Plasma", "Grayscale", "Black-Body Radiation")
PARTICLE_STYLES = ("Points", "Gaussian spheres", "Gaussian blur")
FIELD_MODES = ("Slice", "Volume", "Vector arrows")


class CameraDirections:
    """The two sides of each toolbar angle, relative to the bunch frame."""

    def __init__(self, angles):
        axial = {"X": ((1, 0, 0), (0, 0, 1)), "Y": ((0, 1, 0), (0, 0, 1)),
                 "Z": ((0, 0, 1), (0, 1, 0))}
        self.axes = {axis: {1: (eye, up), -1: (tuple(-v for v in eye), up)}
                     for axis, (eye, up) in axial.items()}
        azimuth, elevation = angles
        self.axes["Oblique"] = {1: _camera_axes(azimuth, elevation),
                                -1: _camera_axes(-azimuth, elevation)}

    def matching(self, view):
        eye, up = camera_orientation(view)
        matches = {}
        for axis, sides in self.axes.items():
            for side, (direction, vertical) in sides.items():
                if math.dist(eye, direction) <= 1e-5 and math.dist(up, vertical) <= 1e-5:
                    matches[axis] = side
                    break
        return matches

    def select(self, view, axis):
        side = -1 if self.matching(view).get(axis) == 1 else 1
        set_camera_orientation(view, *self.axes[axis][side])


def camera_orientation(view):
    camera = view.GetActiveCamera()
    return tuple(-v for v in camera.GetDirectionOfProjection()), tuple(camera.GetViewUp())


def set_camera_orientation(view, eye, up):
    view.SynchronizeCameraProperties()
    focus = list(view.CameraFocalPoint)
    distance = math.dist(view.CameraPosition, focus)
    view.CameraPosition = [c + distance * d for c, d in zip(focus, eye)]
    view.CameraViewUp = up
    view.GetClientSideObject().GetRenderer().ResetCameraClippingRange()


class BunchCamera:
    """Track the bunch centre or keep the interactive camera fixed in laboratory coordinates."""

    def __init__(self):
        self.frame = None
        self.center = None

    def update(self, view, follow, center, frame, recenter=False):
        previous_frame, previous_center = self.frame, self.center
        self.frame, self.center = frame, center
        positions = ("CameraPosition", "CameraFocalPoint", "CenterOfRotation")
        if follow:
            if center is None or (previous_center is None and not recenter):
                return
            view.SynchronizeCameraProperties()
            anchor = view.CameraFocalPoint if recenter else previous_center
            shift = np.subtract(center, anchor)
            if not shift.any():
                return
            for key in positions:
                setattr(view, key, getattr(view, key) + shift)
        elif frame is not None and previous_frame is not None:
            origin, rotation = frame
            old_origin, old_rotation = previous_frame
            if np.array_equal(origin, old_origin) and np.array_equal(rotation, old_rotation):
                return
            # OPALX maps a bunch point p to the lab as old_rotation @ (p - old_origin).
            # Express the same lab point in the new frame. View-up is a direction.
            change = rotation.T @ old_rotation
            view.SynchronizeCameraProperties()
            up = change @ view.CameraViewUp
            for key in positions:
                setattr(view, key, origin + change @ (getattr(view, key) - old_origin))
            view.CameraViewUp = up
        else:
            return
        view.GetClientSideObject().GetRenderer().ResetCameraClippingRange()


class CameraAngleLink:
    """Copy rotations made in either view, keeping each view's framing."""

    def __init__(self):
        self.previous = None

    def sync(self, bunch, beamline, source=None):
        poses = (camera_orientation(bunch), camera_orientation(beamline))
        driver = 0
        if source is not None:
            driver = 1 if source is beamline else 0
        elif self.previous is not None:
            for i, (pose, previous) in enumerate(zip(poses, self.previous)):
                if any(math.dist(a, b) > 1e-8 for a, b in zip(pose, previous)):
                    driver = i
                    break
            else:
                return None
        target = (bunch, beamline)[1 - driver]
        set_camera_orientation(target, *poses[driver])
        self.previous = (camera_orientation(bunch), camera_orientation(beamline))
        return target


def style_particles(display, bounds, style, size):
    if style == "Points":
        display.Representation = "Points"
        display.PointSize = max(1., 4 * size)
    else:
        display.Representation = "Point Gaussian"
        display.ShaderPreset = "Sphere" if style == "Gaussian spheres" else "Gaussian Blur"
        display.Emissive = 0
        diagonal = math.hypot(*(bounds[i+1] - bounds[i] for i in (0, 2, 4)))
        display.GaussianRadius = max(1e-12, diagonal * size / 200)


def colour_limits(low, high):
    try:
        low, high = float(low), float(high)
    except (ValueError, TypeError):
        return None
    return (low, high) if math.isfinite(low) and math.isfinite(high) and low < high else None


def style_colours(display, palette, limits, opacity=None, *, change_palette=True, vector_index=None):
    lut = display.LookupTable
    if not lut or not all(math.isfinite(v) for v in limits):
        return
    low, high = limits
    if low == high:
        padding = max(abs(low) * 1e-6, 1e-12)
        low, high = low-padding, high+padding
    if change_palette:
        lut.ApplyPreset(palette, True)
    if vector_index is not None:
        lut.VectorMode = "Magnitude" if vector_index < 0 else "Component"
        if vector_index >= 0:
            lut.VectorComponent = vector_index
    lut.AutomaticRescaleRangeMode = "Never"
    lut.RescaleTransferFunction(low, high)
    if opacity is not None:
        # Empty space (zero density or field) should stay transparent for either charge sign.
        pwf = display.ScalarOpacityFunction
        points = [low, opacity if abs(low) > abs(high) or low < 0 < high else 0., .5, 0.]
        if low < 0 < high:
            points += [0., 0., .5, 0.]
        points += [high, opacity if abs(high) >= abs(low) or low < 0 < high else 0., .5, 0.]
        pwf.Points = points


class FieldRendering:
    """Own only the active field filters. The input belongs to the current bunch."""
    def __init__(self, view):
        self.view = view
        self.key = None
        self.filters = []
        self.display = None
        self.colour_key = None
        self.style_key = None

    def clear(self):
        if self.display is not None:
            # This display uses separate colour/opacity maps. Recreating modes must not accrue legends.
            lut = self.display.LookupTable
            opacity = getattr(lut, "ScalarOpacityFunction", None)
            self.display.SetScalarBarVisibility(self.view, False)
            if lut:
                pv.Delete(pv.GetScalarBar(lut, self.view))
            pv.Delete(self.display)
            if lut:
                pv.Delete(lut)
            if opacity:
                pv.Delete(opacity)
        for item in reversed(self.filters):
            pv.Delete(item)
        self.filters.clear()
        self.display = self.key = self.colour_key = self.style_key = None

    def hide(self):
        if self.display is not None:
            self.display.SetScalarBarVisibility(self.view, False)
            self.display.Visibility = 0

    def update(self, source, name, mode, component, axis, fraction, palette, limits, opacity):
        bounds = source.GetDataInformation().GetBounds()
        vector = name == "E_self"
        arrays = source.PointData if vector else source.CellData
        array = arrays[name] if name in arrays.keys() else None
        if array is None or not all(math.isfinite(v) for v in bounds) or any(
                bounds[i] >= bounds[i+1] for i in (0, 2, 4)):
            self.hide()
            return
        component_index = "XYZ".index(component) if vector and component in ("X","Y","Z") else -1
        data_range = array.GetRange(component_index if vector else 0)
        key = (source.GetGlobalID(), mode)
        if key != self.key:
            self.clear()
            if mode == "Slice":
                self.filters.append(pv.Slice(Input=source))
            elif mode == "Vector arrows":
                glyph = pv.Glyph(Input=source, GlyphType="Arrow")
                glyph.OrientationArray = ["POINTS", name]
                glyph.ScaleArray = ["POINTS", name]
                glyph.GlyphMode = "Uniform Spatial Distribution (Bounds Based)"
                glyph.MaximumNumberOfSamplePoints = 350
                self.filters.append(glyph)
            elif vector:
                # A scalar image gives volume colours and opacity the same physical component.
                scalar = pv.Calculator(Input=source)
                scalar.ResultArrayName = "Electric field component"
                image = pv.ResampleToImage(Input=scalar)
                image.SamplingDimensions = [48, 48, 48]
                self.filters.extend((scalar, image))
            else:
                self.filters.append(pv.CellDatatoPointData(Input=source))
            self.key = key
        output = self.filters[-1]
        colour = ("POINTS", name, str(component_index) if component_index >= 0 else "Magnitude") if vector else ("CELLS", name)
        scale = max(bounds[i+1] - bounds[i] for i in (0, 2, 4))
        if mode == "Slice":
            index = "XYZ".index(axis)
            origin = [(bounds[i]+bounds[i+1])/2 for i in (0,2,4)]
            origin[index] = bounds[2*index] + fraction*(bounds[2*index+1] - bounds[2*index])
            output.SliceType.Normal = [int(i == index) for i in range(3)]
            output.SliceType.Origin = origin
        elif mode == "Vector arrows":
            peak = array.GetRange(-1)[1]
            output.ScaleFactor = .1 * scale / peak if peak > 0 else 0.
        elif vector:
            self.filters[0].Function = "mag(E_self)" if component_index < 0 else f"E_self_{component}"
            colour = ("POINTS", self.filters[0].ResultArrayName)
        else:
            colour = ("POINTS", name)
        output.UpdatePipeline()
        if self.display is None:
            self.display = pv.Show(output, self.view)
            self.display.Representation = "Volume" if mode == "Volume" else "Surface"
        self.display.Visibility = 1
        if (colour, component) != self.colour_key:
            pv.ColorBy(self.display, colour, separate=True)
            self.colour_key = (colour, component)
            self.style_key = None
        colour_range = limits or data_range
        style = (palette, *colour_range, opacity if mode == "Volume" else None)
        if self.style_key != style:
            style_colours(self.display, palette, colour_range, style[-1],
                          change_palette=self.style_key is None or self.style_key[0] != palette,
                          vector_index=component_index if vector and mode != "Volume" else None)
            self.style_key = style
        if mode == "Volume":
            self.display.ScalarOpacityUnitDistance = scale / 24
        bar = pv.GetScalarBar(self.display.LookupTable, self.view)
        bar.Title = "Self electric field" if vector else "Binned charge density"
        bar.ComponentTitle = f"{component} (V/m)" if vector else "(C/m³)"
        self.display.SetScalarBarVisibility(self.view, True)
