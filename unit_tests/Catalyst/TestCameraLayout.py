"""Exercise the bundled Catalyst camera layout using one offscreen ParaView process and a synthetic field."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch
import json
import math
import sys

from paraview import catalyst, simple as pv
from vtkmodules.vtkCommonCore import vtkDoubleArray, vtkPoints
from vtkmodules.vtkCommonDataModel import (
    vtkCellArray, vtkCompositeDataSet, vtkImageData, vtkMultiBlockDataSet, vtkPolyData,
)
from vtkmodules.vtkIOImage import vtkPNGReader
from vtkmodules.vtkIOXML import vtkXMLMultiBlockDataWriter

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "catalyst/profiles"))
from opalx_scene import Scene
from opalx_live import LiveDesktop


def simulation_source():
    # The particle lies beyond the mesh so the SCENE and STYLE centers differ.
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
    # particle, STYLE fits the mesh, both use the oblique default, and 2x zoom doubles magnification. A later frame
    # preserves an edited camera. Only the scheduled cycle should write the full PNG.
    def test_layout_and_cadence(self):
        source = simulation_source()
        with TemporaryDirectory() as tmp:
            images = Path(tmp) / "png_extracts"
            images.mkdir()
            args = ["--live", "OFF", "--png", "ON", "--extracts_output_dir", str(Path(tmp) / "vtk_extracts"),
                    "--extract-every", "2", "--camera-fit", "SCENE", "STYLE", "STYLE", "--zoom", "1", "1", "2"]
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

    # A Live-only combined scene publishes its filtered source names and both fitted
    # cameras once. Later interactive edits and update cycles leave the handoff intact.
    def test_desktop_scene(self):
        source = simulation_source()
        with TemporaryDirectory() as tmp:
            session = Path(tmp)
            (session / "port").write_text("29801")
            args = ["--live", "ON", "--png", "OFF", "--extracts_output_dir", tmp, "--extract-every", "1",
                    "--desktop-session", tmp, "--camera-fit", "STYLE", "SCENE"]
            with patch.object(catalyst, "get_args", return_value=args), \
                 patch.object(pv, "PVTrivialProducer", return_value=source):
                scene = Scene("combined", particles=True, field=True)
            self.addCleanup(scene.finalize)
            self.assertEqual(scene.options.CatalystLiveURL, "localhost:29801")
            description = json.loads((session / "scene.json").read_text())
            self.assertEqual(description["fits"], ["STYLE", "SCENE"])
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
                        "--extract-every", "1", "--camera-fit", "STYLE", "SCENE"]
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
