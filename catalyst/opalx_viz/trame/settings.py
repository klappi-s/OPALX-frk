"""Browser tools and visual presets are independent of each other and of scheduled PNGs."""
from pathlib import Path

from opalx_viz.config import read_object, unavailable


class BrowserSettings:
    def __init__(self, viewer):
        self.app = viewer
        self.state = viewer.state
        self.catalogue = {}
        self.pending = None
        self.applying = False
        self.last_inputs = None
        self.state.update(dict(visual_preset="Custom", last_preset="", preset_items=[], time_label=""))
        self.configure({})

    def configure(self, config):
        self.catalogue = config.get("presets", {})
        self.levels = config.get("features") or {
            path.stem: read_object(path)["features"]
            for path in sorted(Path(__file__).with_name("features").glob("*.json"))
        }
        self.state.feature_levels = ["simple", "default", "advanced"] + [
            name for name in self.levels if name not in ("simple", "default", "advanced")]
        self.level(config.get("level", "default"))
        name = config.get("visual_preset")
        if name in self.catalogue or (name == "Custom" and "initial" in config):
            self.pending = name

    def level(self, name):
        if name not in self.levels:
            return
        state = self.state
        state.feature_level = name
        state.features = list(self.levels[name])
        if "diagnostics" not in state.features:
            state.diagnostics_open = False
        if state.drawer in ("Steering", "Capture") and state.drawer.lower() not in state.features:
            state.drawer_open = False
            state.drawer = "Particle Visualization"

    def reason(self, scene):
        s = self.state
        return unavailable(scene, s.layers, s.available_colors, s.field_arrays)

    def time_label(self):
        source = self.app.sources.get("ranges")
        if source is None:
            return ""
        data = source.GetClientSideObject().GetOutputDataObject(0)
        times = data.GetFieldData().GetArray("OPALXTime") if data is not None else None
        return f"{times.GetValue(0):.4g} s" if times and times.GetNumberOfValues() else ""

    def ready(self):
        s = self.state
        inputs = (s.bunch, tuple(s.layers), tuple(s.available_colors), tuple(s.field_arrays))
        if inputs != self.last_inputs:
            self.last_inputs = inputs
            s.preset_items = [dict(name=name, reason=self.reason(spec)) for name, spec in self.catalogue.items()]
        if self.pending and not self.app.geometry_pending:
            name, self.pending = self.pending, None
            self.apply(name, initial=True)
        s.simulation_time = self.time_label()
        if self.app.show_time:
            s.time_label = s.simulation_time

    def custom(self):
        if not self.applying:
            self.state.visual_preset = "Custom"

    def apply(self, name, initial=False):
        app, s = self.app, self.state
        spec = app.scene["configuration"]["initial"] if initial else self.catalogue.get(name)
        if not app.styled or not spec or self.reason(spec):
            return
        self.applying = True
        try:
            visible = []
            geometry = spec.get("geometry", {})
            s.geometry_in_beam = s.geometry_in_beamline = bool(geometry)
            s.geometry_style = geometry.get("representation", "Surface")
            s.geometry_opacity = geometry.get("opacity", .22)
            s.element_legend = bool(geometry and spec["legend"])
            s.type_colours = {} if geometry.get("by_type", True) else {t: "#b8c7d9" for t in s.type_defaults}
            s.hidden_types = spec.get("hidden_types", [])
            s.hidden_elements = []
            s.type_opacities, s.individual_colours, s.element_opacities = {}, {}, {}
            s.passage = "passage" in spec
            s.passed_style = spec.get("passage", "Hidden")
            app.update_passage()
            app.show_time = spec["time"]
            s.time_label = self.time_label() if app.show_time else ""
            app.show_legend = spec["legend"]
            if "particles" in spec:
                particle = spec["particles"]
                visible.append("particles")
                s.particle_style = particle["representation"]
                s.particle_size = particle.get("size", 1.)
                s.particle_palette = particle.get("palette", "Viridis")
                app.style_particles()
                if "colour" in particle:
                    app.solid_colour(particle["colour"], render=False)
                app.color_particles(particle.get("array", "Solid"), "Magnitude", render=False)
            if "fields" in spec:
                visible.append("field")
                field = spec["fields"]
                s.field_mode = field.get("representation", "Slice")
                s.field_array, s.field_component = field["array"], "Magnitude"
                s.slice_axis, s.slice_fraction = field.get("axis", "Y"), .5
                s.field_palette = field["palette"]
                app.field_opacity = field["opacity"]
                app.sync_range()
            app.set_visible(visible, render=False)
            if spec.get("set_camera"):
                self.cameras(spec)
            s.visual_preset = s.last_preset = name
            if not initial:
                app.refresh_particle_colours()
        finally:
            self.applying = False

    def cameras(self, spec):
        from opalx_viz.rendering.cameras import _camera_axes, _fit_camera, scene_bounds, valid_bounds
        app = self.app
        fits = spec["fits"]
        overview = fits[0] == "SCENE" and "geometry" in spec
        app.camera("Both" if len(fits) == 2 else ("Beamline" if overview else "Bunch"))

        def extent(source):
            return source.GetDataInformation().GetBounds() if source is not None else None

        particles = extent(app.sources.get("particles")) if "particles" in spec else None
        geometry = extent(app.sources.get("overlay")) if "geometry" in spec else None
        mesh = extent(app.sources.get("volume")) if "fields" in spec else None
        field = extent(app.fields.display.Input) if "fields" in spec and app.fields.display else mesh
        boxes = {"AUTO": mesh or particles or geometry, "BEAM": particles,
                 "SCENE": scene_bounds(particles, field, geometry)}
        for view, fit, angles, zoom in zip((app.view, app.overview), fits, spec["angles"], spec["zooms"]):
            bounds = boxes[fit]
            if not valid_bounds(bounds):
                # START can precede the first birth. Use the normal first-data fit later.
                app.framed = False
                return
            eye, up = _camera_axes(*angles)
            view.CameraViewAngle = 30.
            view.CameraFocalPoint = [0., 0., 0.]
            view.CameraPosition, view.CameraViewUp = eye, up
            _fit_camera(view, fit, bounds, zoom, spec.get("min_span", 0.))
        app.framed = True
        app.update_direction_buttons()
