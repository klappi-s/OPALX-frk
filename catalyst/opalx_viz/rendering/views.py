from paraview import simple as pv
from .cameras import DEFAULT_PARTICLE_RGB, _camera_axes, _bounds, _fit_camera, scene_bounds
from .particles import style_particles
from .geometry import (BACKGROUND, block_styles, geometry_elements, rgb, preset_colours,
                       set_geometry_display, set_geometry_legend)
from opalx_viz.png.writer import ImageSequence


def _split_cells(split, count, cell=0):
    """Split one ParaView cell into equal rows or columns in display order."""
    if count == 1:
        return [cell]
    half = count // 2
    first = split(cell, half / count)
    return _split_cells(split, half, first) + _split_cells(split, count - half, first + 1)


def create_views(layout, fits, zooms, angles, particles, field, overlay, first_view=None, rows=None):
    """Apply the bundled style to simulation outputs or their desktop Live extracts."""
    views = []
    field_displays = []
    count = len(fits)
    label_angles = any(angle != angles[0] for angle in angles[1:])
    rows = rows or [count]
    row_cells = _split_cells(layout.SplitVertical, len(rows))
    cells = [cell for row, width in zip(row_cells, rows)
             for cell in _split_cells(layout.SplitHorizontal, width, row)]
    for index, cell in enumerate(cells):
        view = first_view if index == 0 and first_view is not None else pv.CreateView("RenderView")
        pv.AssignViewToLayout(view=view, layout=layout, hint=cell)
        view.Background = BACKGROUND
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
            label.WindowLocation = "Upper Center"
            label.FontSize = 14
    return views, field_displays


def apply_styles(views, spec, particles, field, overlay, geometry, clock=None):
    """Apply the same per-view styles on the simulation and desktop clients."""
    hidden = set(spec.get("hidden_types", []))
    if overlay is not None and spec.get("geometry"):
        style = spec["geometry"]
        colours = preset_colours(geometry) if style.get("by_type") else {}
        elements = geometry_elements(overlay, geometry)
        props, entries = block_styles(elements, style["opacity"], colours, hidden, set(),
                                      {}, {}, {}, style["representation"])
    for view in views:
        if particles is not None and spec.get("particles"):
            style = spec["particles"]
            display = pv.GetDisplayProperties(particles, view)
            bounds = particles.GetDataInformation().GetBounds()
            style_particles(display, bounds, style["representation"], style.get("size", 1))
            if "array" in style:
                pv.ColorBy(display, ("POINTS", style["array"], "Magnitude"), separate=True)
                display.LookupTable.ApplyPreset(style["palette"], True)
                display.RescaleTransferFunctionToDataRange(False, False)
                display.SetScalarBarVisibility(view, spec.get("legend", False))
            else:
                display.AmbientColor = display.DiffuseColor = rgb(style["colour"])
        if field is not None:
            style = spec.get("fields", {})
            display = pv.GetDisplayProperties(field, view)
            pv.ColorBy(display, ("POINTS", "E_self", "Magnitude"), separate=True)
            if "palette" in style:
                display.LookupTable.ApplyPreset(style["palette"], True)
            display.Opacity = style.get("opacity", 1.)
            display.SetScalarBarVisibility(view, spec.get("legend", True))
        if overlay is not None and spec.get("geometry"):
            display = pv.GetDisplayProperties(overlay, view)
            style = spec["geometry"]
            set_geometry_display(display, props, bool(colours), style["opacity"], style["representation"])
            if colours:
                set_geometry_legend(view, entries, spec.get("legend", False))
        if spec.get("time"):
            if clock is None:
                clock = pv.AnnotateTime()
                clock.Format = "Time: {time:.4g} s"
            stamp = pv.Show(clock, view)
            stamp.WindowLocation = "Lower Center"
            stamp.FontSize = 13


