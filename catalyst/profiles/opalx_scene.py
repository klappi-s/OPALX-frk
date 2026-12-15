"""Common particle, field-slice, and lattice display for the bundled OPALX styles."""
import argparse
import json
import math
from pathlib import Path

from paraview import catalyst
from paraview import simple as pv


DEFAULT_CAMERA_ANGLE = (37., 12.)
DEFAULT_PARTICLE_RGB = (255, 255, 0)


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


def _fit_camera(view, fit, bounds, zoom, min_style_span=0.):
    center = _center(bounds)
    span = max(bounds[i + 1] - bounds[i] for i in (0, 2, 4))
    if fit == "STYLE":
        span = max(span, min_style_span)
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


def finite_component_range(info, component):
    if info is None or not info.GetNumberOfTuples():
        return None
    low, high = info.GetComponentFiniteRange(component)
    return (low, high) if math.isfinite(low) and math.isfinite(high) and low <= high else None


class ParticleRangeHistory:
    """Publish two extrema per particle quantity, including from before the browser connected."""

    def __init__(self, particles, bunch):
        from vtkmodules.vtkCommonCore import vtkDoubleArray, vtkPoints, vtkStringArray
        from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
        self.particles = particles
        # Catalyst Live merges polydata across ranks. Give every rank the same array schema,
        # including when a bunch is empty or an attribute is available on only some ranks.
        self.data = vtkPolyData()
        self.data.SetPoints(vtkPoints())
        self.data.SetVerts(vtkCellArray())
        self.quantities = vtkStringArray()
        self.quantities.SetName("Quantity")
        self.extrema = vtkDoubleArray()
        self.extrema.SetName("Extrema")
        self.extrema.SetNumberOfComponents(2)
        self.data.GetPointData().AddArray(self.quantities)
        self.data.GetPointData().AddArray(self.extrema)
        self.indices = {}
        self.source = pv.TrivialProducer(registrationName=f"Bunch {bunch} particle colour ranges")
        self.source.GetClientSideObject().SetOutput(self.data)

    @staticmethod
    def limits(source, name, component):
        from vtkmodules.vtkCommonCore import vtkIdList
        data = source.GetClientSideObject().GetOutputDataObject(0)
        if data is None or not data.IsA("vtkPolyData"):
            return None
        quantities = data.GetPointData().GetAbstractArray("Quantity")
        extrema = data.GetPointData().GetArray("Extrema")
        if quantities is None or extrema is None:
            return None
        matches = vtkIdList()
        quantities.LookupValue(f"{component}:{name}", matches)
        if not matches.GetNumberOfIds():
            return None
        values = [extrema.GetTuple2(matches.GetId(i)) for i in range(matches.GetNumberOfIds())]
        return min(v[0] for v in values), max(v[1] for v in values)

    def update(self, time):
        arrays = self.particles.GetDataInformation().GetPointDataInformation()
        for i in range(arrays.GetNumberOfArrays()):
            info = arrays.GetArrayInformation(i)
            name, size = info.GetName(), info.GetNumberOfComponents()
            if name in ("position", "vtkGhostType"):
                continue
            for component in range(-1 if size > 1 else 0, size):
                limits = finite_component_range(info, component)
                if limits is None:
                    continue
                key = f"{component}:{name}"
                index = self.indices.get(key)
                if index is None:
                    index = self.data.GetPoints().InsertNextPoint(0., 0., 0.)
                    self.data.GetVerts().InsertNextCell(1, [index])
                    self.indices[key] = index
                    self.quantities.InsertNextValue(key)
                    self.extrema.InsertNextTuple2(*limits)
                else:
                    low, high = self.extrema.GetTuple2(index)
                    self.extrema.SetTuple2(index, min(low, limits[0]), max(high, limits[1]))
        self.extrema.Modified()
        self.data.Modified()
        self.source.SMProxy.MarkModified(self.source.SMProxy)
        self.source.UpdatePipeline(time)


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
            display.AmbientColor = display.DiffuseColor = [channel / 255 for channel in DEFAULT_PARTICLE_RGB]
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
    def __init__(self, style, *, particles, field, live_style=None, min_style_span=0.):
        self.min_style_span = min_style_span
        parser = argparse.ArgumentParser()
        parser.add_argument("--live", choices=("ON", "OFF"), required=True)
        parser.add_argument("--png", choices=("ON", "OFF"), required=True)
        parser.add_argument("--extract-every", type=int, required=True)
        parser.add_argument("--extracts_output_dir", type=Path, required=True)
        parser.add_argument("--geometry", type=Path)
        parser.add_argument("--desktop-session", type=Path)
        parser.add_argument("--browser-bunches", nargs="+", type=int, default=[])
        parser.add_argument("--browser-charge", action="append", type=float, default=[])
        parser.add_argument("--browser-self-field", action="store_true")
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
        def block(producer, selector, name):
            extract = pv.ExtractBlock(registrationName=name, Input=producer)
            extract.Selectors = ["//" + selector]
            return extract

        if particles:
            self.particles = block(source, "particles", "Bunch particles")
        points = None
        if field or args.browser_self_field:
            mesh_block = block(source, "mesh", "Bunch mesh")
            mesh = pv.MergeBlocks(registrationName="Self-field mesh", Input=mesh_block)
            points = pv.CellDatatoPointData(Input=mesh)
        if field:
            self.mesh = mesh
            self.slice = pv.Slice(registrationName="Electric field slice", Input=points)
            self.slice.SliceType.Normal = [0, 1, 0]
            self.field_colored = False
        if args.geometry:
            lab = pv.XMLMultiBlockDataReader(registrationName="Laboratory lattice", FileName=[str(args.geometry)])
            helper = Path(__file__).resolve().parents[1] / "paraview" / "bunch_transform_filter.py"
            transform_script = "INVERSE = True\n" + helper.read_text()

        def overlay(transform, name):
            result = pv.ProgrammableFilter(registrationName=name, Input=[lab, transform])
            result.Script = transform_script
            return result

        transform = None
        if args.geometry or args.browser_bunches:
            transform = block(source, "transform", "Bunch transform")
        if args.geometry:
            self.overlay = overlay(transform, "Lattice in bunch frame")

        self.browser_outputs = []
        self.particle_histories = []
        bunches = {}
        browser_volume = None
        if points is not None and args.browser_self_field:
            browser_volume = pv.PassArrays(registrationName="Browser electric field", Input=points)
            browser_volume.PointDataArrays = ["E_self"]
            browser_volume.CellDataArrays = []
        for index in args.browser_bunches:
            producer = source if index == 0 else pv.PVTrivialProducer(registrationName=f"particle_bunch_{index}")
            if index == 0:
                bunch_particles = self.particles if particles else block(source, "particles", "Bunch particles")
                channels = dict(particles=bunch_particles, transform=transform, overlay=self.overlay, volume=browser_volume)
            else:
                tf = block(producer, "transform", f"Bunch {index} transform")
                lattice = overlay(tf, f"Lattice in bunch {index} frame") if args.geometry else None
                channels = dict(particles=block(producer, "particles", f"Bunch {index} particles"),
                                transform=tf, overlay=lattice)
            regions = block(producer, "rankdomain", f"Bunch {index} owned regions")
            # Transport one hexahedron per simulation rank before Live combines the pieces.
            channels["domain"] = pv.MergeBlocks(registrationName=f"Bunch {index} MPI domains",
                                                Input=regions, MergePoints=0)
            bunch = {role: proxy for role, proxy in channels.items() if proxy is not None}
            self.browser_outputs.extend(proxy for proxy in bunch.values()
                                        if proxy is not self.particles and proxy is not self.overlay)
            history = ParticleRangeHistory(bunch["particles"], index)
            self.particle_histories.append(history)
            bunch["ranges"] = history.source
            bunches[str(index)] = bunch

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
                "charges": dict(zip(args.browser_bunches, args.browser_charge)),
                "geometry": str(args.geometry) if args.geometry else None,
                "live_style": live_style or {},
                "bunches": {i: {role: names[p.GetGlobalID()] for role, p in proxies.items()}
                            for i, proxies in bunches.items()},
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
            for output in (self.particles, self.overlay, *self.browser_outputs):
                if output is not None and output is not target:
                    output.UpdatePipeline(info.time)
            for history in self.particle_histories:
                history.update(info.time)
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
                _fit_camera(self.views[index], self.fits[index], box, self.zooms[index], self.min_style_span)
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
