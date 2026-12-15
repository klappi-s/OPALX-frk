"""OPALX browser views, global beam diagnostics and live steering."""
import asyncio
import errno
import json
import math
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

from paraview import live, servermanager as sm, simple as pv
from paraview.modules.vtkRemotingCore import vtkRemotingCoreConfiguration
from trame.app import get_server
from wslink.websocket import LinkProtocol

sys.path.insert(0, str(Path(__file__).resolve().parent))
from opalx_scene import CAMERA_PROPERTIES, DEFAULT_PARTICLE_RGB, ParticleRangeHistory, create_views, finite_component_range
from opalx_capture import ViewCapture
from opalx_geometry import (GEOMETRY_STYLES, block_styles, element_colours, geometry_elements, geometry_legend,
                            PassagePlanes, element_passage, passage_position, preset_colours, rgb, set_geometry_display, set_geometry_legend)
from opalx_density import ChargeDensity
from opalx_diagnostics import BeamHistory
from opalx_trails import ParticleTrails, transform
from opalx_losses import ParticleLosses
from opalx_domain import DOMAIN_MODES, DomainOutlines
from opalx_rendering import (FIELD_MODES, PALETTES, PARTICLE_STYLES, BunchCamera, CameraAngleLink, FieldRendering,
                             CameraDirections, colour_limits, style_colours, style_particles)
from opalx_browser_ui import make_ui
from opalx_top_view import frame_position, lattice_projection


def valid_bounds(bounds):
    return bounds is not None and len(bounds) == 6 and all(math.isfinite(v) for v in bounds) and all(bounds[i] <= bounds[i+1] for i in (0,2,4))


class BrowserConnections(LinkProtocol):
    """Resume tracking when the last WebSocket closes, including an ungraceful tab exit."""
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.clients = set()

    def onConnect(self, request, client_id):
        self.clients.add(client_id)

    def onClose(self, client_id):
        self.clients.discard(client_id)
        if not self.clients:
            self.app.end_recording()
            self.app.pause(False)


