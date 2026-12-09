"""Common particle, field-slice, and lattice display for the bundled OPALX styles."""
import argparse
import json
import math
from pathlib import Path

from paraview import catalyst
from paraview import simple as pv


DEFAULT_CAMERA_ANGLE = (37., 12.)


def _camera_angle(value):
    try:
        azimuth, elevation = map(float, value.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("expected AZIMUTH,ELEVATION in degrees") from None
    if not math.isfinite(azimuth) or not -90 <= elevation <= 90:
        raise argparse.ArgumentTypeError("expected finite angles and elevation between -90 and 90")
    return azimuth, elevation


def _camera_axes(azimuth, elevation):
    """Unit vectors from the focal point to the camera and toward the top of the image."""
    az = math.radians(azimuth % 360)
    el = math.radians(elevation)
    sin_az, cos_az = math.sin(az), math.cos(az)
    sin_el, cos_el = math.sin(el), math.cos(el)
    eye = (-sin_az * cos_el, sin_el, -cos_az * cos_el)
    up = (sin_az * sin_el, cos_el, cos_az * sin_el)
    return eye, up


def _row_cells(layout, count, cell=0):
    """Return the layout cells from left to right, splitting into equal-width panels."""
    if count == 1:
        return [cell]
    left = count // 2
    first = layout.SplitHorizontal(cell, left / count)
    return _row_cells(layout, left, first) + _row_cells(layout, count - left, first + 1)


def _bounds(source, time):
    source.UpdatePipeline(time)
    bounds = source.GetDataInformation().GetBounds()
    if (bounds and all(math.isfinite(v) for v in bounds)
            and all(bounds[i] <= bounds[i + 1] for i in (0, 2, 4))):
        return bounds
    return None


def _center(bounds):
    return [(bounds[i] + bounds[i + 1]) * 0.5 for i in (0, 2, 4)]


def _fit_camera(view, fit, bounds, zoom):
    center = _center(bounds)
    span = max(bounds[i + 1] - bounds[i] for i in (0, 2, 4))
    if fit == "STYLE" and span > 0:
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


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value))
    temporary.replace(path)


def create_views(layout, fits, zooms, angles, particles, field, overlay, first_view=None):
    """Apply the bundled style to simulation outputs or their desktop Live extracts."""
    views = []
    field_displays = []
    count = len(fits)
    label_angles = any(angle != angles[0] for angle in angles[1:])
    for index, cell in enumerate(_row_cells(layout, count)):
        view = first_view if index == 0 and first_view is not None else pv.CreateView("RenderView")
        pv.AssignViewToLayout(view=view, layout=layout, hint=cell)
        view.Background = [0.06, 0.07, 0.09]
        view.UseColorPaletteForBackground = 0
        eye, up = _camera_axes(*angles[index])
        view.CameraPosition = eye
        view.CameraViewUp = up
        views.append(view)
        if particles is not None:
            display = pv.Show(particles, view)
            display.Representation = "Points"
            display.PointSize = 4
            display.ColorArrayName = ["POINTS", ""]
            display.DiffuseColor = [0.95, 0.70, 0.27]
        if field is not None:
            display = pv.Show(field, view)
            display.ColorArrayName = ["POINTS", ""]
            field_displays.append(display)
        if overlay is not None:
            surface = pv.Show(overlay, view)
            surface.ColorArrayName = ["POINTS", ""]
            surface.DiffuseColor = [0.72, 0.78, 0.85]
            surface.Opacity = 0.22
        if count > 1:
            caption = pv.Text(registrationName=f"Camera label {index + 1}")
            caption.Text = fits[index]
            if label_angles:
                azimuth, elevation = angles[index]
                caption.Text += f"  ({azimuth:g}°, {elevation:g}°)"
            if zooms[index] != 1:
                caption.Text += f"  {zooms[index]:g}x"
            label = pv.Show(caption, view)
            label.WindowLocation = "Upper Left Corner"
            label.FontSize = 14
    return views, field_displays


