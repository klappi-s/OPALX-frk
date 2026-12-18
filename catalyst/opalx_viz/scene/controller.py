"""One OPALX Catalyst session, with shared data and independent display state."""
import argparse
import json
import math
from pathlib import Path

from opalx_viz.trame.dependencies import load_numpy

load_numpy()
from paraview import catalyst
from opalx_viz.live.session import pause_at, write_json
from opalx_viz.live.sources import LiveSources
from opalx_viz.rendering.cameras import CAMERA_PROPERTIES, DEFAULT_CAMERA_ANGLE
from opalx_viz.rendering.views import Presentation
from .sources import Sources


def _camera_angle(value):
    try:
        azimuth, elevation = map(float, value.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("expected AZIMUTH,ELEVATION in degrees") from None
    if not math.isfinite(azimuth) or not -90 <= elevation <= 90:
        raise argparse.ArgumentTypeError("expected finite angles and elevation between -90 and 90")
    return azimuth, elevation


class SceneController:
    def __init__(self, style="particles", *, particles=True, field=False, live_style=None, min_style_span=0.):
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
        parser.add_argument("--camera-fit", nargs="+", choices=("AUTO", "BEAM", "SCENE", "STYLE"), default=["AUTO"])
        parser.add_argument("--camera-angle", action="append", type=_camera_angle, metavar="AZ,EL")
        parser.add_argument("--zoom", type=float, nargs="+", default=[1.0])
        parser.add_argument("--steer", choices=("ON", "OFF"), default="OFF")
        parser.add_argument("--ippl-steering-dir", type=Path)
        parser.add_argument("--live-every", type=int, default=1)
        parser.add_argument("--visual-config", type=Path)
        args, _ = parser.parse_known_args(catalyst.get_args())
        self.fits = ["AUTO" if fit == "STYLE" else fit for fit in args.camera_fit]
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
        from vtkmodules.vtkParallelCore import vtkMultiProcessController
        if self.desktop_session:
            port = (self.desktop_session / "port").read_text().strip()
            self.options.CatalystLiveURL = f"localhost:{port}"
            if vtkMultiProcessController.GetGlobalController().GetLocalProcessId() != 0:
                self.desktop_session = None
        self.options.ExtractsOutputDirectory = str(args.extracts_output_dir.parent)
        self.options.GlobalTrigger.Frequency = 1
        # ParaView supports only timestep triggers on its Live link. OPALX
        # schedules callbacks in physical time, including additional PNG steps.
        self.live_every = args.live_every
        pause = pause_at(args.desktop_session)
        self.first_live = pause in ("START", "AFTER_EMISSION")
        self.emission_marker = (args.desktop_session / "emission-done"
                                if pause == "AFTER_EMISSION" and args.png == "ON" else None)
        self.restore_interval = self.first_live and self.live_every != 1
        self.options.CatalystLiveTrigger.Frequency = 1 if self.first_live else self.live_every

        config = json.loads(args.visual_config.read_text()) if args.visual_config else None
        if config:
            style = config["pipeline"]
            primary = config["initial"]
            images = config["images"]
            live_style = dict(element_legend=primary.get("legend", False),
                              hidden_types=primary.get("hidden_types", []),
                              passed_style=primary.get("passage", "Surface"))
        else:
            # External pipeline folders using the original Scene helper.
            primary = dict(fits=self.fits, zooms=self.zooms, angles=angles, legend=True)
            if particles:
                primary["particles"] = {}
            if field:
                primary["fields"] = {}
            if args.geometry:
                primary["geometry"] = {}
            images = [dict(name="", interval=args.extract_every, scene=primary)] if args.png == "ON" else []
        specs = [image["scene"] for image in images]
        if self.options.EnableCatalystLive or not images:
            specs.append(primary)
        self.inputs = Sources(args, any("particles" in spec for spec in specs) or bool(args.browser_bunches),
                              any("fields" in spec for spec in specs))
        self.particles = self.inputs.particles
        self.overlay = self.inputs.overlay
        self.live = LiveSources(args, self.inputs)
        self.presentations = []
        self.primary = None
        for image in images:
            presentation = Presentation(image["name"] or style, image["scene"], self.inputs, args,
                                        min_style_span, image)
            self.presentations.append(presentation)
            # An image during emission must not fix the camera for the full bunch.
            if not image["name"] and not self.emission_marker:
                self.primary = presentation
        if self.primary is None and (self.options.EnableCatalystLive or not images):
            self.primary = Presentation(style, primary, self.inputs, args, min_style_span)
            self.presentations.append(self.primary)
        main = self.primary or self.presentations[0]
        self.views, self.view = main.views, main.views[0]
        # Keep the original slice handle for custom pipelines using the Scene helper.
        self.slice = main.field_source if main.field and main.field.mode == "Slice" else None
        if self.desktop_session:
            roles = dict(particles=main.particles, field=main.field_source, overlay=main.overlay)
            manifest = self.live.description(roles)
            manifest.update(fits=main.fits, layout=main.rows, zooms=main.zooms, angles=main.angles,
                            charges=dict(zip(args.browser_bunches, args.browser_charge)),
                            geometry=str(args.geometry) if args.geometry else None,
                            live_style=live_style or {}, configuration=config or {})
            write_json(self.desktop_session / "scene.json", manifest)

        if self.emission_marker:
            self.options.EnableCatalystLive = 0

    def live_due(self, cycle):
        # OPALX skips Live callbacks during emission. In a mixed run, PNG callbacks
        # still arrive. Only rank zero checks the completion signal on those steps.
        if self.emission_marker:
            from vtkmodules.vtkParallelCore import vtkMultiProcessController
            controller = vtkMultiProcessController.GetGlobalController()
            ready = [int(controller.GetLocalProcessId() == 0 and self.emission_marker.is_file())]
            controller.Broadcast(ready, 1, 0)
            if not ready[0]:
                return False
            self.emission_marker = None
            self.options.EnableCatalystLive = 1
        if self.first_live:
            # The first requested frame can fall between two normal Live steps.
            self.first_live = False
            return True
        if self.restore_interval:
            self.options.CatalystLiveTrigger.Frequency = self.live_every
            self.restore_interval = False
        return self.options.EnableCatalystLive and cycle % self.live_every == 0

    def update(self, info):
        live_due = self.live_due(info.cycle)
        if live_due:
            for proxy in (self.particles, self.overlay):
                if proxy is not None:
                    proxy.UpdatePipeline(info.time)
            self.live.update(info.time)
        for presentation in self.presentations:
            due = presentation.writer and presentation.writer.due(info.cycle)
            initialize = not self.emission_marker and not presentation.framed
            if due or (presentation is self.primary and (live_due or initialize)):
                presentation.update(info.time)
            if due:
                presentation.writer.save(info.cycle)
        if self.desktop_session and not self.emission_marker and self.primary and self.primary.framed:
            cameras = [{key: view.GetProperty(key).GetData() for key in CAMERA_PROPERTIES} for view in self.views]
            write_json(self.desktop_session / "cameras.json", cameras)
            self.desktop_session = None

    def finalize(self):
        for presentation in self.presentations:
            presentation.finalize()
