"""Exercise Catalyst camera layouts and Live frame delivery with synthetic data in one offscreen ParaView process."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch
import json
import math
import os
import sys

resources = os.environ.get("OPALX_CATALYST_RESOURCES", str(Path(__file__).resolve().parents[2] / "catalyst"))
sys.path.insert(0, resources)
from opalx_viz.scene.controller import SceneController as Scene
from paraview import catalyst, simple as pv
from vtkmodules.vtkCommonCore import vtkDoubleArray, vtkPoints
from vtkmodules.vtkCommonDataModel import (
    vtkCellArray, vtkCompositeDataSet, vtkImageData, vtkMultiBlockDataSet, vtkPolyData,
)
from vtkmodules.vtkIOImage import vtkPNGReader
from vtkmodules.vtkIOXML import vtkXMLMultiBlockDataWriter

from opalx_viz.desktop.startup import LiveDesktop
from opalx_viz.config import configuration


def simulation_source():
    # The particle lies beyond the mesh so the SCENE and AUTO centers differ.
    grid = vtkImageData()
    grid.SetDimensions(5, 5, 5)
    grid.SetOrigin(1, 2, 3)
    grid.SetSpacing(.2, .2, .2)
    field = vtkDoubleArray()
    field.SetName("E_self")
    field.SetNumberOfComponents(3)
    for i in range(grid.GetNumberOfCells()):
        field.InsertNextTuple3(i + 1, 2, 3)
    grid.GetCellData().AddArray(field)

    points = vtkPoints()
    points.InsertNextPoint(3, 2.4, 3.4)
    vertices = vtkCellArray()
    vertices.InsertNextCell(1)
    vertices.InsertCellPoint(0)
    particles = vtkPolyData()
    particles.SetPoints(points)
    particles.SetVerts(vertices)

    collection = vtkMultiBlockDataSet()
    for i, (name, block) in enumerate((("mesh", grid), ("particles", particles))):
        collection.SetBlock(i, block)
        collection.GetMetaData(i).Set(vtkCompositeDataSet.NAME(), name)
    proxy = pv.TrivialProducer(registrationName="particle_bunch_0")
    proxy.GetClientSideObject().SetOutput(collection)
    return proxy


class CameraLayoutTest(TestCase):
    def setUp(self):
        # Each case models a separate simulation with the same registered source names.
        self.addCleanup(self.close_session)

    def close_session(self):
        # Destroy representations before their offscreen OpenGL contexts.
        for view in pv.GetViews():
            for representation in list(view.Representations):
                pv.Delete(representation)
            layout = pv.GetLayout(view)
            if layout is not None:
                layout.RemoveView(view)
            pv.Delete(view)
        pv.ResetSession()

    # Three equal panels share the slice and particles. SCENE includes the outlying
    # particle, AUTO fits the mesh, both use the oblique default, and 2x zoom doubles magnification. A later frame
    # preserves an edited camera. Only the scheduled cycle should write the full PNG.
    def test_layout_and_cadence(self):
        source = simulation_source()
        with TemporaryDirectory() as tmp:
            images = Path(tmp) / "png_extracts"
            images.mkdir()
            args = ["--live", "OFF", "--png", "ON", "--extracts_output_dir", str(Path(tmp) / "vtk_extracts"),
                    "--extract-every", "2", "--camera-fit", "SCENE", "AUTO", "AUTO", "--zoom", "1", "1", "2"]
            with patch.object(catalyst, "get_args", return_value=args), \
                 patch.object(pv, "PVTrivialProducer", return_value=source):
                scene = Scene("combined", particles=True, field=True)
            self.addCleanup(scene.finalize)
            scene.update(SimpleNamespace(time=0., cycle=1))
            whole, normal, close = scene.views
            for view in scene.views:
                x, y, z = (p - f for p, f in zip(view.CameraPosition, view.CameraFocalPoint))
                self.assertAlmostEqual(math.degrees(math.atan2(-x, -z)), 37)
                self.assertAlmostEqual(math.degrees(math.atan2(y, math.hypot(x, z))), 12)
                self.assertGreater(view.CameraViewUp[1], 0)
            self.assertAlmostEqual(whole.CameraFocalPoint[0], 2.0, places=5)
            self.assertAlmostEqual(normal.CameraFocalPoint[0], 1.4, places=5)
            self.assertAlmostEqual(scene.slice.SliceType.Origin[0], 1.4, places=5)
            self.assertEqual(scene.slice.GetDataInformation().GetNumberOfPoints(), 25)
            half_angle = math.tan(math.radians(normal.CameraViewAngle) / 2)
            self.assertAlmostEqual(half_angle / math.tan(math.radians(close.CameraViewAngle) / 2), 2)
            self.assertEqual(list(images.iterdir()), [])
            normal.CameraPosition = [6., 7., 8.]
            scene.update(SimpleNamespace(time=1., cycle=2))
            self.assertEqual(list(normal.CameraPosition), [6., 7., 8.])
            image = images / "combined_000002.png"
            self.assertEqual(list(images.iterdir()), [image])
            reader = vtkPNGReader()
            reader.SetFileName(str(image))
            reader.Update()
            self.assertEqual(reader.GetOutput().GetDimensions(), (2400, 600, 1))

    # An outlying particle distinguishes BEAM from the AUTO mesh and the SCENE union.
    # The first row splits in half and the last camera occupies the entire second row.
    def test_mixed_panel_rows(self):
        source = simulation_source()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "visualization.json"
            config.write_text(json.dumps(configuration(SimpleNamespace(
                deck=root, pipeline="particles", preset=None, features="default",
                interval=1, live=False, png=True, mesh=True, trame=False, geometry=False,
                camera_fit=None, camera_angle=None, zoom=None,
                output=[["PANELS", "1", "particles=yellow-points", "fields=electric-magnitude",
                         "fit=AUTO", "fit=BEAM", "fit=SCENE", "layout=2", "layout=1"]]))))
            args = ["--live", "OFF", "--png", "ON", "--extract-every", "1",
                    "--extracts_output_dir", str(root / "vtk_extracts"), "--visual-config", str(config)]
            with patch.object(catalyst, "get_args", return_value=args), patch.object(
                    pv, "PVTrivialProducer", return_value=source):
                scene = Scene()
            self.addCleanup(scene.finalize)
            scene.update(SimpleNamespace(time=0., cycle=1))
            for view, center in zip(scene.views, (1.4, 3., 2.)):
                self.assertAlmostEqual(view.CameraFocalPoint[0], center, places=5)
            left, right, lower = scene.views
            top_left, top_right, bottom = [view.GetClientSideObject().GetPosition() for view in scene.views]
            self.assertEqual(top_left[1], top_right[1])
            self.assertLess(top_left[0], top_right[0])
            self.assertEqual(top_left[0], bottom[0])
            self.assertLess(top_left[1], bottom[1])
            self.assertAlmostEqual(left.ViewSize[0], right.ViewSize[0], delta=1)
            self.assertAlmostEqual(lower.ViewSize[0], 2 * left.ViewSize[0], delta=2)
            self.assertAlmostEqual(lower.ViewSize[1], left.ViewSize[1], delta=1)
            reader = vtkPNGReader()
            reader.SetFileName(str(root / "png_extracts/PANELS/PANELS_000001.png"))
            reader.Update()
            self.assertEqual(reader.GetOutput().GetDimensions(), (1600, 1200, 1))

    # Applying a trame preset to the same field and particles must select the same center
    # as the PNG camera, including SCENE without a lattice. Only the browser controls are mocked.
    def test_browser_mixed_camera(self):
        from opalx_viz.trame.settings import BrowserSettings
        source = simulation_source()
        with TemporaryDirectory() as tmp:
            args = ["--live", "OFF", "--png", "OFF", "--extracts_output_dir", tmp, "--extract-every", "1"]
            with patch.object(catalyst, "get_args", return_value=args), patch.object(
                    pv, "PVTrivialProducer", return_value=source):
                scene = Scene("combined", particles=True, field=True)
            self.addCleanup(scene.finalize)
            scene.update(SimpleNamespace(time=0., cycle=1))
            app = Mock(view=scene.view, sources=dict(particles=scene.particles, volume=scene.inputs.mesh),
                       fields=SimpleNamespace(display=scene.primary.field_displays[0]))
            settings = BrowserSettings(app)
            for fit, center in (("AUTO", 1.4), ("BEAM", 3.), ("SCENE", 2.)):
                with self.subTest(fit=fit):
                    settings.cameras(dict(fields={}, particles={}, fits=[fit], angles=[[37, 12]], zooms=[1.]))
                    self.assertAlmostEqual(scene.view.CameraFocalPoint[0], center, places=5)

    # Render all four field styles together. The planes must keep independent normals,
    # the joined slices must carry E_self and glyph lengths must follow the current peak.
    def test_field_outputs(self):
        source = simulation_source()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "visualization.json"
            names = dict(X="slice-x-electric-magnitude", Y="slice-y-electric-magnitude",
                         XY="slices-xy-electric-magnitude", ARROWS="glyphs-electric-vector")
            config.write_text(json.dumps(configuration(SimpleNamespace(
                deck=root, pipeline="particles", preset=None, features="default",
                interval=1, live=False, png=True, mesh=True, trame=False, geometry=False,
                camera_fit=None, camera_angle=None, zoom=None,
                output=[[key, "1", "fields=" + name, "resolution=320", "resolution=240"]
                        for key, name in names.items()]))))
            args = ["--live", "OFF", "--png", "ON", "--extract-every", "1",
                    "--extracts_output_dir", str(root / "vtk_extracts"), "--visual-config", str(config)]
            with patch.object(catalyst, "get_args", return_value=args), patch.object(
                    pv, "PVTrivialProducer", return_value=source):
                scene = Scene()
            self.addCleanup(scene.finalize)
            scene.update(SimpleNamespace(time=0., cycle=1))
            x, y, xy, arrows = [panel.field_source for panel in scene.presentations]
            self.assertEqual(list(x.SliceType.Normal), [1., 0., 0.])
            self.assertEqual(list(y.SliceType.Normal), [0., 1., 0.])
            self.assertEqual(xy.GetDataInformation().GetNumberOfPoints(), 50)
            self.assertEqual(xy.PointData["E_self"].GetNumberOfComponents(), 3)
            self.assertEqual(arrows.OrientationArray.GetArrayName(), "E_self")
            self.assertEqual(arrows.ScaleArray.GetArrayName(), "E_self")
            peak = scene.inputs.points.PointData["E_self"].GetRange(-1)[1]
            self.assertAlmostEqual(arrows.ScaleFactor * peak, .08)
            self.assertGreater(arrows.GetDataInformation().GetNumberOfPoints(), 0)
            self.assertEqual({p.parent.name for p in root.rglob("*.png")}, set(names))
            producer = source.GetClientSideObject()
            grid = producer.GetOutputDataObject(0).GetBlock(0)
            grid.SetOrigin(5., 6., 7.)
            values = grid.GetCellData().GetArray("E_self")
            for i in range(values.GetNumberOfTuples()):
                values.SetTuple3(i, 0., 0., 0.)
            values.Modified()
            grid.Modified()
            producer.Modified()
            scene.update(SimpleNamespace(time=1., cycle=2))
            self.assertAlmostEqual(x.SliceType.Origin[0], 5.4, places=5)
            self.assertAlmostEqual(y.SliceType.Origin[1], 6.4, places=5)
            self.assertEqual(arrows.ScaleFactor, 0.)

    # Resume after step 2. The two independent views share input data, preserve their
    # own camera settings and both write real PNG files on the common multiple.
    def test_named_sequences(self):
        source = simulation_source()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "visualization.json"
            config.write_text(json.dumps(configuration(SimpleNamespace(
                deck=root, pipeline="particles", preset=None, features="default",
                interval=2, live=False, png=True, mesh=True, trame=False, geometry=False,
                camera_fit=None, camera_angle=None, zoom=None,
                output=[["A", "2", "preset=default", "resolution=320", "resolution=240"],
                        ["B", "3", "fields=electric-magnitude", "angle=90", "angle=0"]]))))
            args = ["--live", "OFF", "--png", "ON", "--extract-every", "2",
                    "--extracts_output_dir", str(root / "vtk_extracts"), "--visual-config", str(config)]
            with patch.object(catalyst, "get_args", return_value=args), patch.object(
                    pv, "PVTrivialProducer", return_value=source):
                scene = Scene()
            self.addCleanup(scene.finalize)
            a, b = scene.presentations
            self.assertIs(a.inputs, b.inputs)
            self.assertIsNone(a.field_source)
            self.assertIsNone(b.particles)
            self.assertNotEqual(a.angles, b.angles)
            for cycle in range(3, 7):
                scene.update(SimpleNamespace(time=cycle * 1.e-12, cycle=cycle))
            images = root / "png_extracts"
            self.assertEqual({str(p.relative_to(images)) for p in images.rglob("*.png")},
                             {"A/A_000004.png", "A/A_000006.png", "B/B_000003.png", "B/B_000006.png"})
            reader = vtkPNGReader()
            reader.SetFileName(str(images / "A/A_000004.png"))
            reader.Update()
            self.assertEqual(reader.GetOutput().GetDimensions(), (320, 240, 1))

    # During emission a scheduled PNG still renders. The first completed-bunch frame
    # bypasses the stride once, then Live returns to the usual cadence.
    def test_live_after_emission(self):
        source = simulation_source()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "port").write_text("12345")
            (root / "pause-at").write_text("AFTER_EMISSION")
            args = ["--live", "ON", "--png", "ON", "--extract-every", "2",
                    "--desktop-session", tmp, "--live-every", "5",
                    "--extracts_output_dir", str(root / "vtk_extracts")]
            with patch.object(catalyst, "get_args", return_value=args), patch.object(
                    pv, "PVTrivialProducer", return_value=source):
                scene = Scene()
            self.addCleanup(scene.finalize)
            with patch.object(scene.live, "update") as live:
                scene.update(SimpleNamespace(time=2., cycle=2))
                live.assert_not_called()
                self.assertFalse(scene.options.EnableCatalystLive)
                self.assertFalse(scene.primary.framed)
                self.assertFalse((root / "cameras.json").exists())
                self.assertTrue((root / "png_extracts/particles_000002.png").is_file())
                (root / "emission-done").touch()
                scene.update(SimpleNamespace(time=3., cycle=3))
                self.assertTrue(scene.options.EnableCatalystLive)
                self.assertTrue(scene.primary.framed)
                self.assertTrue((root / "cameras.json").is_file())
                live.assert_called_once_with(3.)
                scene.update(SimpleNamespace(time=4., cycle=4))
                self.assertEqual(scene.options.CatalystLiveTrigger.Frequency, 5)
                live.assert_called_once_with(3.)
                scene.update(SimpleNamespace(time=5., cycle=5))
                self.assertEqual(live.call_count, 2)

    # With three ranks, Live can interleave separate extracts. Simulate the rank count
    # in one pvpython process and check the actual VTK output against the browser manifest.
    def test_grouped_live_frame(self):
        source = simulation_source()
        collection = source.GetClientSideObject().GetOutputDataObject(0)
        for i, (name, value) in enumerate((("transform", 2.), ("rankdomain", 3.)), start=2):
            block = vtkPolyData()
            block.DeepCopy(collection.GetBlock(1))
            block.GetPoints().SetPoint(0, value, 0., 0.)
            collection.SetBlock(i, block)
            collection.GetMetaData(i).Set(vtkCompositeDataSet.NAME(), name)
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "port").write_text("29801")
            args = ["--live", "ON", "--png", "OFF", "--extracts_output_dir", tmp,
                    "--extract-every", "1", "--desktop-session", tmp, "--browser-bunches", "0"]
            with patch.object(catalyst, "get_args", return_value=args), \
                 patch.object(pv, "PVTrivialProducer", return_value=source), \
                 patch("vtkmodules.vtkParallelCore.vtkMultiProcessController") as controller:
                controller.GetGlobalController.return_value.GetNumberOfProcesses.return_value = 3
                controller.GetGlobalController.return_value.GetLocalProcessId.return_value = 0
                scene = Scene("browser", particles=True, field=False)
            self.addCleanup(scene.finalize)
            scene.update(SimpleNamespace(time=0., cycle=1))
            description = json.loads((Path(tmp) / "scene.json").read_text())
            group = pv.FindSource(description["live_group"])
            frame = group.GetClientSideObject().GetOutputDataObject(0)
            roles = description["bunches"]["0"]
            self.assertEqual(frame.GetNumberOfBlocks(), 4)
            self.assertEqual(set(roles.values()), set(range(4)))
            self.assertAlmostEqual(frame.GetBlock(roles["particles"]).GetPoint(0)[2], 3.4, places=5)
            self.assertEqual(frame.GetBlock(roles["transform"]).GetPoint(0)[0], 2.)
            self.assertEqual(frame.GetBlock(roles["domain"]).GetPoint(0)[0], 3.)
            self.assertTrue(frame.GetBlock(roles["ranges"]).IsA("vtkPolyData"))

    # A Live-only combined scene publishes its filtered source names and both fitted
    # cameras once. Later interactive edits and update cycles leave the handoff intact.
    def test_desktop_scene(self):
        source = simulation_source()
        with TemporaryDirectory() as tmp:
            session = Path(tmp)
            (session / "port").write_text("29801")
            args = ["--live", "ON", "--png", "OFF", "--extracts_output_dir", tmp, "--extract-every", "1",
                    "--desktop-session", tmp, "--camera-fit", "AUTO", "SCENE"]
            with patch.object(catalyst, "get_args", return_value=args), \
                 patch.object(pv, "PVTrivialProducer", return_value=source):
                scene = Scene("combined", particles=True, field=True)
            self.addCleanup(scene.finalize)
            self.assertEqual(scene.options.CatalystLiveURL, "localhost:29801")
            description = json.loads((session / "scene.json").read_text())
            self.assertEqual(description["fits"], ["AUTO", "SCENE"])
            for role, expected in [("particles", scene.particles), ("field", scene.slice)]:
                self.assertEqual(pv.FindSource(description["sources"][role]), expected)
            camera_file = session / "cameras.json"
            self.assertFalse(camera_file.exists())
            scene.update(SimpleNamespace(time=0., cycle=1))
            snapshots = json.loads(camera_file.read_text())
            for view, snapshot in zip(scene.views, snapshots):
                self.assertEqual(snapshot["CameraPosition"], list(view.CameraPosition))
                self.assertEqual(snapshot["CameraFocalPoint"], list(view.CameraFocalPoint))
            scene.views[0].CameraPosition = [1., 2., 3.]
            scene.update(SimpleNamespace(time=1., cycle=2))
            self.assertEqual(json.loads(camera_file.read_text()), snapshots)
            self.assertFalse(any(session.rglob("*.png")))

    # The autostart desktop arms its native listener before publishing readiness.
    # After Continue, registering another proxy must leave tracking free to advance.
    def test_desktop_arms_pause_once(self):
        with TemporaryDirectory() as tmp:
            session = Path(tmp)
            desktop = LiveDesktop(session)
            manager = desktop.display.Session.GetSessionProxyManager()
            link = manager.NewProxy("coprocessing", "LiveInsituLink")
            paused = link.GetProperty("SimulationPaused")
            self.assertEqual(paused.GetElement(0), 0)
            self.assertFalse((session / "ready").exists())
            manager.RegisterProxy("coprocessing", "Test listener", link)
            try:
                self.assertTrue((session / "ready").exists())
                self.assertEqual(paused.GetElement(0), 1)
                paused.SetElement(0, 0)
                pv.Sphere(registrationName="After Continue")
                self.assertEqual(paused.GetElement(0), 0)
            finally:
                manager.UnRegisterProxy("coprocessing", "Test listener", link)

    # NEVER still starts the real ParaView listener and leaves the simulation running.
    def test_desktop_without_pause(self):
        with TemporaryDirectory() as tmp:
            session = Path(tmp)
            (session / "pause-at").write_text("NEVER")
            desktop = LiveDesktop(session)
            manager = desktop.display.Session.GetSessionProxyManager()
            link = manager.NewProxy("coprocessing", "LiveInsituLink")
            manager.RegisterProxy("coprocessing", "Running listener", link)
            try:
                self.assertTrue((session / "ready").exists())
                self.assertEqual(link.GetProperty("SimulationPaused").GetElement(0), 0)
            finally:
                manager.UnRegisterProxy("coprocessing", "Running listener", link)

    # Exercise the desktop after Live has delivered its two extracts. The combined
    # view colors the field by E_self and applies the camera only on its first frame.
    def test_desktop_field_display(self):
        producer = simulation_source()
        with TemporaryDirectory() as tmp:
            session = Path(tmp)
            (session / "port").write_text("29801")
            args = ["--live", "ON", "--png", "OFF", "--extracts_output_dir", tmp,
                    "--extract-every", "1", "--desktop-session", tmp]
            with patch.object(catalyst, "get_args", return_value=args), \
                 patch.object(pv, "PVTrivialProducer", return_value=producer):
                scene = Scene("combined", particles=True, field=True)
            scene.update(SimpleNamespace(time=0., cycle=1))
            layout = pv.CreateLayout(name="Test desktop")
            view = pv.CreateView("RenderView")
            pv.AssignViewToLayout(view=view, layout=layout, hint=0)
            pv.SetActiveView(view)
            desktop = LiveDesktop(session)
            desktop.scene = json.loads((session / "scene.json").read_text())
            desktop.sources = {"field": scene.slice, "particles": scene.particles}
            desktop.update(None, None)
            self.assertEqual(desktop.views, [view])
            self.assertEqual(desktop.field_displays[0].ColorArrayName.GetArrayName(), "E_self")
            self.assertEqual(list(view.CameraPosition), list(scene.view.CameraPosition))
            view.CameraPosition = [6., 7., 8.]
            desktop.update(None, None)
            self.assertEqual(list(view.CameraPosition), [6., 7., 8.])
            self.assertFalse(any(session.rglob("*.png")))
            desktop.display.Session.GetSessionProxyManager().RemoveObserver(desktop.observer)

    # A lattice moving relative to the bunch must stay inside successive SCENE
    # PNGs, with constant magnification and no changes to the AUTO camera.
    def test_png_scene_follows_lattice_bounds(self):
        from opalx_viz.rendering.views import Presentation
        bunch = pv.Sphere(Center=[0., 0., 0.])
        lattice = pv.Sphere(Center=[2., 0., 0.])
        spec = dict(fits=["SCENE", "AUTO"], zooms=[.8, 1.], angles=[[37, 12]]*2,
                    geometry={}, particles={})
        with TemporaryDirectory() as tmp:
            panel = Presentation("Beamline", spec, SimpleNamespace(particles=bunch, overlay=lattice),
                                 SimpleNamespace(geometry=None, extracts_output_dir=Path(tmp)), 0.,
                                 dict(name="Beamline", interval=1))
            self.addCleanup(panel.finalize)
            panel.update(0.)
            wide, local = panel.views
            self.assertAlmostEqual(wide.CameraFocalPoint[0], 1., places=5)
            angle = wide.CameraViewAngle
            position = list(local.CameraPosition)
            lattice.Center = [12., 0., 0.]
            panel.update(1.)
            self.assertAlmostEqual(wide.CameraFocalPoint[0], 6., places=5)
            self.assertAlmostEqual(angle, wide.CameraViewAngle)
            self.assertEqual(position, list(local.CameraPosition))

    # With PNG off, Live must still execute the particle and transformed-geometry
    # filters in a combined field scene when the bunch frame and particle positions move.
    def test_live_outputs_follow_bunch_frame(self):
        source = simulation_source()
        producer = source.GetClientSideObject()
        data = producer.GetOutputDataObject(0)
        transform = vtkPolyData()
        transform.ShallowCopy(data.GetBlock(1))
        for prefix in ("Bunch", "BunchInv"):
            for name, values in [("Origin", (0, 0, 0)), ("RotRow0", (1, 0, 0)),
                                 ("RotRow1", (0, 1, 0)), ("RotRow2", (0, 0, 1))]:
                array = vtkDoubleArray()
                array.SetName(prefix + name)
                array.SetNumberOfComponents(3)
                array.InsertNextTuple3(*values)
                transform.GetPointData().AddArray(array)
        data.SetBlock(2, transform)
        data.GetMetaData(2).Set(vtkCompositeDataSet.NAME(), "transform")
        with TemporaryDirectory() as tmp:
            lab = vtkMultiBlockDataSet()
            lab.SetBlock(0, data.GetBlock(1))
            model = str(Path(tmp) / "lattice.vtm")
            writer = vtkXMLMultiBlockDataWriter()
            writer.SetInputData(lab)
            writer.SetFileName(model)
            self.assertTrue(writer.Write())
            args = ["--live", "ON", "--png", "OFF", "--extracts_output_dir", tmp,
                    "--extract-every", "1", "--geometry", model, "--camera-fit", "SCENE"]
            with patch.object(catalyst, "get_args", return_value=args), \
                 patch.object(pv, "PVTrivialProducer", return_value=source):
                scene = Scene("combined", particles=True, field=True)
            scene.update(SimpleNamespace(time=0., cycle=1))
            self.assertAlmostEqual(scene.overlay.GetDataInformation().GetBounds()[0], 3.)
            moved = vtkPolyData()
            moved.DeepCopy(data.GetBlock(1))
            moved.GetPoints().SetPoint(0, 9., 2.4, 3.4)
            moved.GetPoints().Modified()
            data.SetBlock(1, moved)
            origin = transform.GetPointData().GetArray("BunchInvOrigin")
            origin.SetTuple3(0, 1.5, 0, 0)
            origin.Modified()
            producer.Modified()
            scene.update(SimpleNamespace(time=1., cycle=2))
            self.assertAlmostEqual(scene.particles.GetDataInformation().GetBounds()[0], 9.)
            self.assertAlmostEqual(scene.overlay.GetDataInformation().GetBounds()[0], 1.5)

    # Both fit modes apply a shared direction or their own pair. At the pole the old
    # transverse view remains well-defined with +Z up, while a side view keeps +Y up.
    def test_explicit_angles(self):
        source = simulation_source()
        side = ((1, 0, 0), (0, 1, 0))
        transverse = ((0, -1, 0), (0, 0, 1))
        for angles, axes in [(["-90,0"], [side, side]), (["180,-90", "-90,0"], [transverse, side])]:
            with self.subTest(angles=angles), TemporaryDirectory() as tmp:
                args = ["--live", "OFF", "--png", "OFF", "--extracts_output_dir", tmp,
                        "--extract-every", "1", "--camera-fit", "AUTO", "SCENE"]
                args.extend("--camera-angle=" + angle for angle in angles)
                with patch.object(catalyst, "get_args", return_value=args), \
                     patch.object(pv, "PVTrivialProducer", return_value=source):
                    scene = Scene("angles", particles=True, field=True)
                try:
                    scene.update(SimpleNamespace(time=0., cycle=1))
                    for view, (eye, up) in zip(scene.views, axes):
                        delta = [p - f for p, f in zip(view.CameraPosition, view.CameraFocalPoint)]
                        for actual, expected in zip(delta, eye):
                            self.assertAlmostEqual(actual / math.hypot(*delta), expected)
                        for actual, expected in zip(view.CameraViewUp, up):
                            self.assertAlmostEqual(actual, expected)
                finally:
                    scene.finalize()


if __name__ == "__main__":
    main()
