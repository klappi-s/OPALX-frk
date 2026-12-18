import math
import numpy as np

DEFAULT_CAMERA_ANGLE = (37., 12.)
DEFAULT_PARTICLE_RGB = (255, 255, 0)

def _camera_axes(azimuth, elevation):
    """Unit vectors from the focal point to the camera and toward the top of the image."""
    az = math.radians(azimuth % 360)
    el = math.radians(elevation)
    sin_az, cos_az = math.sin(az), math.cos(az)
    sin_el, cos_el = math.sin(el), math.cos(el)
    eye = (-sin_az * cos_el, sin_el, -cos_az * cos_el)
    up = (sin_az * sin_el, cos_el, cos_az * sin_el)
    return eye, up


def valid_bounds(bounds):
    return (bounds is not None and len(bounds) == 6 and all(math.isfinite(v) for v in bounds)
            and all(bounds[i] <= bounds[i + 1] for i in (0, 2, 4)))


def _bounds(source, time):
    source.UpdatePipeline(time)
    bounds = source.GetDataInformation().GetBounds()
    return bounds if valid_bounds(bounds) else None


def scene_bounds(*bounds):
    """Combine the extents of visible layers, ignoring empty data during emission."""
    boxes = [box for box in bounds if valid_bounds(box)]
    if boxes:
        return [(min if i % 2 == 0 else max)(box[i] for box in boxes) for i in range(6)]
    return None


def _center(bounds):
    return [(bounds[i] + bounds[i + 1]) * 0.5 for i in (0, 2, 4)]


def _fit_camera(view, fit, bounds, zoom, min_style_span=0.):
    center = _center(bounds)
    span = max(bounds[i + 1] - bounds[i] for i in (0, 2, 4))
    if fit != "SCENE":
        span = max(span, min_style_span)
    if fit != "SCENE" and span > 0:
        eye = [p - f for p, f in zip(view.CameraPosition, view.CameraFocalPoint)]
        distance = math.hypot(*eye)
        view.CameraFocalPoint = center
        view.CameraPosition = [c + 2.6 * span * d / distance for c, d in zip(center, eye)]
    else:
        view.ResetCamera(bounds)
        view.SynchronizeCameraProperties()
    view.CenterOfRotation = center
    if zoom != 1:
        if view.CameraParallelProjection:
            view.CameraParallelScale /= zoom
        else:
            # Magnify the image at the focal plane while keeping the camera position.
            half_angle = math.radians(view.CameraViewAngle) / 2
            view.CameraViewAngle = math.degrees(2 * math.atan(math.tan(half_angle) / zoom))


CAMERA_PROPERTIES = ("CameraPosition", "CameraFocalPoint", "CameraViewUp", "CenterOfRotation",
                     "CameraParallelProjection", "CameraParallelScale", "CameraViewAngle")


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