class Presentation:
    """A layout has its own representations and cameras but shares simulation sources."""
    def __init__(self, name, spec, inputs, args, min_style_span, image=None):
        self.spec, self.inputs = spec, inputs
        self.particles = inputs.particles if "particles" in spec else None
        self.overlay = inputs.overlay if "geometry" in spec else None
        self.field = inputs.field_for(spec["fields"]) if "fields" in spec else None
        self.mesh = inputs.mesh if self.field else None
        self.field_source = self.field.output if self.field else None
        self.geometry = args.geometry
        self.min_style_span = spec.get("min_span", min_style_span)
        self.clock = pv.Text(registrationName=f"{name} time") if spec.get("time") else None
        self.fits, self.zooms, self.angles = spec["fits"], spec["zooms"], spec["angles"]
        self.rows = spec.get("layout", [len(self.fits)])
        if "BEAM" in self.fits and self.particles is None:
            raise ValueError("CAMERA_FIT=BEAM requires a visible particle layer")
        self.layout = pv.CreateLayout(name=name)
        self.views, self.field_displays = create_views(self.layout, self.fits, self.zooms,
                                                       self.angles, self.particles, self.field_source, self.overlay,
                                                       rows=self.rows)
        self.framed = self.styled = False
        self._pending = set(range(len(self.views)))
        self._view_angles = [view.CameraViewAngle for view in self.views]
        size = (image or {}).get("resolution") or [800 * max(self.rows), 600 * len(self.rows)]
        self.layout.SetSize(*size)
        self.writer = None
        if image:
            self.writer = ImageSequence(self.layout, args.extracts_output_dir.parent / "png_extracts",
                                        name, image["interval"], size, bool(image["name"]))

    def update(self, time):
        target = self.mesh if self.mesh is not None else self.particles
        if target is None:
            target = self.overlay
        if self.clock is not None:
            self.clock.Text = f"Time: {time:.4g} s"
        bounds = _bounds(target, time)
        if self.mesh is not None:
            self.field.update(time, bounds)
        if not self.styled and bounds:
            if self.particles is not None:
                self.particles.UpdatePipeline(time)
            if self.overlay is not None:
                self.overlay.UpdatePipeline(time)
            apply_styles(self.views, self.spec, self.particles, self.field_source, self.overlay, self.geometry, self.clock)
            self.styled = True
        if self.spec.get("particles", {}).get("array") and self.styled:
            for view in self.views:
                pv.GetDisplayProperties(self.particles, view).RescaleTransferFunctionToDataRange(False, False)
        for display in self.field_displays:
            display.RescaleTransferFunctionToDataRange(False, False)
        # The lattice is expressed in the moving bunch frame. Keep the complete
        # scene in each PNG without resetting the user's Live camera.
        if self.writer:
            self._pending.update(i for i, fit in enumerate(self.fits) if fit == "SCENE")
        if self._pending:
            self._fit_views(target, bounds, time)

    def _fit_views(self, target, bounds, time):
        def extent(source):
            if source is None:
                return None
            return bounds if source is target else _bounds(source, time)

        # Query each source once even when several panels share a fit.
        requested = {self.fits[i] for i in self._pending}
        boxes = {"AUTO": bounds}
        if requested & {"BEAM", "SCENE"}:
            boxes["BEAM"] = extent(self.particles)
        if "SCENE" in requested:
            boxes["SCENE"] = scene_bounds(boxes["BEAM"], extent(self.field_source), extent(self.overlay))
        for index in self._pending.copy():
            box = boxes[self.fits[index]]
            if box is not None:
                # Reapply the requested zoom from its original field of view.
                self.views[index].CameraViewAngle = self._view_angles[index]
                _fit_camera(self.views[index], self.fits[index], box, self.zooms[index], self.min_style_span)
                self._pending.remove(index)
        self.framed = not self._pending

    def finalize(self):
        if self.writer or len(self.views) > 1:
            # Release each representation while its render context is still available.
            for view in self.views:
                for representation in list(view.Representations):
                    pv.Delete(representation)
                self.layout.RemoveView(view)
                pv.Delete(view)
