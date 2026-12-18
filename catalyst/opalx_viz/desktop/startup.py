"""ParaView GUI startup script for the native --live listener launched by OPALX."""
import os
from pathlib import Path
import sys

# ParaView executes --script in the shell namespace, without setting __file__.
if __name__ == "__main__":
    sys.path.insert(0, os.environ["OPALX_LIVE_PROFILES"])
from opalx_viz.trame.dependencies import load_numpy

load_numpy()
from paraview import servermanager as sm
from paraview import simple as pv
from opalx_viz.live.session import pause_at, read_json
from opalx_viz.rendering.views import apply_styles, create_views
from opalx_viz.desktop.steering import enable_steering, on_live_listener


class LiveDesktop:
    def __init__(self, session):
        proxy_xml = os.environ.get("OPALX_LIVE_PROXY_XML")
        if proxy_xml:
            pv.LoadPlugin(proxy_xml, remote=False)
        self.directory = session
        self.display = sm.ActiveConnection
        view = pv.GetActiveView()
        self.first_view = view if view is not None and view.IsA("vtkSMRenderViewProxy") else None
        self.layout = pv.GetLayout(view) if self.first_view is not None else pv.CreateLayout(name="OPALX Live")
        self.sources = {}
        self.views = []
        self.field_displays = []
        self.framed = False
        self.colored = False
        # ParaView processes --script before --live. Arm the pause before the listener starts.
        self.observer = on_live_listener(self.prepare)

    def prepare(self, link):
        if os.environ.get("OPALX_LIVE_PROXY_XML"):
            enable_steering(link)
        link.GetProperty("SimulationPaused").SetElement(0, int(pause_at(self.directory) != "NEVER"))
        link.AddObserver("ConnectionCreatedEvent", self.subscribe)
        link.AddObserver("UpdateEvent", self.update)
        (self.directory / "ready").touch()

    def subscribe(self, link, _event):
        if self.sources:
            return
        scene_file = self.directory / "scene.json"
        if not scene_file.exists():
            return
        self.scene = read_json(scene_file)
        remote = link.GetInsituProxyManager()
        if not all(remote.GetProxy("sources", name) for name in self.scene["sources"].values()):
            return
        manager = self.display.Session.GetSessionProxyManager()
        # Register the extract in the display session even when the GUI has selected the simulation.
        for role, name in self.scene["sources"].items():
            extract = link.CreateExtract("sources", name, 0)
            manager.RegisterProxy("sources", name, extract)
            self.sources[role] = sm._getPyProxy(extract)
        print("OPALX Live subscribed to " + ", ".join(self.scene["sources"].values()), flush=True)

    def update(self, link, event):
        if not self.sources:
            self.subscribe(link, event)
            return
        for source in self.sources.values():
            source.UpdatePipeline()
        if not self.views:
            # The GUI may have selected the in-situ session when the connection opened.
            pv.SetActiveConnection(self.display)
            self.views, self.field_displays = create_views(
                self.layout, self.scene["fits"], self.scene["zooms"], self.scene["angles"],
                self.sources.get("particles"), self.sources.get("field"), self.sources.get("overlay"),
                self.first_view, rows=self.scene.get("layout"))
            config = self.scene.get("configuration") or {}
            apply_styles(self.views, config.get("initial", {}), self.sources.get("particles"),
                         self.sources.get("field"), self.sources.get("overlay"), self.scene.get("geometry"))
            pv.SetActiveView(self.views[0])
        if self.field_displays and "E_self" in self.sources["field"].PointData:
            for display in self.field_displays:
                display.RescaleTransferFunctionToDataRange(False, False)
        if not self.framed:
            path = self.directory / "cameras.json"
            if path.exists():
                for view, camera in zip(self.views, read_json(path)):
                    for key, value in camera.items():
                        setattr(view, key, value)
                self.framed = True
                if os.environ.get("OPALX_LIVE_PROXY_XML"):
                    controls = link.GetInsituProxyManager().GetProxy("sources", "SteeringParameters_SCALARS")
                    if controls:
                        pv.SetActiveConnection(sm.GetConnectionFromSession(controls.GetSession()))
                        pv.SetActiveSource(sm._getPyProxy(controls))
                print(f"OPALX Live applied {len(self.views)} camera(s).", flush=True)
        for view in self.views:
            view.StillRender()


if __name__ == "__main__":
    opalx_desktop = LiveDesktop(Path(os.environ["OPALX_LIVE_SESSION"]))