def color_field(displays, views):
    for display, view in zip(displays, views):
        pv.ColorBy(display, ("POINTS", "E_self", "Magnitude"))
        display.SetScalarBarVisibility(view, True)


class Scene:
    def __init__(self, style, *, particles, field):
        parser = argparse.ArgumentParser()
        parser.add_argument("--live", choices=("ON", "OFF"), required=True)
        parser.add_argument("--png", choices=("ON", "OFF"), required=True)
        parser.add_argument("--extract-every", type=int, required=True)
        parser.add_argument("--extracts_output_dir", type=Path, required=True)
        parser.add_argument("--geometry", type=Path)
        parser.add_argument("--desktop-session", type=Path)
        parser.add_argument("--camera-fit", nargs="+", choices=("STYLE", "SCENE"), default=["STYLE"])
        parser.add_argument("--camera-angle", action="append", type=_camera_angle, metavar="AZ,EL")
        parser.add_argument("--zoom", type=float, nargs="+", default=[1.0])
        parser.add_argument("--steer", choices=("ON", "OFF"), default="OFF")
        parser.add_argument("--ippl-steering-dir", type=Path)
        args, _ = parser.parse_known_args(catalyst.get_args())
        self.fits = args.camera_fit
        count = len(self.fits)
        self.zooms = args.zoom * count if len(args.zoom) == 1 else args.zoom
        if len(self.zooms) != count or not all(math.isfinite(z) and z > 0 for z in self.zooms):
            parser.error("--zoom requires one finite positive value or one per --camera-fit")
        angles = args.camera_angle or [DEFAULT_CAMERA_ANGLE]
        if len(angles) == 1:
            angles = angles * count
        elif len(angles) != count:
            parser.error("--camera-angle requires one pair or one per --camera-fit")

        if args.steer == "ON":
            import sys
            sys.path.insert(0, str(args.ippl_steering_dir))
            from ippl_steering import create_scalar_controls
            self.steering = create_scalar_controls()

        self.options = catalyst.Options()
        self.options.EnableCatalystLive = int(args.live == "ON")
        self.desktop_session = args.desktop_session
        if self.desktop_session:
            from vtkmodules.vtkParallelCore import vtkMultiProcessController
            port = (self.desktop_session / "port").read_text().strip()
            self.options.CatalystLiveURL = f"localhost:{port}"
            if vtkMultiProcessController.GetGlobalController().GetLocalProcessId() != 0:
                self.desktop_session = None
        self.options.ExtractsOutputDirectory = str(args.extracts_output_dir.parent)
        self.options.GlobalTrigger.Frequency = 1
        self.options.CatalystLiveTrigger.Frequency = 1

        source = pv.PVTrivialProducer(registrationName="particle_bunch_0")
        self.particles = None
        self.mesh = None
        self.overlay = None
        self.framed = False
        self._pending = set(range(count))
        if particles:
            self.particles = pv.ExtractBlock(registrationName="Bunch particles", Input=source)
            self.particles.Selectors = ["//particles"]
        if field:
            block = pv.ExtractBlock(registrationName="Bunch mesh", Input=source)
            block.Selectors = ["//mesh"]
            self.mesh = pv.MergeBlocks(registrationName="Self-field mesh", Input=block)
            points = pv.CellDatatoPointData(Input=self.mesh)
            self.slice = pv.Slice(registrationName="Electric field slice", Input=points)
            self.slice.SliceType.Normal = [0, 1, 0]
            self.field_colored = False
        if args.geometry:
            lab = pv.XMLMultiBlockDataReader(registrationName="Laboratory lattice",
                                             FileName=[str(args.geometry)])
            transform = pv.ExtractBlock(registrationName="Bunch transform", Input=source)
            transform.Selectors = ["//transform"]
            self.overlay = pv.ProgrammableFilter(registrationName="Lattice in bunch frame",
                                                  Input=[lab, transform])
            helper = Path(__file__).resolve().parents[1] / "paraview" / "bunch_transform_filter.py"
            self.overlay.Script = "INVERSE = True\n" + helper.read_text()

        self.layout = pv.CreateLayout(name=style)
        self.views, self.field_displays = create_views(
            self.layout, self.fits, self.zooms, angles, self.particles,
            self.slice if field else None, self.overlay)
        self.view = self.views[0]
        if field:
            self.field_display = self.field_displays[0]
        self.resolution = [800 * count, 600]
        self.layout.SetSize(*self.resolution)
        if self.desktop_session:
            sources = {"particles": self.particles, "field": self.slice if field else None, "overlay": self.overlay}
            names = {proxy.GetGlobalID(): name for (name, _), proxy in pv.GetSources().items()}
            write_json(self.desktop_session / "scene.json", {
                "fits": self.fits, "zooms": self.zooms, "angles": angles,
                "sources": {role: names[p.GetGlobalID()] for role, p in sources.items() if p is not None}})

        self.layout_png = None
        if args.png == "ON" and count > 1:
            # ParaView's image extractor accepts a single RenderView. Its screenshot
            # API can capture the complete layout directly, including parallel renders.
            self.layout_png = args.extracts_output_dir.parent / "png_extracts" / style
            self.extract_every = args.extract_every
        elif args.png == "ON":
            extractor = pv.CreateExtractor("PNG", self.view, registrationName=style + " PNG")
            extractor.Trigger.Frequency = args.extract_every
            extractor.Writer.FileName = "png_extracts/" + style + "_{timestep:06d}.png"
            extractor.Writer.ImageResolution = self.resolution

    def update(self, info):
        target = self.mesh if self.mesh is not None else self.particles
        bounds = _bounds(target, info.time)
        if self.options.EnableCatalystLive:
            # Live sends the last computed output of each filter, even without a PNG render.
            for output in (self.particles, self.overlay):
                if output is not None and output is not target:
                    output.UpdatePipeline(info.time)
        if self.mesh is not None and bounds is not None:
            self.slice.SliceType.Origin = _center(bounds)
            self.slice.UpdatePipeline(info.time)
            if not self.field_colored:
                color_field(self.field_displays, self.views)
                self.field_colored = True
            self.field_display.RescaleTransferFunctionToDataRange(False, False)

        if not self.framed:
            if not self._pending:
                self._pending.update(range(len(self.views)))
            self._fit_initial_views(target, bounds, info.time)
        if self.desktop_session and self.framed:
            cameras = [{key: view.GetProperty(key).GetData() for key in CAMERA_PROPERTIES} for view in self.views]
            write_json(self.desktop_session / "cameras.json", cameras)
            self.desktop_session = None
        if self.layout_png is not None and info.cycle % self.extract_every == 0:
            filename = f"{self.layout_png}_{info.cycle:06d}.png"
            pv.SaveScreenshot(filename, self.layout, ImageResolution=self.resolution, SeparatorWidth=0)

    def _fit_initial_views(self, target, bounds, time):
        scene_bounds = None
        if any(self.fits[index] == "SCENE" for index in self._pending):
            visible = []
            sources = [self.particles, self.slice if self.mesh is not None else None, self.overlay]
            for source in sources:
                if source is not None:
                    box = bounds if source is target else _bounds(source, time)
                    if box is not None:
                        visible.append(box)
            if visible:
                scene_bounds = [(min if i % 2 == 0 else max)(box[i] for box in visible)
                                for i in range(6)]
        for index in self._pending.copy():
            box = scene_bounds if self.fits[index] == "SCENE" else bounds
            if box is not None:
                _fit_camera(self.views[index], self.fits[index], box, self.zooms[index])
                self._pending.remove(index)
        self.framed = not self._pending

    def finalize(self):
        if len(self.views) > 1:
            # Release each representation while its render context is still available.
            for view in self.views:
                for representation in list(view.Representations):
                    pv.Delete(representation)
                self.layout.RemoveView(view)
                pv.Delete(view)