class BeamViewer:
    def __init__(self, server, session, xml):
        self.server = server
        self.session = session
        self.state = server.state
        self.sources = {}
        self.scene = {}
        self.extracts = {}
        self.field_ranges = {}
        self.particle_style_key = None
        self.particle_ranges = {}
        self.density = None
        self.trails = None
        self.losses = None
        self.domain = None
        self.start_trails = False
        self.cameras = {}
        self.angle_link = None
        self.directions = None
        self.geometry_defaults = {}
        self.geometry_pending = False
        self.top_view_loaded = False
        self.second_geometry = None
        self.passage_planes = PassagePlanes()
        self.entered, self.cleared = set(), set()
        self.bunch_camera = BunchCamera()
        self.overview_ready = False
        self.beamline_camera = BunchCamera()
        self.overview_aspect = 1.0
        self.history = BeamHistory(session / "diagnostics.csv")
        self.capture = ViewCapture(session / "captures")
        assets = Path(__file__).resolve().parent / "browser"
        server.enable_module(dict(serve={"opalx-browser": str(assets), "captures": str(self.capture.directory)},
                                  scripts=["opalx-browser/chart.js", "opalx-browser/capture-gallery.js", "opalx-browser/top-view.js"],
                                  styles=["opalx-browser/viewer.css"], vue_use=["opalxCharts", "opalxTopView"]))
        self.styled = False
        self.framed = False
        self.camera_before_none = "Bunch"
        self.new_frame = False
        self.control_docs = {}
        self.journal = (session / "steering.csv").open() if (session / "steering.csv").exists() else None
        self.controls = {}
        self.confirmations = {}
        if xml:
            pv.LoadPlugin(xml, remote=False)
            proxy = ET.parse(xml).find(".//SourceProxy[@name='SteerableParameters_SCALARS']")
            if proxy is not None:
                for hint in proxy.findall(".//CatalystInitializePropertiesWithMesh/Property"):
                    key = hint.attrib["name"]
                    prop = proxy.find(f"./DoubleVectorProperty[@name='{key}']")
                    if prop is not None:
                        self.controls[key] = prop.get("label", key)
                        self.control_docs[key] = prop.findtext("Documentation", "")
                        confirm = proxy.find(f"./IntVectorProperty[@name='{key}Apply']/BooleanDomain")
                        if confirm is not None:
                            self.confirmations[key] = key + "Apply"

        self.state.update(dict(status="Waiting for OPALX", step=None, paused=False, points=0,
                               layers=[], steering_groups={}, steering_element="", selected="", loaded_parameter="",
                               value="", notice="", needs_confirmation=False, confirmed=False))
        self.state.split_pane = "Bunch"
        self.state.client_only("split_pane")
        self.state.update(dict(coupled=False, bunch="0", bunches=[], camera="Bunch", follow_beam=True, follow_beamline=True,
                               primary_directions={}, overview_directions={},
                               visible=[], available_colors=[], particle_color="Solid", field_array="E_self",
                               field_component="Magnitude", slice_axis="Y", slice_fraction=.5, field_arrays=[],
                               domain_mode="Off", domain_rank=0, domain_ranks=0,
                               loss_on=False, loss_count=0, has_ids=False, trail_on=False, trail_points=0, trail_selected=0, trail_mode="Count", trail_count=24,
                               trail_percent=10., trail_length=64,
                               display_step=None, diagnostics_open=False, columns=1, axis="t", observables=[],
                               selected_observables=[], sample_count=0, history_mode="Last N samples", sample_limit=512,
                               top_view_open=False, top_view_first=False, top_view_map=None, top_view_position=None,
                               top_view_notice="Waiting for the laboratory geometry…",
                               record_interval=5, recording=False, encoding=False, capture_notice="", capture_history=self.capture.gallery.history,
                               members="", tracker_notice="", diagnostics_enabled=self.history.path.is_file()))
        self.view = pv.CreateView("RenderView")
        self.fields = FieldRendering(self.view)
        self.state.update(dict(drawer="Particle Visualization", drawer_open=True,
                               particle_style="Points", particle_size=1., particle_palette="Viridis",
                               particle_range_mode="Run", particle_limits=None, has_run_ranges=False,
                               particle_rgb="#" + bytes(DEFAULT_PARTICLE_RGB).hex(), particle_component="Magnitude", particle_components=[],
                               beamline_tab="Overall", geometry_in_beam=False, geometry_in_beamline=False,
                               geometry_opacity=.22, type_defaults={}, element_legend=False,
                               geometry_style="Surface", passage=False, passed_style="Hidden", crossing="Continuous",
                               passed_count=0, crossing_count=0, elements=[], hidden_types=[], hidden_elements=[], type_opacities={},
                               element_opacities={}, type_colours={}, individual_colours={},
                               field_mode="Slice", field_palette="Cool to Warm", volume_opacity=.55,
                               fixed_range=False, range_low="", range_high="", range_notice=""))
        self.layout = pv.CreateLayout(name="OPALX")
        self.overview = pv.CreateView("RenderView")
        self.overview_layout = pv.CreateLayout(name="Beamline overview")
        self.overview.GetProperty("ViewSize").SMProperty.AddObserver("ModifiedEvent", self.resize_overview)
        pv.SetActiveView(self.view)
        self.display = sm.ActiveConnection
        vtkRemotingCoreConfiguration.GetInstance().SetBindAddress("127.0.0.1")
        self.link = live.ConnectToCatalyst("127.0.0.1", int((session / "port").read_text()))
        self.link.AddObserver("ConnectionCreatedEvent", self.subscribe)
        self.link.AddObserver("UpdateEvent", self.frame)
        self.browsers = BrowserConnections(self)
        server.add_protocol_to_configure(lambda protocol: protocol.registerLinkProtocol(self.browsers))
        server.controller.on_client_connected.add(self.client_ready)
        server.controller.on_server_ready.add_task(self.poll)
        server.controller.trigger("diagnostic_samples")(self.history.page)
        make_ui(self, server)
        self.state.change("diagnostics_open")(self.update_sample_count)
        self.state.change("top_view_open")(self.update_top_view)
        self.state.change("selected")(self.select)

    def client_ready(self, **_):
        marker = self.session / "client-ready"
        if int(os.environ["OPALX_WAIT_FOR_CLIENT"]) and not (self.session / "ready").exists():
            self.pause(True)
        marker.touch()

    def subscribe(self, *_):
        path = self.session / "scene.json"
        if self.sources or not self.browsers.clients or not path.exists():
            return
        self.scene = json.loads(path.read_text())
        self.directions = CameraDirections(self.scene["angles"][0])
        names = self.scene["sources"]
        manager = self.link.GetInsituProxyManager()
        bunches = self.scene.get("bunches") or {"0": names}
        if not all(manager.GetProxy("sources", name) for roles in bunches.values() for name in roles.values()):
            return
        pv.SetActiveConnection(self.display)
        self.geometry_defaults = preset_colours(self.scene.get("geometry"))
        for index, roles in bunches.items():
            self.extracts[index] = {role: live.ExtractCatalystData(self.link, name) for role, name in roles.items()}
        self.state.geometry_in_beam = self.state.geometry_in_beamline = "overlay" in names
        self.state.bunches = list(self.extracts)
        style = self.scene.get("live_style", {})
        self.start_trails = bool(style.get("trails"))
        if "overlay" in names:
            self.state.hidden_types = list(style.get("hidden_types", []))
            self.state.element_legend = bool(style.get("element_legend"))
            passed = style.get("passed_style")
            if passed in GEOMETRY_STYLES:
                self.state.passage = True
                self.state.passed_style = passed
        self.set_bunch(self.state.bunches[0])
        controls = self.steering()
        groups = {}
        for key, label in self.controls.items():
            if controls and controls.GetProperty(key):
                # OPALX labels keep the complete deck selector before the arrow, including occurrence indices.
                element, arrow, parameter = label.partition("->")
                if not arrow:
                    element, parameter = "Other controls", label
                groups.setdefault(element, []).append({"key": key, "label": parameter})
        self.state.steering_groups = groups
        if groups:
            element = next(iter(groups))
            self.state.steering_element = element
            self.state.selected = groups[element][0]["key"]

    def frame(self, *_):
        self.new_frame = True

    async def poll(self, **_):
        ready = self.session / "web-ready"
        pending = ready.with_suffix(".tmp")
        pending.write_text(str(self.server.port))
        pending.replace(ready)
        network = sm.vtkProcessModule.GetProcessModule().GetNetworkAccessManager()
        finish = self.session / "finish"
        while not finish.exists():
            # Bound work per pass so a fast simulation cannot starve browser events.
            for _ in range(8):
                if network.ProcessEvents(1) != 1:
                    break
            self.read_steering()
            if self.state.diagnostics_enabled and self.history.read():
                if not self.state.observables:
                    self.state.observables = self.history.columns[4:]
                    self.state.selected_observables = self.state.observables[:1]
                self.update_sample_count()
            if self.capture.poll():
                self.capture_state()
            if self.new_frame:
                self.new_frame = False
                self.subscribe()
                if self.sources and self.browsers.clients:
                    self.refresh()
            self.sync_angles()
            self.update_direction_buttons()
            self.state.flush()
            await asyncio.sleep(.03)

        self.end_recording()
        while self.capture.encoder is not None:
            self.capture.poll()
            await asyncio.sleep(.05)
        if self.losses is not None:
            self.losses.reset()
        await self.server.stop()

    def read_steering(self):
        if self.journal is None:
            return
        for _ in range(64):
            pos = self.journal.tell()
            line = self.journal.readline()
            if not line.endswith("\n"):
                self.journal.seek(pos)
                break
            status, step, key, value = line.rstrip("\n").split(",")
            if status == "applied" and key in self.controls:
                self.state.tracker_notice = f"Applied {self.controls[key]} = {value} at step {step}"
                self.confirmations.pop(key, None)
                if self.state.selected == key:
                    self.state.needs_confirmation = False
            elif status == "rejected":
                self.state.tracker_notice = f"Tracker rejected the steering batch before step {step}"

    def update_sample_count(self, **_):
        if self.state.diagnostics_open:
            self.state.sample_count = self.history.count(self.state.bunch)

    def set_bunch(self, index):
        if index not in self.extracts:
            return
        pv.SetActiveConnection(self.display)
        if self.styled and self.sources:
            for role, source in self.sources.items():
                if role not in ("transform", "volume", "ranges", "domain"):
                    display = pv.GetDisplayProperties(source, view=self.view)
                    if role == "overlay":
                        geometry_legend(self.view).Set(Visibility=0, Enabled=0)
                    elif display.ColorArrayName.GetArrayName():
                        display.SetScalarBarVisibility(self.view, False)
                    pv.Hide(source, self.view)
                    if self.overview_ready and role in ("particles", "overlay"):
                        if role == "overlay":
                            geometry_legend(self.overview).Set(Visibility=0, Enabled=0)
                        pv.Hide(source, self.overview)
            self.overview_ready = False
        self.passage_planes.detach()
        self.passage_planes.move(None)
        if self.second_geometry is not None:
            pv.Delete(self.second_geometry)
            self.second_geometry = None
        self.entered, self.cleared = set(), set()
        self.state.passed_count = self.state.crossing_count = 0
        self.fields.clear()
        self.particle_style_key = None
        self.state.particle_limits = None
        if self.trails:
            self.trails.reset()
        if self.losses is not None:
            self.losses.reset()
        self.state.loss_count = 0
        if self.domain is not None:
            self.domain.close()
        self.sources = dict(self.extracts[index])
        self.domain = DomainOutlines(self.sources["domain"]) if "domain" in self.sources else None
        self.state.domain_ranks = 0
        self.state.has_run_ranges = "ranges" in self.sources
        if not self.state.has_run_ranges and self.state.particle_range_mode == "Run":
            self.state.particle_range_mode = "Frame"
        self.state.bunch = index
        self.state.top_view_position = None
        self.state.trail_on = False
        self.state.trail_points = self.state.trail_selected = 0
        self.state.particle_color = "Solid"
        self.state.particle_component = "Magnitude"
        self.state.particle_components = []
        self.bunch_camera = BunchCamera()
        if "overlay" not in self.sources:
            self.camera_before_none = "Bunch"
            if self.state.camera != "None":
                self.state.camera = "Bunch"
        self.geometry_pending = "overlay" in self.sources
        self.state.elements = []
        self.state.type_defaults = {}
        self.angle_link = CameraAngleLink() if self.state.coupled else None
        self.cameras.clear()
        self.beamline_camera = BunchCamera()
        charge = self.scene.get("charges", {}).get(index)
        self.state.field_arrays = (["E_self"] if "volume" in self.sources else [])
        if charge is not None:
            if self.density is None:
                self.density = ChargeDensity()
            self.state.field_arrays = [*self.state.field_arrays, ChargeDensity.ARRAY]
        self.state.field_mode = "Slice"
        self.state.field_array = self.state.field_arrays[0] if self.state.field_arrays else ""
        self.state.field_component = "Magnitude"
        self.sync_range()
        self.state.layers = [role for role in ("particles","overlay","field") if role in self.sources]
        if self.state.field_arrays and "field" not in self.state.layers:
            self.state.layers = [*self.state.layers, "field"]
        defaults = self.scene["sources"]
        roles = [role for role in self.state.layers if role in defaults]
        if not roles and "particles" in self.sources:
            roles = ["particles"]
        self.state.visible = [role for role in roles if role != "overlay"]
        self.styled = False
        self.framed = False
        self.update_sample_count()
        if self.state.status == "Connected":
            self.refresh()

    def refresh(self):
        pv.SetActiveConnection(self.display)
        step = self.link.GetTimeStep()
        self.state.step = step
        self.state.status = "Connected"
        particles = self.sources.get("particles")
        for role in ("particles", "overlay", "transform", "ranges"):
            if role in self.sources:
                self.sources[role].UpdatePipeline()
        self.state.points = particles.GetDataInformation().GetNumberOfPoints() if particles else 0
        if not self.styled:
            field = self.sources.get("field") if not self.state.field_arrays else None
            overlay = self.sources.get("overlay")
            # A browser joining mid-run can receive the proxy registration one Live frame
            # before its first dataset. Wait until ParaView can create each representation.
            if any(not self.view.SMProxy.CanDisplayData(source.SMProxy, source.Port)
                   for source in (particles, field, overlay) if source is not None):
                return
            create_views(self.layout, ["STYLE"], [1.], self.scene["angles"][:1],
                         particles, field, overlay, self.view)
            self.styled = True
            self.solid_colour(self.state.particle_rgb, render=False)
            self.set_visible(self.state.visible, render=False)
        elif "field" in self.state.visible:
            self.refresh_field()
        if self.domain is not None:
            count = self.domain.rank_count()
            if count != self.state.domain_ranks:
                self.state.domain_ranks = count
                self.state.domain_rank = min(self.state.domain_rank, max(0, count - 1))
                self.show_domain()
        self.update_top_view()
        geometry_changed = False
        if self.geometry_pending and valid_bounds(self.sources["overlay"].GetDataInformation().GetBounds()):
            self.state.elements = geometry_elements(self.sources["overlay"])
            self.state.type_defaults = element_colours(self.state.elements, self.geometry_defaults)
            self.geometry_pending = False
            geometry_changed = True
        if self.update_passage() or geometry_changed:
            self.apply_geometry(render=False)
        if particles:
            colors = [name for name in particles.PointData.keys() if name not in ("position", "vtkGhostType")]
            self.state.available_colors = ["Solid", *colors]
            self.state.has_ids = "ParticleIDs" in colors and "transform" in self.sources
            self.style_particles()
            self.update_particle_range()
        framing = self.camera_before_none if self.state.camera == "None" else self.state.camera
        if not self.framed:
            cameras = self.session / "cameras.json"
            if framing == "Beamline":
                self.framed = self.fit("overlay")
            elif self.state.bunch == "0" and cameras.exists():
                for key, value in json.loads(cameras.read_text())[0].items():
                    setattr(self.view, key, value)
                self.framed = True
            elif self.state.points:
                self.framed = self.fit("particles")
        if self.framed:
            role = "Beamline" if framing == "Beamline" else "Bunch"
            self.update_camera_motion(self.view, role)
        if self.start_trails and self.state.has_ids and self.state.points:
            self.start_trails = False
            self.trails_enabled(True)
        elif self.state.trail_on:
            self.update_trails()
        if self.state.loss_on:
            self.update_losses()
        self.state.display_step = step
        if self.state.camera == "Both" or (self.capture.manifest and framing == "Both"):
            self.update_overview()
        if self.capture.manifest:
            try:
                self.capture.record(self.view, step, self.state.bunch, framing,
                                    self.overview if framing == "Both" else None)
            except (OSError, RuntimeError) as error:
                self.capture.cancel(error)
            self.capture_state()
        self.update_primary_view()

    def update_top_view(self, **_):
        if not self.state.top_view_open or not self.sources:
            return
        if not self.top_view_loaded:
            model = self.scene.get("geometry")
            hidden = self.scene.get("live_style", {}).get("hidden_types", [])
            self.state.top_view_map = lattice_projection(model, self.geometry_defaults, hidden)
            self.state.top_view_notice = ("No beamline geometry configured." if not model
                                          else "No laboratory geometry available to display.")
            self.top_view_loaded = True
        self.state.top_view_position = frame_position(self.sources.get("transform"))

    def update_primary_view(self):
        if self.state.camera != "None":
            self.viewport.update()

    def refresh_field(self):
        if not self.state.field_arrays or "field" not in self.state.visible:
            return
        name = self.state.field_array
        if name == ChargeDensity.ARRAY:
            self.density.update(self.sources["particles"], self.scene["charges"][self.state.bunch])
            source = self.density.source
        else:
            source = self.sources["volume"]
            source.UpdatePipeline()
        self.fields.update(source, name, self.state.field_mode, self.state.field_component,
                           self.state.slice_axis, self.state.slice_fraction, self.state.field_palette,
                           self.field_ranges.get(self.range_key()), self.state.volume_opacity)

    def update_field_style(self):
        self.refresh_field()
        self.update_primary_view()

    def slice_settings(self, axis, fraction):
        if axis not in ("X", "Y", "Z"):
            return
        try:
            value = float(fraction)
        except (TypeError, ValueError):
            return
        if 0 <= value <= 1:
            self.state.slice_axis, self.state.slice_fraction = axis, value
            self.update_field_style()

    def color_field(self, name, component):
        if name not in self.state.field_arrays or component not in ("Magnitude","X","Y","Z"):
            return
        self.state.field_array = name
        self.state.field_component = component if name == "E_self" else "Magnitude"
        if name != "E_self" and self.state.field_mode == "Vector arrows":
            self.state.field_mode = "Slice"
        self.sync_range()
        self.update_field_style()

    def field_mode(self, mode):
        if mode not in FIELD_MODES or not self.state.field_arrays:
            return
        if mode == "Vector arrows" and self.state.field_array != "E_self":
            return
        self.state.field_mode = mode
        self.update_field_style()

    def range_key(self):
        return self.state.field_array, self.state.field_component

    def sync_range(self):
        limits = self.field_ranges.get(self.range_key())
        self.state.fixed_range = limits is not None
        self.state.range_low, self.state.range_high = limits or ("", "")
        self.state.range_notice = ""

    def field_range(self, automatic, low=None, high=None):
        if not self.state.field_arrays:
            return
        if automatic:
            self.field_ranges.pop(self.range_key(), None)
        else:
            limits = colour_limits(low, high)
            if limits is None:
                self.state.range_notice = "Enter finite limits with minimum below maximum."
                return
            self.field_ranges[self.range_key()] = limits
        self.sync_range()
        self.update_field_style()

    def palette(self, layer, palette):
        if palette not in PALETTES:
            return
        if layer == "field":
            self.state.field_palette = palette
            self.update_field_style()
        elif layer == "particles":
            self.state.particle_palette = palette
            self.color_particles(self.state.particle_color)

    def opacity(self, value):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return
        if 0 < value <= 1:
            self.state.volume_opacity = value
            self.update_field_style()

    def particle_style(self, style, size):
        try:
            size = float(size)
        except (TypeError, ValueError):
            return
        if style not in PARTICLE_STYLES or not .25 <= size <= 5:
            return
        self.state.particle_style, self.state.particle_size = style, size
        self.style_particles()
        self.update_primary_view()

    def style_particles(self):
        source = self.sources.get("particles")
        if source is None or not self.styled or not self.state.points:
            return
        bounds = source.GetDataInformation().GetBounds()
        style, size = self.state.particle_style, self.state.particle_size
        key = (style, size, tuple(bounds) if style != "Points" else None)
        if key != self.particle_style_key and valid_bounds(bounds):
            style_particles(pv.GetDisplayProperties(source,view=self.view), bounds, style, size)
            self.particle_style_key = key

    def solid_colour(self, value, render=True):
        if not self.styled or "particles" not in self.sources:
            return
        colour = rgb(value)
        if colour is None:
            return
        display = pv.GetDisplayProperties(self.sources["particles"], view=self.view)
        display.AmbientColor = display.DiffuseColor = colour
        self.state.particle_rgb = value
        if render:
            self.refresh_particle_colours()

    def apply_geometry(self, render=True):
        source = self.sources.get("overlay")
        if source is None or not self.styled:
            return
        state = self.state
        framing = self.camera_before_none if state.camera == "None" else state.camera
        primary_visible = state.geometry_in_beamline if framing == "Beamline" else state.geometry_in_beam
        views = [(self.view, self.viewport, primary_visible)]
        if self.overview_ready:
            views.append((self.overview, self.overview_widget, state.geometry_in_beamline))
        palette = {kind: state.type_colours.get(kind, colour) for kind, colour in state.type_defaults.items()}
        all_keys = {item["key"] for item in state.elements}
        hidden_types, hidden_elements = set(state.hidden_types), set(state.hidden_elements)
        groups = {}
        for item in state.elements:
            key, selector = item["key"], item["selector"]
            if key in hidden_elements or item["type"] in hidden_types:
                continue
            if selector not in self.cleared and state.geometry_style != "Hidden":
                groups.setdefault(state.geometry_style, set()).add(key)
            if selector in self.entered and state.passed_style != "Hidden":
                groups.setdefault(state.passed_style, set()).add(key)

        def resolve(keys):
            return block_styles(state.elements, state.geometry_opacity, palette, hidden_types,
                                all_keys - keys, state.type_opacities, state.element_opacities, state.individual_colours)

        props, entries = resolve(set().union(*groups.values()))
        layers = []
        if len(groups) == 2:
            if self.second_geometry is None:
                self.second_geometry = pv.PassThrough(registrationName="Beamline wireframe", Input=source)
            layers = [(source, "Surface", resolve(groups["Surface"])[0]),
                      (self.second_geometry, "Wireframe", resolve(groups["Wireframe"])[0])]
        elif groups:
            layers = [(source, next(iter(groups)), props)]
        self.passage_planes.detach()
        clip = (self.passage_planes.z is not None and state.crossing == "Continuous" and
                state.geometry_style != state.passed_style)
        for view, widget, visible in views:
            if not layers:
                pv.Hide(source, view)
            if len(layers) < 2 and self.second_geometry is not None:
                pv.Hide(self.second_geometry, view)
            for proxy, representation, properties in layers:
                display = pv.Show(proxy, view)
                set_geometry_display(display, properties, bool(palette), state.geometry_opacity, representation)
                if clip:
                    plane = self.passage_planes.ahead if representation == state.geometry_style else self.passage_planes.behind
                    self.passage_planes.attach(display, plane)
                display.Visibility = visible
            set_geometry_legend(view, entries, visible and state.element_legend)
            if render and state.camera != "None" and (view is self.view or state.camera == "Both"):
                widget.update()

    def update_passage(self):
        source, particles = self.sources.get("overlay"), self.sources.get("particles")
        z = None
        if self.state.passage and source and particles and self.state.points:
            z = passage_position(particles.GetDataInformation().GetBounds())
        availability_changed = (self.passage_planes.z is None) != (z is None)
        self.passage_planes.move(z)
        entered, cleared = element_passage(source, z) if z is not None else (set(), set())
        if self.state.crossing == "Entrance":
            cleared = entered
        elif self.state.crossing == "Exit":
            entered = cleared
        changed = entered != self.entered or cleared != self.cleared
        self.entered, self.cleared = entered, cleared
        self.state.passed_count = len(cleared)
        self.state.crossing_count = len(entered) - len(cleared)
        return availability_changed or changed

    def geometry_settings(self, key, value):
        if key in ("geometry_style", "passed_style"):
            if value not in GEOMETRY_STYLES:
                return
        elif key == "crossing":
            if value not in ("Continuous", "Entrance", "Exit"):
                return
        elif key == "passage":
            if not isinstance(value, bool):
                return
        else:
            return
        self.state[key] = value
        self.update_passage()
        self.apply_geometry()

    def geometry_opacity(self, value):
        try:
            opacity = float(value)
        except (TypeError, ValueError):
            return
        if 0 <= opacity <= 1:
            self.state.geometry_opacity = opacity
            self.apply_geometry()

    def accepts_geometry_edit(self, scope, key):
        if scope == "type":
            return key in self.state.type_defaults
        return scope == "element" and any(item["key"] == key for item in self.state.elements)

    def beamline_visibility(self, scope, key, visible):
        if not self.accepts_geometry_edit(scope, key):
            return
        target = "hidden_types" if scope == "type" else "hidden_elements"
        hidden = set(self.state[target])
        if visible:
            hidden.discard(key)
        else:
            hidden.add(key)
        self.state[target] = sorted(hidden)
        self.apply_geometry()

    def beamline_opacity(self, scope, key, value=None):
        if not self.accepts_geometry_edit(scope, key):
            return
        if value is not None:
            try:
                value = float(value)
            except (TypeError, ValueError):
                return
            if not 0 <= value <= 1:
                return
        target = "type_opacities" if scope == "type" else "element_opacities"
        self.set_geometry_override(target, key, value)

    def beamline_colour(self, scope, key, value=None):
        if not self.accepts_geometry_edit(scope, key) or (value is not None and rgb(value) is None):
            return
        target = "type_colours" if scope == "type" else "individual_colours"
        self.set_geometry_override(target, key, value)

    def set_geometry_override(self, target, key, value):
        overrides = dict(self.state[target])
        if value is None:
            overrides.pop(key, None)
        else:
            overrides[key] = value
        self.state[target] = overrides
        self.apply_geometry()

    def element_legend(self, enabled):
        self.state.element_legend = bool(enabled)
        self.apply_geometry()

    def color_particles(self, name, component=None):
        if not self.styled or name not in self.state.available_colors:
            return
        source = self.sources["particles"]
        display = pv.GetDisplayProperties(source,view=self.view)
        if display.ColorArrayName.GetArrayName():
            display.SetScalarBarVisibility(self.view, False)
        info = source.PointData[name] if name != "Solid" else None
        n = info.GetNumberOfComponents() if info is not None else 0
        choices = ["Magnitude"] + ["XYZ"[i] if i < 3 else str(i) for i in range(n)] if n > 1 else []
        if component is None:
            component = self.state.particle_component if name == self.state.particle_color else "Magnitude"
        if component not in choices:
            component = "Magnitude"
        self.state.particle_components, self.state.particle_component = choices, component
        index = choices.index(component) - 1 if choices else 0
        self.state.particle_color = name
        if info is None:
            self.state.particle_limits = None
            pv.ColorBy(display, None)
        else:
            colour = ("POINTS", name, str(index) if index >= 0 else "Magnitude")
            pv.ColorBy(display, colour, separate=True)
            self.update_particle_range(change_palette=True)
            bar = pv.GetScalarBar(display.LookupTable, self.view)
            bar.Title = name
            bar.ComponentTitle = component if n > 1 else ""
            display.SetScalarBarVisibility(self.view,"particles" in self.state.visible)
        self.refresh_particle_colours()

    def particle_quantity(self):
        state = self.state
        component = state.particle_components.index(state.particle_component) - 1 if state.particle_components else -1
        return state.particle_color, component

    def set_particle_range(self, mode):
        if mode not in ("Frame", "Run", "Hold", "Fit") or self.state.particle_color == "Solid":
            return
        if mode == "Run" and not self.state.has_run_ranges:
            return
        if mode == "Fit":
            if not self.update_particle_range(fit_now=True):
                return
            self.state.particle_range_mode = "Hold"
        else:
            self.state.particle_range_mode = mode
            self.update_particle_range()
        self.refresh_particle_colours()

    def update_particle_range(self, change_palette=False, fit_now=False):
        name, index = self.particle_quantity()
        if name == "Solid":
            return False
        particles = self.sources["particles"]
        info = particles.PointData.GetArray(name)
        if info is None:
            return False
        vector = info.GetNumberOfComponents() > 1
        index = index if vector else 0
        key = self.state.bunch, name, index
        previous = self.particle_ranges.get(key)
        limits = finite_component_range(info, index)
        mode = self.state.particle_range_mode
        if not fit_now and mode == "Run" and self.state.has_run_ranges:
            history = ParticleRangeHistory.limits(self.sources["ranges"], name, index) or previous
            if history is not None:
                limits = (min(history[0], limits[0]), max(history[1], limits[1])) if limits else history
        elif not fit_now and mode == "Hold" and previous is not None:
            limits = previous
        if limits is None:
            if change_palette:
                self.state.particle_limits = None
            return False
        change_palette = change_palette or self.state.particle_limits is None
        if change_palette or previous != limits:
            display = pv.GetDisplayProperties(particles, view=self.view)
            style_colours(display, self.state.particle_palette, limits, change_palette=change_palette,
                          vector_index=index if vector else None)
            self.particle_ranges[key] = limits
            self.state.particle_limits = list(limits)
        return True

    def match_overview_particle_colour(self):
        source = self.sources.get("particles")
        if source and self.overview_ready:
            primary = pv.GetDisplayProperties(source, view=self.view)
            overview = pv.GetDisplayProperties(source, view=self.overview)
            overview.ColorArrayName = primary.ColorArrayName.GetData()
            overview.LookupTable = primary.LookupTable
            overview.AmbientColor = primary.AmbientColor.GetData()
            overview.DiffuseColor = primary.DiffuseColor.GetData()

    def refresh_particle_colours(self):
        self.match_overview_particle_colour()
        if self.state.trail_on:
            self.update_trails(redraw=True)
        self.update_particle_views()

    def update_particle_views(self):
        self.update_primary_view()
        if self.overview_ready and self.state.camera == "Both":
            self.overview_widget.update()

    def update_direction_buttons(self):
        if not self.styled or self.state.camera == "None":
            return
        # Read the local VTK pose so dragging the camera while paused updates the toolbar too.
        primary = self.directions.matching(self.view)
        if self.state.primary_directions != primary:
            self.state.primary_directions = primary
        if self.state.camera == "Both" and self.overview_ready:
            overview = self.directions.matching(self.overview)
            if self.state.overview_directions != overview:
                self.state.overview_directions = overview

    def direction(self, axis, pane):
        if not self.styled or self.state.camera == "None" or axis not in self.directions.axes:
            return
        view, widget = self.view, self.viewport
        if self.state.camera == "Both" and pane == "Beamline":
            if not self.overview_ready:
                return
            view, widget = self.overview, self.overview_widget
        self.directions.select(view, axis)
        self.sync_angles(source=view)
        widget.update()

    def domain_settings(self, mode, rank):
        if mode not in DOMAIN_MODES or not self.state.domain_ranks:
            return
        if not isinstance(rank, int) or not 0 <= rank < self.state.domain_ranks:
            return
        self.state.domain_mode, self.state.domain_rank = mode, rank
        self.show_domain()
        self.update_particle_views()

    def show_domain(self):
        if self.domain is not None:
            views = [self.view, self.overview] if self.overview_ready else [self.view]
            mode = self.state.domain_mode if self.state.domain_ranks else "Off"
            self.domain.select(mode, self.state.domain_rank, views)

    def fit_domain(self, pane):
        if self.domain is None or self.domain.active is None or self.state.camera == "None":
            return
        self.domain.active.UpdatePipeline()
        bounds = self.domain.active.GetDataInformation().GetBounds()
        if valid_bounds(bounds):
            secondary = self.state.camera == "Both" and pane == "Beamline"
            view = self.overview if secondary else self.view
            view.ResetCamera(bounds)
            view.CenterOfRotation = [(bounds[i] + bounds[i+1]) / 2 for i in (0, 2, 4)]
            (self.overview_widget if secondary else self.viewport).update()

    def losses_enabled(self, enabled):
        self.state.loss_on = bool(enabled)
        if enabled:
            if self.losses is None:
                self.losses = ParticleLosses(self.session)
                self.losses.add_view(self.view)
            if self.overview_ready:
                self.losses.add_view(self.overview)
            self.update_losses()
        elif self.losses is not None:
            self.losses.set_visible(False)
        self.update_particle_views()

    def update_losses(self):
        source = self.sources.get("transform")
        if self.state.step is not None:
            frame = transform(source) if source is not None else None
            self.state.loss_count = self.losses.update(self.state.bunch, self.state.step, frame)

    def trails_enabled(self, enabled):
        if not self.state.has_ids:
            return
        if self.trails is None:
            self.trails = ParticleTrails(self.view)
        if self.overview_ready:
            self.trails.add_view(self.overview)
        self.state.trail_on = bool(enabled)
        if enabled:
            if self.trails.history and self.trails.history[-1].step != self.state.step:
                self.trails.reset()
            self.update_trails(redraw=True)
        else:
            self.trails.hide()
            self.state.trail_points = self.state.trail_selected = 0
        self.update_particle_views()

    def update_trails(self, redraw=False, resample=False):
        state = self.state
        if state.trail_on and "transform" in self.sources:
            amount = state.trail_count if state.trail_mode == "Count" else state.trail_percent
            particles = self.sources["particles"]
            display = pv.GetDisplayProperties(particles, view=self.view)
            lut = display.LookupTable if state.particle_color != "Solid" else None
            self.trails.sample(state.step, particles, self.sources["transform"], state.trail_mode,
                               amount, state.trail_length, self.particle_quantity(),
                               lut.GetClientSideObject() if lut else None, rgb(state.particle_rgb), redraw, resample)
        state.trail_selected = len(self.trails.history[-1].ids) if self.trails.history else 0
        state.trail_points = self.trails.data.GetNumberOfPoints()

    def trail_settings(self, key, value):
        if key == "trail_mode":
            if value not in ("Count", "Percent"):
                return
        elif key in ("trail_count", "trail_length", "trail_percent"):
            try:
                value = float(value) if key == "trail_percent" else int(value)
            except (ValueError, TypeError, OverflowError):
                return
            if value < (2 if key == "trail_length" else 0) or (key == "trail_percent" and not 0 <= value <= 100):
                return
        else:
            return
        if self.state[key] == value:
            return
        self.state[key] = value
        if self.state.trail_on:
            self.update_trails(resample=key != "trail_length")
            self.update_particle_views()

    def update_overview(self, refit=False, restore=False):
        overlay = self.sources.get("overlay")
        if overlay is None:
            return
        bounds = overlay.GetDataInformation().GetBounds()
        if not valid_bounds(bounds):
            return
        center = [(bounds[i]+bounds[i+1])/2 for i in (0, 2, 4)]
        new_view = not self.overview_ready
        if new_view:
            create_views(self.overview_layout, ["SCENE"], [1.], self.scene["angles"][:1],
                         self.sources.get("particles"), None, overlay, self.overview)
            self.overview.CameraParallelProjection = 1
            self.overview_ready = True
            self.match_overview_particle_colour()
            if self.trails is not None:
                self.trails.add_view(self.overview)
            if self.losses is not None:
                self.losses.add_view(self.overview)
            if self.domain is not None:
                self.domain.show(self.overview)
            pv.SetActiveView(self.view)
        if new_view or refit:
            self.overview.ResetCamera(bounds)
            self.overview.SynchronizeCameraProperties()
            self.overview.CenterOfRotation = center
            radius = .5 * math.hypot(*(bounds[i+1]-bounds[i] for i in (0, 2, 4)))
            width, height = self.overview.ViewSize
            self.overview_aspect = max(1., height / max(1, width))
            self.overview.CameraParallelScale = max(radius, 1e-12) * 1.05 * self.overview_aspect
        if restore and "Beamline" in self.cameras:
            self.restore_camera("Beamline", self.overview)
        self.update_camera_motion(self.overview, "Beamline")
        if new_view:
            self.apply_geometry(render=False)
        if self.state.camera == "Both":
            self.overview_widget.update()

    def resize_overview(self, *_):
        if self.overview_ready:
            width, height = self.overview.ViewSize
            if width > 1 and height > 1:
                aspect = max(1., height / width)
                self.overview.CameraParallelScale *= aspect / self.overview_aspect
                self.overview_aspect = aspect

    def couple_angles(self, enabled, pane):
        if self.state.camera != "Both":
            return
        self.state.coupled = bool(enabled)
        self.angle_link = CameraAngleLink() if enabled else None
        self.sync_angles(source=self.overview if pane == "Beamline" else self.view)

    def sync_angles(self, source=None):
        if self.angle_link and self.state.camera == "Both" and self.overview_ready:
            target = self.angle_link.sync(self.view, self.overview, source)
            if target is not None:
                (self.viewport if target is self.view else self.overview_widget).update()

    def camera(self, name):
        old = self.state.camera
        if name == old or name not in ("None", "Bunch", "Beamline", "Both"):
            return
        if name == "None":
            self.camera_before_none = old
            self.state.camera = name
            return
        if old == "None":
            old = self.camera_before_none
        if name in ("Beamline", "Both") and "overlay" not in self.sources:
            return
        old_primary = "Beamline" if old == "Beamline" else "Bunch"
        primary = "Beamline" if name == "Beamline" else "Bunch"
        self.state.camera = name
        if old == "Both" and name != "Both" and self.overview_ready:
            self.save_camera("Beamline", self.overview)
        if primary != old_primary:
            self.save_camera(old_primary, self.view)
            if primary in self.cameras:
                self.restore_camera(primary, self.view)
            else:
                self.fit("overlay" if primary == "Beamline" else "particles")
            self.update_camera_motion(self.view, primary)
            self.apply_geometry(render=False)
        if name == "Both":
            self.angle_link = CameraAngleLink() if self.state.coupled else None
            self.update_overview(restore=old != "Both")
            self.sync_angles(source=self.overview if old == "Beamline" else self.view)
        self.update_primary_view()

    def save_camera(self, role, view):
        view.SynchronizeCameraProperties()
        self.cameras[role] = {key: view.GetProperty(key).GetData() for key in CAMERA_PROPERTIES}

    def restore_camera(self, role, view):
        for key, value in self.cameras[role].items():
            setattr(view, key, value)

    def fit_views(self):
        self.fit("overlay" if self.state.camera == "Beamline" else "particles")
        if self.state.camera == "Both":
            self.update_overview(refit=True)

    def update_camera_motion(self, view, role, recenter=False):
        beamline = role == "Beamline"
        motion = self.beamline_camera if beamline else self.bunch_camera
        follow = self.state.follow_beamline if beamline else self.state.follow_beam
        frame = center = source = None
        if follow:
            if self.state.points:
                source = self.sources.get("particles")
        else:
            if "transform" in self.sources:
                frame = transform(self.sources["transform"])
            if frame is None and beamline:
                # The lattice bounds still give its translation without frame metadata.
                source = self.sources.get("overlay")
        if source is not None:
            bounds = source.GetDataInformation().GetBounds()
            if valid_bounds(bounds):
                center = [(bounds[i] + bounds[i+1]) / 2 for i in (0, 2, 4)]
        # A wide beamline view can be fitted before the selected bunch has emitted any particles.
        if beamline and follow and motion.center is None:
            recenter = True
        motion.update(view, follow or source is not None, center, frame, recenter)

    def follow(self, role, enabled):
        if role not in ("Bunch", "Beamline") or self.state.camera not in (role, "Both"):
            return
        key = "follow_beamline" if role == "Beamline" else "follow_beam"
        if self.state[key] == bool(enabled):
            return
        self.state[key] = bool(enabled)
        overview = role == "Beamline" and self.state.camera == "Both"
        view = self.overview if overview else self.view
        self.update_camera_motion(view, role, recenter=bool(enabled))
        (self.overview_widget if overview else self.viewport).update()

    def open_drawer(self, name):
        if name not in ("Particle Visualization", "Beamline Visualization", "Steering", "Capture"):
            return
        self.state.drawer_open = self.state.drawer != name or not self.state.drawer_open
        self.state.drawer = name

    def capture_state(self):
        self.state.recording = self.capture.manifest is not None
        self.state.encoding = self.capture.encoder is not None
        self.state.capture_notice = (f"{self.capture.frames} frames" if self.capture.manifest else self.capture.notice)
        self.state.capture_history = self.capture.gallery.history

    def snapshot(self):
        if self.state.display_step is not None and self.state.camera != "None":
            try:
                self.capture.snapshot(self.view, self.state.display_step,
                                      self.overview if self.state.camera == "Both" else None)
            except (OSError, RuntimeError) as error:
                self.capture.notice = f"PNG capture failed: {error}"
            self.capture_state()

    def record(self, interval):
        try:
            value = int(interval)
        except (TypeError,ValueError):
            return
        if not 1 <= value <= 10000 or self.state.display_step is None or self.state.camera == "None":
            return
        try:
            self.capture.start(value)
        except OSError as error:
            self.capture.cancel(error)
            self.capture_state()
            return
        self.refresh()

    def end_recording(self):
        self.capture.stop()
        self.capture_state()

    def pause(self, paused):
        live.PauseCatalyst(self.link, paused)
        self.state.paused = paused
        self.state.flush()

    def geometry_visibility(self, role, enabled):
        if role not in ("Bunch", "Beamline") or "overlay" not in self.sources:
            return
        key = "geometry_in_beam" if role == "Bunch" else "geometry_in_beamline"
        self.state[key] = bool(enabled)
        self.apply_geometry()

    def visibility(self, role, enabled):
        if role not in ("particles", "field") or role not in self.state.layers:
            return
        roles = set(self.state.visible)
        if enabled: roles.add(role)
        else: roles.discard(role)
        self.set_visible([r for r in self.state.layers if r in roles])

    def set_visible(self, roles, render=True):
        self.state.visible = list(roles)
        if not self.styled:
            return
        for role in self.state.layers:
            if role == "field" and self.state.field_arrays:
                if role in roles:
                    self.refresh_field()
                else:
                    self.fields.hide()
            elif role != "overlay":
                display = pv.GetDisplayProperties(self.sources[role], view=self.view)
                display.Visibility = role in roles
                if role == "particles" and self.state.particle_color != "Solid":
                    display.SetScalarBarVisibility(self.view, role in roles)
        if "overlay" in self.sources:
            self.apply_geometry(render=False)
        if render:
            self.update_primary_view()
            if self.state.camera == "Both" and self.overview_ready:
                self.overview_widget.update()

    def fit(self, role, include_trails=False):
        source = self.sources.get(role)
        if not source:
            return False
        bounds = source.GetDataInformation().GetBounds()
        if not valid_bounds(bounds):
            return False
        if include_trails and role == "particles" and self.state.trail_on and self.state.trail_points:
            trail_bounds = self.trails.data.GetBounds()
            if valid_bounds(trail_bounds):
                bounds = [(min if i % 2 == 0 else max)(p, t) for i, (p, t) in enumerate(zip(bounds, trail_bounds))]
        self.view.ResetCamera(bounds)
        self.view.SynchronizeCameraProperties()
        self.view.CenterOfRotation = [(bounds[i] + bounds[i+1]) / 2 for i in (0, 2, 4)]
        self.update_primary_view()
        return True

    def steering(self):
        manager = self.link.GetInsituProxyManager()
        return manager.GetProxy("sources", "SteeringParameters_SCALARS") if manager else None

    def select(self, selected, **_):
        proxy = self.steering()
        prop = proxy.GetProperty(selected) if proxy and selected in self.controls else None
        self.state.loaded_parameter = selected if prop else ""
        self.state.value = format(prop.GetElement(0), ".15g") if prop else ""
        self.state.members = self.control_docs.get(selected, "")
        self.state.needs_confirmation = selected in self.confirmations
        self.state.confirmed = False
        self.state.notice = ""

    def apply(self, key, value, confirmed):
        proxy = self.steering()
        if key != self.state.selected or key != self.state.loaded_parameter:
            return
        if key not in self.controls or not proxy or not proxy.GetProperty(key):
            return
        try:
            value = float(value)
            if not math.isfinite(value):
                raise ValueError
        except (ValueError, TypeError):
            self.state.notice = "Enter a finite number."
            return
        if key in self.confirmations:
            if confirmed is not True:
                self.state.notice = "Confirm the common setting for all matched elements."
                return
            proxy.GetProperty(self.confirmations[key]).SetElement(0, 1)
        proxy.GetProperty(key).SetElement(0, value)
        proxy.UpdateVTKObjects()
        self.link.GetInsituProxyManager().Modified()
        self.state.confirmed = False
        self.state.notice = f"Submitted {self.controls[key]} = {value:g}"

if __name__ == "__main__":
    server = get_server(client_type="vue3")
    viewer = BeamViewer(server, Path(os.environ["OPALX_LIVE_SESSION"]), os.getenv("OPALX_LIVE_PROXY_XML"))
    port = int(os.environ["OPALX_WEB_PORT"])
    try:
        server.start(host="127.0.0.1", port=port, open_browser=False,
                     show_connection_info=False, timeout=0)
    except OSError as error:
        if error.errno != errno.EADDRINUSE:
            raise
        message = f"Browser port {port} is already in use. Choose another SERVICE_PORT or use 0 for automatic allocation."
        (viewer.session / "startup-error").write_text(message)
        sys.exit(message)
