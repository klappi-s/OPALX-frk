"""Exercise full and rolling diagnostic histories, MPI domain outlines, persistent loss markers, ID-based trails, beamline passage and styling, fields, cameras, the laboratory top view, recording limits, offline gallery assets and capture in local ParaView."""
from pathlib import Path
import base64
import os
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

catalyst = Path(os.environ.get("OPALX_CATALYST_RESOURCES", Path(__file__).resolve().parents[2] / "catalyst"))
sys.path.insert(0, str(catalyst))
from opalx_viz.trame.dependencies import load_numpy

np = load_numpy()
from paraview import simple as pv
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkIOImage import vtkPNGReader
from vtkmodules.vtkIOXML import vtkXMLMultiBlockDataWriter
from vtkmodules.vtkFiltersCore import vtkAppendPolyData
from vtkmodules.vtkFiltersSources import vtkCubeSource
from vtkmodules.vtkRenderingCore import vtkColorTransferFunction
from vtkmodules.vtkCommonCore import vtkPoints, vtkStringArray
from vtkmodules.vtkCommonDataModel import vtkCompositeDataSet, vtkMultiBlockDataSet, vtkPolyData

from opalx_viz.live.host_service import finish_trame, ports
from opalx_viz.trame.capture import ViewCapture
from opalx_viz.trame.domain import DomainOutlines
from opalx_viz.trame.density import ChargeDensity
from opalx_viz.trame.diagnostics import BeamHistory
from opalx_viz.trame.losses import ParticleLosses
from opalx_viz.trame.passage import PassagePlanes, element_passage, passage_position
from opalx_viz.rendering.geometry import (block_styles, element_colours, geometry_elements,
                            set_geometry_display, set_geometry_legend)
from opalx_viz.rendering.views import apply_styles
from opalx_viz.trame.trails import ParticleTrails, transform
from opalx_viz.trame.top_view import frame_position, lattice_projection
from opalx_viz.scene.ranges import ParticleRangeHistory, finite_component_range
from opalx_viz.rendering import BunchCamera, CameraAngleLink, CameraDirections, FieldRendering, camera_orientation, colour_limits, style_particles


def producer(points, **arrays):
    data = vtkPolyData()
    coords = vtkPoints()
    coords.SetData(numpy_to_vtk(np.asarray(points, dtype=float), deep=True))
    data.SetPoints(coords)
    for name, values in arrays.items():
        array = numpy_to_vtk(np.asarray(values), deep=True)
        array.SetName(name)
        data.GetPointData().AddArray(array)
    source = pv.TrivialProducer()
    source.GetClientSideObject().SetOutput(data)
    source.UpdatePipeline()
    return source


def frame(origin, rotation):
    arrays = {"BunchOrigin": [origin]}
    for i, row in enumerate(rotation):
        arrays[f"BunchRotRow{i}"] = [row]
    return producer([[0, 0, 0]], **arrays)


class BrowserData(unittest.TestCase):
    def tearDown(self):
        # Release remaining trial sources, displays and their OpenGL contexts between cases.
        for view in pv.GetViews():
            for representation in list(view.Representations):
                pv.Delete(representation)
            layout = pv.GetLayout(view)
            if layout is not None:
                layout.RemoveView(view)
            pv.Delete(view)
        pv.ResetSession()

    # Two unequally sized MPI regions share one interior face. The exterior outline must
    # omit this face, all-rank edges must include it and selecting a rank must isolate its box.
    # Moving an input mesh at fixed cell count must change the visible outline in both panes.
    def test_owned_domain_outlines(self):
        from vtkmodules.vtkCommonDataModel import vtkImageData
        pieces = vtkMultiBlockDataSet()
        for rank, (x, dx) in enumerate([(0., 1.), (1., 2.)]):
            cell = vtkImageData()
            cell.SetDimensions(2, 2, 2)
            cell.SetOrigin(x, 0., 0.)
            cell.SetSpacing(dx, 3., 4.)
            owner = numpy_to_vtk(np.array([rank], dtype=np.int32), deep=True)
            owner.SetName("RankID")
            cell.GetCellData().AddArray(owner)
            pieces.SetBlock(rank, cell)
        source = pv.TrivialProducer()
        source.GetClientSideObject().SetOutput(pieces)
        regions = pv.MergeBlocks(Input=source, MergePoints=0)
        overlay = DomainOutlines(regions)
        views = [pv.CreateView("RenderView") for _ in range(2)]
        try:
            self.assertEqual(overlay.rank_count(), 2)
            def data(mode, rank=0):
                overlay.select(mode, rank, views)
                overlay.active.UpdatePipeline()
                return overlay.active.GetClientSideObject().GetOutputDataObject(0)
            outer = data("Whole domain")
            self.assertEqual(outer.GetBounds(), (0, 3, 0, 3, 0, 4))
            self.assertEqual(outer.GetNumberOfLines(), 12)
            edges = data("All MPI ranks")
            self.assertGreater(edges.GetNumberOfLines(), 12)
            shared = [edges.GetCell(i) for i in range(edges.GetNumberOfCells())
                      if edges.GetCell(i).GetBounds()[:2] == (1., 1.)]
            self.assertTrue(shared)
            self.assertEqual(data("Single MPI rank", 0).GetBounds(), (0, 1, 0, 3, 0, 4))
            self.assertEqual(data("Single MPI rank", 1).GetBounds(), (1, 3, 0, 3, 0, 4))
            pieces.GetBlock(1).SetOrigin(5., 0., 0.)
            pieces.Modified()
            source.GetClientSideObject().SetOutput(pieces)
            source.SMProxy.MarkModified(source.SMProxy)
            self.assertEqual(data("Single MPI rank", 1).GetBounds(), (5, 7, 0, 3, 0, 4))
            for view in views:
                self.assertTrue(overlay.displays[view, overlay.active].Visibility)
            overlay.select("Off", 1, views)
            self.assertFalse(any(d.Visibility for d in overlay.displays.values()))
        finally:
            overlay.close()

    # Two rank files arrive independently. Show only complete rows up to the displayed step,
    # restore the selected bunch after a switch or rewind, and keep lab points fixed during a bend.
    def test_loss_history_by_bunch_rank_and_step(self):
        with TemporaryDirectory() as tmp:
            session = Path(tmp)
            first = session / "losses-0-0.csv"
            first.write_text("step,id,x,y,z\n2,7,1,2,3\n5,6,0,1,0\n")
            losses = ParticleLosses(session)
            self.addCleanup(losses.reset)
            frame = np.zeros(3), np.eye(3)
            self.assertEqual(losses.update("0", 1, frame), 0)
            second = session / "losses-0-1.csv"
            second.write_text("step,id,x,y,z\n3,9,8,0")
            self.assertEqual(losses.update("0", 4, frame), 1)
            with second.open("a") as stream:
                stream.write(",5\n")
            losses.set_visible(False)
            self.assertEqual(losses.update("0", 4, frame), 2)
            rotated = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
            self.assertEqual(losses.update("0", 5, (np.array([2, 3, 4]), rotated)), 3)
            self.assertEqual(losses.points.GetPoint(0), (1, 2, 3))
            self.assertEqual(losses.matrix.MultiplyPoint((1, 2, 3, 1)), (-1, 5, 5, 1))
            self.assertEqual(losses.update("0", 5, None), 3)
            self.assertFalse(losses.visible)
            (session / "losses-1-0.csv").write_text("step,id,x,y,z\n1,7,0,0,0\n")
            self.assertEqual(losses.update("1", 5, frame), 1)
            self.assertEqual(losses.update("0", 6, frame), 3)
            self.assertEqual(losses.update("0", 2, frame), 1)

    # Offscreen renders at two zoom levels must each capture a red X of the same pixel size.
    # Hiding markers must remove the X from both captures without clearing the loss history.
    def test_loss_cross_in_both_views(self):
        def red_pixels(view):
            image = view.CaptureWindow(1)
            width, height, _ = image.GetDimensions()
            pixels = vtk_to_numpy(image.GetPointData().GetScalars()).reshape(height, width, -1)
            return (pixels[:, :, 0] > 160) & (pixels[:, :, 1] < 100)

        with TemporaryDirectory() as tmp:
            session = Path(tmp)
            (session / "losses-0-0.csv").write_text("step,id,x,y,z\n1,3,0,0,0\n")
            losses = ParticleLosses(session)
            self.addCleanup(losses.reset)
            views = [pv.CreateView("RenderView") for _ in range(2)]
            losses.add_view(views[0])
            losses.update("0", 1, (np.zeros(3), np.eye(3)))
            for view, scale in zip(views, [0.01, 10.]):
                losses.add_view(view)
                view.Set(UseColorPaletteForBackground=0, Background=[0, 0, 0], OrientationAxesVisibility=0)
                pv.Render(view)
                view.Set(CameraPosition=[0, 0, 3], CameraFocalPoint=[0, 0, 0],
                         CameraViewUp=[0, 1, 0], CameraParallelProjection=1, CameraParallelScale=scale)
                mask = red_pixels(view)
                y, x = np.where(mask)
                self.assertGreater(len(x), 0)
                cross = mask[y.min():y.max()+1, x.min():x.max()+1]
                self.assertEqual(cross.shape, (13, 13))
                self.assertTrue(cross[6, 6])
                for edge in (cross[2], cross[-3]):
                    self.assertTrue(edge[:4].any() and edge[-4:].any())
                    self.assertFalse(edge[6])
            losses.set_visible(False)
            for view in views:
                self.assertFalse(red_pixels(view).any())

    # The marker is the transformed local origin in lab (z, x), including after a bend.
    # Missing transform data must clear the marker instead of displaying the previous position.
    def test_top_view_frame_position(self):
        rotation = [[0., 0., 1.], [0., 1., 0.], [-1., 0., 0.]]
        self.assertEqual(frame_position(frame([3., -4., 7.], rotation)), [3., -7.])
        self.assertIsNone(frame_position(None))
        self.assertIsNone(frame_position(pv.TrivialProducer()))
        self.assertIsNone(frame_position(producer([[0, 0, 0]], BunchOrigin=[[1, 2, 3]])))

    # Read a real VTM with two asymmetrically placed magnets. Sample the PNG using its lab
    # extent to verify z increases right, x increases up, and a profile can hide an element.
    def test_top_view_laboratory_projection(self):
        lattice = vtkMultiBlockDataSet()
        for index, (kind, center) in enumerate([("BEND", (3., 0., -4.)), ("QUAD", (-1., 2., 5.))]):
            cube = vtkCubeSource()
            cube.SetCenter(*center)
            cube.Update()
            label = vtkStringArray()
            label.SetName("element_type")
            label.InsertNextValue(kind)
            cube.GetOutput().GetFieldData().AddArray(label)
            lattice.SetBlock(index, cube.GetOutput())
        with TemporaryDirectory() as tmp:
            model = Path(tmp) / "lattice.vtm"
            writer = vtkXMLMultiBlockDataWriter()
            writer.SetFileName(str(model))
            writer.SetInputData(lattice)
            self.assertEqual(writer.Write(), 1)
            colours = {"BEND": "#ff0000", "QUAD": "#00ff00"}
            plan = lattice_projection(model, colours, [])
            self.assertEqual(plan["legend"], colours)
            zl, zh, xl, xh = plan["bounds"]
            png = Path(tmp) / "map.png"
            png.write_bytes(base64.b64decode(plan["image"].split(",", 1)[1]))
            reader = vtkPNGReader()
            reader.SetFileName(str(png))
            reader.Update()
            image = reader.GetOutput()
            width, height, _ = image.GetDimensions()
            self.assertAlmostEqual((zh-zl)/width, (xh-xl)/height)
            def pixel(z, x):
                col = int(width * (z-zl)/(zh-zl))
                row = int(height * (x-xl)/(xh-xl))
                return [image.GetScalarComponentAsDouble(col, row, 0, i) for i in range(3)]
            self.assertEqual(pixel(-4., 3.), [255, 0, 0])
            self.assertEqual(pixel(5., -1.), [0, 255, 0])
            self.assertEqual(pixel(0., 1.), [11, 20, 33])
            visible = lattice_projection(model, colours, ["QUAD"])
            self.assertEqual(visible["legend"], {"BEND": "#ff0000"})
            self.assertLess(visible["bounds"][1], 0.)
            self.assertIsNone(lattice_projection(model, colours, list(colours)))
            self.assertIsNone(lattice_projection(None, colours, []))

    # In a local ParaView pipeline, a shrinking or temporarily missing quantity must retain
    # earlier extrema. Scalar values, signed vector components and magnitudes have separate ranges.
    def test_run_particle_colour_ranges(self):
        positions = [[0, 0, 0], [1, 0, 0]]
        first = producer(positions, P=[[-3., 4., 0.], [0., 0., 12.]], Q=[-4., 8.])
        history = ParticleRangeHistory(first, 0)
        history.update(0.)
        def limits(name, component):
            return history.limits(history.source, name, component)
        self.assertEqual(limits("P", -1), (5., 12.))
        self.assertEqual(limits("P", 0), (-3., 0.))
        history.particles = producer(positions, P=[[2., 0., 0.], [1., 0., 0.]])
        history.update(1.)
        self.assertEqual(limits("Q", 0), (-4., 8.))
        self.assertEqual(limits("P", -1), (1., 12.))
        self.assertEqual(limits("P", 0), (-3., 2.))
        self.assertEqual(limits("P", 1), (0., 4.))
        self.assertEqual(finite_component_range(history.particles.PointData["P"], 0), (1., 2.))
        self.assertEqual(history.data.GetNumberOfPoints(), 5)
        history.particles = producer(positions, Q=[float("inf"), float("nan")])
        history.update(2.)
        self.assertEqual(limits("Q", 0), (-4., 8.))

    # Live appends rank-local range records before the browser reads them. Disjoint rank
    # extrema must both contribute, and a quantity present on only one rank must survive.
    def test_merged_particle_colour_ranges(self):
        merge = vtkAppendPolyData()
        for quantities in ({"Q": [-4., 1.]}, {"Q": [2., 8.], "Extra": [6., 9.]}):
            source = producer([[0, 0, 0], [1, 0, 0]], **quantities)
            rank = ParticleRangeHistory(source, 0)
            rank.update(0.)
            merge.AddInputData(rank.data)
        merge.Update()
        received = pv.TrivialProducer()
        received.GetClientSideObject().SetOutput(merge.GetOutput())
        received.UpdatePipeline()
        self.assertEqual(ParticleRangeHistory.limits(received, "Q", 0), (-4., 8.))
        self.assertEqual(ParticleRangeHistory.limits(received, "Extra", 0), (6., 9.))
        self.assertIsNone(ParticleRangeHistory.limits(received, "Missing", 0))

    # A copied capture directory must display its own logo without a running Live server.
    def test_offline_gallery_logo(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            capture = ViewCapture(directory)
            logo = catalyst / "opalx_viz/trame/assets/opalx-logo.png"
            self.assertEqual((directory / logo.name).read_bytes(), logo.read_bytes())
            self.assertIn('src="opalx-logo.png"', (directory / "index.html").read_text())
            self.assertEqual(capture.gallery.history, [])

    # Exercise the real recorder, step filter and gallery. Reuse one small ParaView render
    # so crossing the old cap does not require hundreds of identical screenshots.
    def test_recording_frame_limits(self):
        with TemporaryDirectory() as tmp, patch("opalx_viz.trame.capture.shutil.which", return_value=None):
            capture = ViewCapture(Path(tmp))
            view = pv.CreateView("RenderView")
            view.ViewSize = [96, 64]
            image = Path(tmp) / "sample.png"
            capture.image(view, image)

            def reuse_frame(view, path, overview):
                path.hardlink_to(image)

            with patch.object(capture, "image", side_effect=reuse_frame):
                capture.start(1)
                for step in range(301):
                    capture.record(view, step, "0", "Bunch")
                self.assertIsNone(capture.manifest)
                self.assertEqual(capture.frames, 300)

                capture.start(1, None)
                for step in range(301):
                    capture.record(view, step, "0", "Bunch")
                self.assertIsNotNone(capture.manifest)
                self.assertEqual(capture.frames, 301)
                capture.stop()
                self.assertIn("steps 0–300 · 301 frames", capture.gallery.history[0]["label"])

                capture.start(3, 2)
                capture.record(view, 10, "0", "Bunch")
                capture.record(view, 12, "0", "Bunch")
                self.assertEqual(capture.frames, 1)
                capture.record(view, 13, "0", "Bunch")
                self.assertIsNone(capture.manifest)
                self.assertIn("steps 10–13 · 2 frames", capture.gallery.history[0]["label"])
                capture.start(2, 1)
                capture.record(view, 20, "0", "Bunch")
                self.assertIsNone(capture.manifest)
                self.assertIn("step 20 · 1 frame", capture.gallery.history[0]["label"])

    # Invalid limits must never create an unlimited recording, even on a direct callback.
    def test_invalid_recording_limits(self):
        with TemporaryDirectory() as tmp:
            capture = ViewCapture(Path(tmp))
            for interval, limit in ((0, 1), (10001, 1), (1, 0), (1, -1), (1, 1.5), (1, True), (1, "")):
                with self.subTest(interval=interval, limit=limit), self.assertRaises(ValueError):
                    capture.start(interval, limit)
            self.assertIsNone(capture.manifest)
            self.assertEqual(capture.serial, 0)

    # Running out of space while closing a long recording must not abort the Live session.
    def test_recording_close_error(self):
        with TemporaryDirectory() as tmp:
            capture = ViewCapture(Path(tmp))
            capture.manifest = Mock()
            capture.manifest.close.side_effect = OSError("No space left on device")
            capture.stop()
            self.assertIsNone(capture.manifest)
            self.assertIsNone(capture.encoder)
            self.assertIn("No space left", capture.notice)

    # An active encoder earns another shutdown interval. A stalled encoder still times out.
    def test_wait_for_recording_progress(self):
        with TemporaryDirectory() as tmp:
            session = Path(tmp)
            progress = session / "captures" / "encoding.progress"
            progress.parent.mkdir()
            process = Mock()

            def timeout(timeout):
                self.assertTrue((session / "finish").exists())
                if not progress.exists():
                    progress.write_text("frame=20")
                raise subprocess.TimeoutExpired("trame", timeout)

            process.wait.side_effect = timeout
            finish_trame(session, process)
            self.assertEqual(process.wait.call_count, 2)

    # A pending or failed encoder must never offer the frame list as a movie. The separate
    # snapshot link and frame metadata remain usable, including on machines without FFmpeg.
    def test_movie_download_during_encoding_and_failure(self):
        with TemporaryDirectory() as tmp:
            capture = ViewCapture(Path(tmp))
            view = pv.CreateView("RenderView")
            view.ViewSize = [96, 64]
            capture.snapshot(view, 1)
            capture.start(1)
            capture.record(view, 2, "0", "Bunch")
            with patch("opalx_viz.trame.capture.shutil.which", return_value="ffmpeg"), patch("opalx_viz.trame.capture.subprocess.Popen") as launch:
                launch.return_value.poll.side_effect = [None, 1]
                capture.stop()
                self.assertFalse(capture.poll())
                self.assertFalse(capture.gallery.history[0]["movies"])
                self.assertTrue(capture.poll())
            self.assertIn("Encoding failed", capture.notice)
            self.assertFalse(capture.gallery.history[0]["movies"])

            capture.start(1)
            capture.record(view, 3, "0", "Bunch")
            with patch("opalx_viz.trame.capture.shutil.which", return_value=None):
                capture.stop()
            self.assertIn("FFmpeg is unavailable", capture.notice)
            self.assertFalse(capture.gallery.history[0]["movies"])
            self.assertTrue((capture.directory / capture.gallery.history[-1]["preview"]).is_file())
            self.assertTrue((capture.sequence / "frames.csv").is_file())

    # Two independent ParaView cameras must appear left/right in both saved stills and movie
    # frames. Reopening the capture directory keeps older entries and their serial numbers.
    def test_dual_view_capture_and_gallery(self):
        with TemporaryDirectory() as tmp:
            capture = ViewCapture(Path(tmp))
            beam, overview = (pv.CreateView("RenderView") for _ in range(2))
            for view, colour in ((beam, [1, 0, 0]), (overview, [0, 1, 0])):
                view.ViewSize = [96, 64]
                view.UseColorPaletteForBackground = 0
                view.Background = colour
                view.OrientationAxesVisibility = 0
                pv.Render(view)
            capture.snapshot(beam, 5, overview)
            capture.start(1)
            capture.record(beam, 6, "0", "Both", overview)
            capture.cancel("test finished")
            still = capture.directory / capture.gallery.history[0]["preview"]
            for path in (still, capture.sequence / "0000.png"):
                reader = vtkPNGReader()
                reader.SetFileName(str(path))
                reader.Update()
                data = reader.GetOutput()
                self.assertEqual(data.GetDimensions(), (192, 64, 1))
                for x, expected in ((48, (255, 0, 0)), (144, (0, 255, 0))):
                    pixel = tuple(data.GetScalarComponentAsDouble(x, 32, 0, i) for i in range(3))
                    self.assertEqual(pixel, expected)
            reopened = ViewCapture(Path(tmp))
            reopened.snapshot(beam, 7)
            self.assertEqual([e["id"] for e in reopened.gallery.history],
                             ["view-00000007-3.png", "recording-002", "view-00000005-1.png"])
            self.assertIn(still.name, (Path(tmp) / "index.html").read_text())

    # In one pvpython process, a changed particle order and moving/rotated reference must preserve lab tracks.
    def test_trails_preserve_identity_and_frame(self):
        view = pv.CreateView("RenderView")
        trails = ParticleTrails(view)
        old = producer([[1, 0, 0], [0, 2, 0]], ParticleIDs=[9, 3])
        trails.sample(1, old, frame([0, 0, 0], np.eye(3)))
        rotation = np.array([[0., -1, 0], [1, 0, 0], [0, 0, 1]])
        origin = np.array([3., 1, 0])
        lab = np.array([[0., 4, 0], [2., 0, 0]])
        current = producer(lab @ rotation + origin, ParticleIDs=[3, 9])
        transform = frame(origin, rotation)
        trails.sample(2, current, transform)
        self.assertEqual(trails.data.GetNumberOfLines(), 2)
        points = vtk_to_numpy(trails.data.GetPoints().GetData())
        expected = np.array([[0, 2, 0], [0, 4, 0], [1, 0, 0], [2, 0, 0]]) @ rotation + origin
        np.testing.assert_allclose(points, expected)
        missing = producer([[4, 0, 0]], ParticleIDs=[9])
        trails.sample(3, missing, transform)
        trails.sample(4, current, transform)
        self.assertEqual(trails.data.GetNumberOfLines(), 2)
        self.assertEqual(trails.data.GetNumberOfPoints(), 6)  # The isolated reappearance of ID 3 adds no segment.

    # Advancing the reference must lengthen the visible track in both renders, even when the particle stays at z=0 locally.
    def test_rendered_trails_follow_particle_in_both_views(self):
        views = [pv.CreateView("RenderView") for _ in range(2)]
        trails = ParticleTrails(views[0])
        trails.add_view(views[1])
        for view in views:
            view.Set(OrientationAxesVisibility=0, UseColorPaletteForBackground=0, Background=[0, 0, 0])
            pv.Render(view)
            view.Set(CameraPosition=[4, 0, -1], CameraFocalPoint=[0, 0, -1], CameraViewUp=[0, 1, 0],
                     CameraParallelProjection=1, CameraParallelScale=1.6)
        # Prime the server-manager cache while the producer is empty, as in the Live browser.
        self.assertEqual(trails.source.GetDataInformation().GetNumberOfPoints(), 0)
        lut = vtkColorTransferFunction()
        lut.AddRGBPoint(0., 0., 0., 1.)
        lut.AddRGBPoint(2., 1., 0., 0.)
        with TemporaryDirectory() as folder:
            def width(view):
                path = str(Path(folder) / "trail.png")
                pv.SaveScreenshot(path, view, ImageResolution=[300, 300])
                reader = vtkPNGReader()
                reader.SetFileName(path)
                reader.Update()
                image = vtk_to_numpy(reader.GetOutput().GetPointData().GetScalars()).reshape(300, 300, -1)
                cols = np.flatnonzero(image[:, :, :3].max(axis=(0, 2)) > 8)
                return int(cols[-1] - cols[0]) if len(cols) else 0

            for step in range(3):
                particles = producer([[0, 0, 0]], ParticleIDs=[17], B=[[0, 0, step]])
                tf = frame([0., 0., -float(step)], np.eye(3))
                trails.sample(step, particles, tf, quantity=("B", -1), lut=lut)
                if step > 0:
                    for view in views:
                        self.assertAlmostEqual(width(view), step * 300 / 3.2, delta=4)
            self.assertEqual(trails.source.GetDataInformation().GetNumberOfPoints(), 3)
            np.testing.assert_allclose(vtk_to_numpy(trails.data.GetPoints().GetData())[:, 2], [-2, -1, 0])
            rgba = vtk_to_numpy(trails.data.GetPointData().GetScalars())
            np.testing.assert_array_equal(rgba[[0, -1], :3], [[0, 0, 255], [255, 0, 0]])
            self.assertTrue(np.all(np.diff(rgba[:, 3].astype(int)) > 0))
            trails.reset()
            self.assertEqual(trails.source.GetDataInformation().GetNumberOfPoints(), 0)
            self.assertEqual([width(view) for view in views], [0, 0])

    # A percentage is rounded up per frame. Stable IDs survive rank reorder, and length limits real VTK lines.
    def test_trail_sampling_and_length(self):
        trails = ParticleTrails(pv.CreateView("RenderView"))
        tf = frame([0, 0, 0], np.eye(3))
        chunks = vtkMultiBlockDataSet()
        source = pv.TrivialProducer()
        source.GetClientSideObject().SetOutput(chunks)
        for step in range(4):
            for rank in range(2):
                ids = np.arange((rank + step) % 2, 17, 2)
                part = producer(np.column_stack((ids, ids * 0, ids * 0 + step)), ParticleIDs=ids)
                chunks.SetBlock(rank, part.GetClientSideObject().GetOutputDataObject(0))
            trails.sample(step, source, tf, "Percent", 30, 3)
        self.assertEqual(trails.data.GetNumberOfLines(), 6)
        self.assertEqual(trails.data.GetNumberOfPoints(), 18)
        trails.sample(3, source, tf, "Percent", 30, 2)
        self.assertEqual(trails.data.GetNumberOfPoints(), 12)
        for mode, value, size in (("Count", 100, 17), ("Count", 3, 3), ("Percent", 100, 17), ("Percent", 0, 0)):
            trails.reset()
            for step in (1, 2):
                trails.sample(step, source, tf, mode, value, 2)
            self.assertEqual(trails.data.GetNumberOfLines(), size)

    # Reducing a paused sample preserves matching histories. Newly added IDs acquire their lines on the next step.
    def test_trail_sample_change_while_paused(self):
        trails = ParticleTrails(pv.CreateView("RenderView"))
        tf = frame([0, 0, 0], np.eye(3))
        particles = producer([[i, 0, 0] for i in range(12)], ParticleIDs=np.arange(12))
        for step in range(4):
            trails.sample(step, particles, tf, amount=8)
        trails.sample(3, particles, tf, amount=4, resample=True)
        self.assertEqual(trails.data.GetNumberOfPoints(), 16)
        trails.sample(3, particles, tf, "Percent", 100, resample=True)
        self.assertEqual(trails.data.GetNumberOfLines(), 4)
        trails.sample(4, particles, tf, "Percent", 100)
        self.assertEqual(trails.data.GetNumberOfLines(), 12)

    # Emission fills the requested share. Duplicate callbacks and a completely empty frame cannot join new tracks.
    def test_trails_during_emission_and_loss(self):
        trails = ParticleTrails(pv.CreateView("RenderView"))
        tf = frame([0, 0, 0], np.eye(3))
        early = producer([[0, 0, 0]], ParticleIDs=[1])
        full = producer([[0, 0, 0], [0, 0, 1], [0, 0, 2]], ParticleIDs=[1, 2, 3])
        empty = producer(np.empty((0, 3)), ParticleIDs=np.empty(0, dtype=np.int64))
        for step, particles, lines in ((1, early, 0), (2, full, 1), (2, full, 1), (3, full, 3),
                                       (4, empty, 0), (5, full, 0), (6, full, 3)):
            trails.sample(step, particles, tf, "Percent", 100, 2)
            self.assertEqual(trails.data.GetNumberOfLines(), lines)

    # A moving bunch midpoint crosses the near and far faces of independently placed, same-name elements.
    def test_geometry_passage(self):
        blocks = vtkMultiBlockDataSet()
        source = pv.TrivialProducer()
        for i, z in enumerate((.0004, .010)):
            leaf = producer([[0., 0., z], [0., 0., z + .002]])
            blocks.SetBlock(i, leaf.GetClientSideObject().GetOutputDataObject(0))
            blocks.GetMetaData(i).Set(vtkCompositeDataSet.NAME(), "SOL")
        source.GetClientSideObject().SetOutput(blocks)
        first, second = [e["selector"] for e in geometry_elements(source)]
        bounds = (0., 0., 0., 0., -.001, .001)
        self.assertEqual(passage_position(bounds), 0)
        self.assertEqual(element_passage(source, passage_position(bounds)), (set(), set()))
        for low, high, entered, cleared in ((-.001, .002, {first}, set()), (0., .006, {first}, {first}),
                                            (.009, .012, {first, second}, {first})):
            z = passage_position((0., 0., 0., 0., low, high))
            self.assertEqual(element_passage(source, z), (entered, cleared))
        self.assertIsNone(passage_position(None))

    # A plane cuts a single unsegmented box between its faces. Moving it resizes the visible part in a real render.
    def test_continuous_passage_render(self):
        view = pv.CreateView("RenderView")
        view.Set(OrientationAxesVisibility=0, UseColorPaletteForBackground=0, Background=[0, 0, 0])
        box = pv.Box(ZLength=1, XLength=.2, YLength=.2)
        display = pv.Show(box, view)
        display.Set(ColorArrayName=["POINTS", ""], Ambient=1, Diffuse=0, AmbientColor=[1, 1, 1])
        pv.Render(view)
        view.Set(CameraPosition=[3, 0, 0], CameraFocalPoint=[0, 0, 0], CameraViewUp=[0, 1, 0],
                 CameraParallelProjection=1, CameraParallelScale=.65)

        with TemporaryDirectory() as folder:
            def pixels():
                path = str(Path(folder) / "box.png")
                pv.SaveScreenshot(path, view, ImageResolution=[300, 300])
                reader = vtkPNGReader()
                reader.SetFileName(path)
                reader.Update()
                return vtk_to_numpy(reader.GetOutput().GetPointData().GetScalars())[:, 0] > 64

            whole = pixels()
            self.assertGreater(whole.sum(), 1000)
            planes = PassagePlanes()
            planes.attach(display, planes.ahead)
            for z in (-.25, 0., .25):
                planes.move(z)
                ahead = pixels()
                self.assertAlmostEqual(ahead.sum() / whole.sum(), .5 - z, delta=.015)
            planes.detach()
            planes.attach(display, planes.behind)
            behind = pixels()
            np.testing.assert_array_equal(ahead | behind, whole)
            self.assertLess((ahead & behind).sum(), whole.sum() * .01)
            planes.detach()
            np.testing.assert_array_equal(pixels(), whole)

    # Integrating every cell, including the upper boundary, recovers the signed sum of macroparticle charges.
    def test_density_integrates_to_charge(self):
        xyz = [[-1, -1, -1], [0, .2, .5], [1, 1, 1]]
        density = ChargeDensity()
        for particles, expected in ((producer(xyz), -6.), (producer(xyz, Q=[-.5, 1., 3.]), 3.5)):
            density.update(particles, -2.)
            cells = vtk_to_numpy(density.grid.GetCellData().GetScalars())
            self.assertAlmostEqual(cells.sum() * np.prod(density.grid.GetSpacing()), expected)
        density.update(producer([[0, 0, 0]]), 2.)
        self.assertEqual(density.grid.GetNumberOfCells(), 0)

    # Switch following off in a translated and rotated frame. After a mouse rotation, every
    # camera point and its up direction must stay fixed in the lab as the bunch turns again.
    def test_lab_fixed_bunch_camera(self):
        view = pv.CreateView("RenderView")
        view.CameraPosition = [3, 2, 6]
        view.CameraFocalPoint = [1, 2, 0]
        view.CenterOfRotation = [1, 0, 0]
        view.CameraViewUp = [0, 1, 0]
        view.CameraParallelProjection = 1
        view.CameraParallelScale = 2.5
        camera = BunchCamera()
        old = transform(frame([1, -2, 3], [[0, -1, 0], [1, 0, 0], [0, 0, 1]]))
        new = transform(frame([3, 4, -8], [[1, 0, 0], [0, 0, -1], [0, 1, 0]]))
        camera.update(view, False, None, old)
        view.GetActiveCamera().Azimuth(25)
        view.GetActiveCamera().Roll(12)

        def laboratory_pose(reference):
            origin, rotation = reference
            view.SynchronizeCameraProperties()
            points = [rotation @ (getattr(view, key) - origin) for key in
                      ("CameraPosition", "CameraFocalPoint", "CenterOfRotation")]
            return [*points, rotation @ view.CameraViewUp]

        expected = laboratory_pose(old)
        camera.update(view, False, None, new)
        np.testing.assert_allclose(laboratory_pose(new), expected, atol=1e-12)
        camera.update(view, False, None, new)
        np.testing.assert_allclose(laboratory_pose(new), expected, atol=1e-12)
        self.assertAlmostEqual(view.CameraParallelScale, 2.5)

        orientation = camera_orientation(view)
        distance = view.GetActiveCamera().GetDistance()
        camera.update(view, True, [1, 2, 3], None, recenter=True)
        np.testing.assert_allclose(view.CameraFocalPoint, [1, 2, 3])
        camera.update(view, True, [3, 4, 5], None)
        np.testing.assert_allclose(view.CameraFocalPoint, [3, 4, 5])
        np.testing.assert_allclose(camera_orientation(view), orientation, atol=1e-12)
        self.assertAlmostEqual(view.GetActiveCamera().GetDistance(), distance)
        self.assertAlmostEqual(view.CameraParallelScale, 2.5)

    # Rotate either real VTK camera, including roll. Each pane must retain its focal point, distance and zoom.
    def test_link_camera_angles(self):
        bunch, overview = (pv.CreateView("RenderView") for _ in range(2))
        bunch.CameraFocalPoint, bunch.CameraPosition = [0, 0, 0], [0, 0, 3]
        overview.CameraFocalPoint, overview.CameraPosition = [7, 8, 9], [7, 8, 29]
        overview.CameraParallelProjection = 1
        overview.CameraParallelScale = 4
        link = CameraAngleLink()
        self.assertIs(link.sync(bunch, overview), overview)
        for driver, other in ((overview, bunch), (bunch, overview)):
            driver.GetActiveCamera().Azimuth(35)
            driver.GetActiveCamera().Roll(15)
            self.assertIs(link.sync(bunch, overview), other)
            np.testing.assert_allclose(camera_orientation(bunch), camera_orientation(overview), atol=1e-10)
            self.assertIsNone(link.sync(bunch, overview))
        np.testing.assert_allclose(bunch.CameraFocalPoint, [0, 0, 0])
        np.testing.assert_allclose(overview.CameraFocalPoint, [7, 8, 9])
        self.assertAlmostEqual(bunch.GetActiveCamera().GetDistance(), 3)
        self.assertAlmostEqual(overview.GetActiveCamera().GetDistance(), 20)
        overview.CameraParallelScale = 2
        self.assertIsNone(link.sync(bunch, overview))
        self.assertEqual(overview.CameraParallelScale, 2)

    # Coupling can start from the selected beamline pane. An explicit toolbar command from
    # either pane wins even when the other camera has also moved since the previous poll.
    def test_coupled_direction_from_selected_pane(self):
        beam, beamline = (pv.CreateView("RenderView") for _ in range(2))
        beam.CameraFocalPoint, beam.CameraPosition = [0, 0, 0], [0, 0, 3]
        beamline.CameraFocalPoint, beamline.CameraPosition = [2, 0, 0], [2, 7, 0]
        beamline.CameraViewUp = [0, 0, 1]
        link = CameraAngleLink()
        directions = CameraDirections((37, 12))
        for source, target, axis in ((beamline, beam, "Y"), (beamline, beam, "X"), (beam, beamline, "Oblique")):
            target.GetActiveCamera().Azimuth(20)
            directions.select(source, axis)
            expected = camera_orientation(source)
            self.assertIs(link.sync(beam, beamline, source), target)
            np.testing.assert_allclose(camera_orientation(target), expected, atol=1e-10)
            self.assertIsNone(link.sync(beam, beamline))
        self.assertAlmostEqual(beam.GetActiveCamera().GetDistance(), 3)
        self.assertAlmostEqual(beamline.GetActiveCamera().GetDistance(), 7)
        np.testing.assert_allclose(beamline.CameraFocalPoint, [2, 0, 0])

    # Use leaf element_type strings, including repeated types and an unlabelled block, in one local ParaView session.
    def test_categorical_geometry_and_legend(self):
        blocks = vtkMultiBlockDataSet()
        for i, name in enumerate(("RFCAVITY", "SOLENOID", "SOLENOID", "")):
            leaf = vtkPolyData()
            if name:
                label = vtkStringArray()
                label.SetName("element_type")
                label.InsertNextValue(name)
                leaf.GetFieldData().AddArray(label)
            blocks.SetBlock(i, leaf)
        source = pv.TrivialProducer()
        source.GetClientSideObject().SetOutput(blocks)
        source.UpdatePipeline()
        elements = geometry_elements(source)
        colours = element_colours(elements, {"RFCAVITY": "#ffffff"})
        self.assertEqual(set(colours), {"RFCAVITY", "SOLENOID"})
        self.assertEqual(colours["RFCAVITY"], "#ffffff")
        colours["SOLENOID"] = "#00ff00"
        for view in (pv.CreateView("RenderView"), pv.CreateView("RenderView")):
            display = pv.Show(source, view)
            props, entries = block_styles(elements, .4, colours, set(), set(), {}, {}, {})
            set_geometry_display(display, props, True, .4, "Surface")
            set_geometry_legend(view, entries, True)
            self.assertEqual(display.ColorArrayName.GetData(), ["FIELD", "element_type"])
            self.assertEqual([label for _, label, _ in entries], ["Unspecified type", "RFCAVITY", "SOLENOID"])
            self.assertEqual(list(display.LookupTable.IndexedColors)[-6:], [1, 1, 1, 0, 1, 0])
            bar = pv.GetScalarBar(display.LookupTable, view)
            self.assertTrue(bar.Visibility)
            set_geometry_display(display, props, True, .5, "Surface")
            set_geometry_legend(view, entries, False)
            self.assertFalse(bar.Visibility)
            self.assertEqual(display.Opacity, .5)
        empty = producer([[0, 0, 0]])
        self.assertEqual(element_colours(geometry_elements(empty), colours), {})

    # Desktop and PNG views should show both jaws and omit the hidden pipes from the view and legend.
    def test_preset_jaw_visibility(self):
        blocks = vtkMultiBlockDataSet()
        for i, kind in enumerate(("BOX", "COLLIMATOR", "BOX")):
            leaf = vtkPolyData()
            label = vtkStringArray()
            label.SetName("element_type")
            label.InsertNextValue(kind)
            leaf.GetFieldData().AddArray(label)
            blocks.SetBlock(i, leaf)
        source = pv.TrivialProducer()
        source.GetClientSideObject().SetOutput(blocks)
        source.UpdatePipeline()
        view = pv.CreateView("RenderView")
        display = pv.Show(source, view)
        spec = dict(geometry=dict(representation="Surface", opacity=.2, by_type=True),
                    hidden_types=["COLLIMATOR"], legend=True)
        with patch("opalx_viz.rendering.views.preset_colours", return_value={"BOX": "#777777", "COLLIMATOR": "#999999"}):
            apply_styles([view], spec, None, None, source, None)
        self.assertEqual(list(display.BlockSelectors), ["//*[@cid='1']", "//*[@cid='3']"])
        self.assertEqual(list(display.LookupTable.Annotations), ["BOX", "BOX"])

    # The generated contour and fill are separate VTK leaves but one physical
    # placement. Check the actual selectors and per-part properties in ParaView.
    def test_illustrated_placement(self):
        blocks = vtkMultiBlockDataSet()
        for i, part in enumerate(("outline", "face", "outline", "face")):
            cube = vtkCubeSource()
            cube.Update()
            leaf = cube.GetOutput()
            for key, value in (("display_part", part), ("element_type", "SOLENOID"),
                               ("element_name", "S"), ("placement_id", f"S[{1+i//2}]"),
                               ("coil_group", "S[1]")):
                field = vtkStringArray()
                field.SetName(key)
                field.InsertNextValue(value)
                leaf.GetFieldData().AddArray(field)
            blocks.SetBlock(i, leaf)
        source = pv.TrivialProducer()
        source.GetClientSideObject().SetOutput(blocks)
        source.UpdatePipeline()
        elements = geometry_elements(source)
        self.assertEqual([e["label"] for e in elements], ["S [1]", "S [2]"])
        first, second = elements
        def style(hidden=(), colours=None, representation="Surface"):
            return block_styles(elements, .16, {"SOLENOID": "#43d6a6"}, (), hidden,
                                {}, {}, colours or {}, representation)
        props, entries = style()
        self.assertEqual(props["BlockSelectors"], [first["selector"], first["face"]])
        self.assertGreater(float(props["BlockOpacities"][1]), .8)
        self.assertEqual(entries[0][1], "SOLENOID ×2")
        props, _ = style({"S[1]"}, {"S[2]": "#123456"})
        self.assertEqual(props["BlockColors"][::4], [second["selector"], second["face"]])
        self.assertEqual(props["BlockSelectors"], props["BlockColors"][::4])
        wire, _ = style({"S[1]"}, representation="Wireframe")
        self.assertEqual(wire["BlockSelectors"], [second["selector"]])
        view = pv.CreateView("RenderView")
        display = pv.Show(source, view)
        set_geometry_display(display, wire, True, .16, "Wireframe")
        self.assertEqual(list(display.BlockSelectors), [second["selector"]])
        self.assertEqual(element_passage(source, 1.)[1], {first["selector"], second["selector"]})

    # Repeated names must address distinct leaves in a nested VTM, including after hiding all and restoring defaults.
    def test_individual_beamline_elements(self):
        group = vtkMultiBlockDataSet()
        for i, name in enumerate(("S", "S", "CUSTOM")):
            leaf = vtkPolyData()
            if i < 2:
                label = vtkStringArray()
                label.SetName("element_name")
                label.InsertNextValue(name)
                leaf.GetFieldData().AddArray(label)
            group.SetBlock(i, leaf)
            group.GetMetaData(i).Set(vtkCompositeDataSet.NAME(), name)
        blocks = vtkMultiBlockDataSet()
        blocks.SetBlock(0, group)
        source = pv.TrivialProducer()
        source.GetClientSideObject().SetOutput(blocks)
        source.UpdatePipeline()
        elements = geometry_elements(source)
        self.assertEqual([e["label"] for e in elements], ["S [1]", "S [2]", "CUSTOM"])
        first, second, custom = elements
        hierarchy = source.GetDataInformation().GetHierarchy()
        nodes = [tuple(hierarchy.SelectNodes([e["selector"]])) for e in elements]
        self.assertTrue(all(len(node) == 1 for node in nodes))
        self.assertEqual(len(set(nodes)), 3)
        display = pv.Show(source, pv.CreateView("RenderView"))
        props, entries = block_styles(elements, .4, {}, set(), {first["key"]}, {}, {second["key"]: .85}, {})
        set_geometry_display(display, props, False, .4, "Wireframe")
        self.assertEqual(display.Representation, "Wireframe")
        self.assertEqual(list(display.BlockSelectors), [second["selector"], custom["selector"]])
        self.assertEqual(list(display.BlockOpacities), [second["selector"], "0.85"])
        props, entries = block_styles(elements, .4, {}, set(), {e["key"] for e in elements}, {}, {}, {})
        self.assertEqual(props["BlockSelectors"], [])
        self.assertEqual(entries, [])
        props, _ = block_styles(elements, .4, {}, set(), set(), {}, {}, {})
        self.assertEqual(props["BlockSelectors"], ["/"])
        self.assertEqual(props["BlockOpacities"], [])

    # A hidden type gates its members. Individual colours and opacities override independently and reset to the type.
    def test_beamline_style_inheritance(self):
        elements = [dict(key=k, label=k, selector="/"+k, type=t)
                    for k, t in (("A", "SOLENOID"), ("B", "SOLENOID"), ("GUN", "RFCAVITY"))]
        palette = {"SOLENOID": "#00ff00", "RFCAVITY": "#ffcc00"}
        def resolve(hidden=(), local_hidden=(), opacity=None, colour=None):
            return block_styles(elements, .2, palette, set(hidden), set(local_hidden), {"SOLENOID": .6},
                                opacity or {}, colour or {})
        props, entries = resolve(opacity={"A": .8}, colour={"A": "#ff0000"})
        self.assertEqual(props["BlockOpacities"], ["/A", "0.8", "/B", "0.6"])
        self.assertEqual(props["BlockColors"], ["/A", "1.0", "0.0", "0.0"])
        self.assertEqual([(label, c) for _, label, c in entries], [
            ("RFCAVITY", "#ffcc00"), ("SOLENOID", "#00ff00"), ("A", "#ff0000")])
        props, entries = resolve(hidden=["SOLENOID"], opacity={"A": .8}, colour={"A": "#ff0000"})
        self.assertEqual(props, dict(BlockSelectors=["/GUN"], BlockOpacities=[], BlockColors=[]))
        self.assertEqual(entries, [("RFCAVITY","RFCAVITY","#ffcc00")])
        props, entries = resolve(local_hidden=["B"], opacity={"GUN":0}, colour={"A":"#ff0000"})
        self.assertEqual([e[1] for e in entries], ["A"])
        props, _ = resolve()
        self.assertEqual(props["BlockOpacities"], ["/A", "0.6", "/B", "0.6"])
        self.assertEqual(props["BlockColors"], [])

    # Each Cartesian axis flips through the focus and back, keeping roll and scale. A manual orbit
    # clears the indicator and the next click returns to the positive axis.
    def test_reverse_camera_direction(self):
        directions = CameraDirections((61, -23))
        view = pv.CreateView("RenderView")
        focus = np.array([1., -2., 3.])
        view.CameraFocalPoint = focus
        view.CameraPosition = focus + [2, 3, 6]
        view.CameraParallelProjection = 1
        view.CameraParallelScale = 2.5
        for axis in ("X", "Y", "Z"):
            directions.select(view, axis)
            self.assertEqual(directions.matching(view), {axis: 1})
            front, up = camera_orientation(view)
            directions.select(view, axis)
            self.assertEqual(directions.matching(view), {axis: -1})
            np.testing.assert_allclose(camera_orientation(view), [-np.array(front), up], atol=1e-12)
            np.testing.assert_allclose(view.CameraPosition, focus - 7 * np.array(front))
            self.assertEqual(view.CameraParallelScale, 2.5)
            directions.select(view, axis)
            np.testing.assert_allclose(camera_orientation(view), [front, up], atol=1e-12)
            view.GetActiveCamera().Azimuth(12)
            self.assertEqual(directions.matching(view), {})
            directions.select(view, axis)
            self.assertEqual(directions.matching(view), {axis: 1})

    # A second Oblique click mirrors eye and up across the Y-Z plane of the bunch and a
    # third restores the deck pose. A head-on deck has only one distinct side.
    def test_mirrored_oblique_camera(self):
        view = pv.CreateView("RenderView")
        focus = np.array([1., -2., 3.])
        mirror = np.array([-1., 1., 1.])
        for angles in ((37, 12), (-61, -23), (0, 12)):
            with self.subTest(angles=angles):
                directions = CameraDirections(angles)
                view.CameraFocalPoint = focus
                view.CameraPosition = focus + [2, 3, 6]
                view.CameraViewAngle = 28
                directions.select(view, "Oblique")
                eye, up = camera_orientation(view)
                directions.select(view, "Oblique")
                np.testing.assert_allclose(camera_orientation(view), [eye * mirror, up * mirror], atol=1e-12)
                np.testing.assert_allclose(view.CameraPosition, focus + 7 * (eye * mirror))
                np.testing.assert_allclose(view.CameraFocalPoint, focus)
                self.assertEqual(view.CameraViewAngle, 28)
                self.assertEqual(directions.matching(view)["Oblique"], -1 if angles[0] else 1)
                directions.select(view, "Oblique")
                np.testing.assert_allclose(camera_orientation(view), [eye, up], atol=1e-12)

    # One local ParaView view must preserve zoom/focus on each axial rotation and support both splat shaders.
    def test_camera_and_particle_style(self):
        view = pv.CreateView("RenderView")
        source = producer([[0, 0, 0], [1, 2, 3]])
        display = pv.Show(source, view)
        try:
            view.CameraFocalPoint = [1, 2, 3]
            view.CameraPosition = [1, 2, 8]
            view.CameraParallelScale = 7
            directions = CameraDirections((37, 12))
            for axis, expected in zip("XYZ", ([6, 2, 3], [1, 7, 3], [1, 2, 8])):
                directions.select(view, axis)
                np.testing.assert_allclose(view.CameraPosition, expected)
                np.testing.assert_allclose(view.CameraFocalPoint, [1, 2, 3])
                self.assertEqual(view.CameraParallelScale, 7)
            for mode, shader in (("Gaussian spheres","Sphere"), ("Gaussian blur","Gaussian Blur")):
                style_particles(display, [0,1,0,2,0,3], mode, 2.)
                self.assertEqual(display.GetProperty("Representation").GetData(), "Point Gaussian")
                self.assertEqual(display.GetProperty("ShaderPreset").GetData(), shader)
                self.assertAlmostEqual(display.GaussianRadius, np.sqrt(14)/100)
            style_particles(display, [0,1,0,2,0,3], "Points", 2.)
            self.assertEqual(display.PointSize, 8)
        finally:
            pv.Delete(display)
            pv.Delete(source)
            pv.Delete(view)

    # Changing trame field modes preserves the signed colour range. Crossed slices share
    # one output and stay centred even after the user moved the single plane.
    def test_field_modes_and_range(self):
        self.assertIsNone(colour_limits(float("nan"), 2))
        self.assertIsNone(colour_limits(0, 0))
        source = pv.Wavelet()
        field = pv.Calculator(Input=source)
        field.ResultArrayName = "E_self"
        field.Function = "coordsX*iHat + coordsY*jHat + coordsZ*kHat"
        field.UpdatePipeline()
        view = pv.CreateView("RenderView")
        rendering = FieldRendering(view)
        try:
            for mode in ("Slice", "X and Y slices", "Volume", "Vector arrows", "Slice"):
                rendering.update(field, "E_self", mode, "X", "Y", .25, "Viridis", (-12., 12.), .4)
                if mode == "X and Y slices":
                    x, y, combined = rendering.filters
                    self.assertEqual(list(x.SliceType.Normal), [1., 0., 0.])
                    self.assertEqual(list(y.SliceType.Normal), [0., 1., 0.])
                    self.assertEqual(list(y.SliceType.Origin), [0., 0., 0.])
                    self.assertIn("E_self", combined.PointData.keys())
                output = rendering.filters[-1]
                self.assertGreater(output.GetDataInformation().GetNumberOfPoints(), 0)
                rgb = list(rendering.display.LookupTable.RGBPoints)
                np.testing.assert_allclose([rgb[0],rgb[-4]], [-12.,12.])
                if mode == "Volume":
                    limits = output.PointData["Electric field component"].GetRange()
                    self.assertLess(limits[0], -9.9)
                    self.assertGreater(limits[1], 9.9)
                if mode != "Volume":
                    self.assertEqual(rendering.display.LookupTable.GetProperty("VectorMode").GetData(), "Component")
                    self.assertEqual(rendering.display.LookupTable.VectorComponent, 0)
                if mode == "Vector arrows":
                    self.assertEqual(output.OrientationArray.GetArrayName(), "E_self")
                    self.assertEqual(output.MaximumNumberOfSamplePoints, 350)
            rendering.hide()
            self.assertFalse(rendering.display.Visibility)
        finally:
            rendering.clear()
            pv.Delete(field)
            pv.Delete(source)
            pv.Delete(view)

    # Only the HTTP listener may bind the public port. Port zero must reach trame for kernel allocation.
    def test_launcher_leaves_browser_port_to_trame(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            busy = listener.getsockname()[1]
            for requested in (busy, 0):
                public, internal = ports("TRAME", requested)
                self.assertEqual(public, requested)
                self.assertNotIn(internal, (0, busy))

    # A flushed header makes chart choices available before either bunch emits its first complete sample.
    def test_diagnostic_header_before_samples(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "diagnostics.csv"
            path.write_text("step,bunch,t,s,energy,rms_x\n")
            history = BeamHistory(path)
            self.assertTrue(history.read())
            self.assertEqual(history.columns[4:], ["energy", "rms_x"])
            self.assertFalse(history.read())
            self.assertEqual(history.page("0", "energy", "t", 0, 10), [])
            history.stream.close()

    # A window counts complete samples per bunch, independently of the step spacing.
    # Looking up a page while the next CSV row is partial must preserve the reader position.
    def test_partial_rows_and_history_windows(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "diagnostics.csv"
            history = BeamHistory(path)
            self.assertFalse(history.read())
            path.write_text("step,bunch,t,s,energy\n1,1,.1,0,7\n2,0,.2")
            self.assertTrue(history.read())
            self.addCleanup(history.stream.close)
            self.assertEqual(history.page("1", "energy", "t", 0, 20), [[.1, 7.]])
            self.assertEqual(history.count("0"), 0)
            with path.open("a") as stream:
                stream.write(",0,3\n")
                for i in range(3, 521):
                    stream.write(f"{2*i},0,0,0,2\n")
                stream.write("2000,1,.4,2,nan\n")
            self.assertTrue(history.read())
            total = history.count("0")
            self.assertEqual(total, 519)
            recent = history.page("0", "energy", "step", total - 512, total)
            self.assertEqual((len(recent), recent[0], recent[-1]), (512, [18., 2.], [1040., 2.]))
            self.assertEqual(history.page("0", "energy", "step", total - 1, total), [recent[-1]])
            full = history.page("0", "energy", "step", 0, total + 10)
            self.assertEqual((len(full), full[0], full[-1]), (519, [2., 3.], recent[-1]))
            self.assertEqual(history.page("1", "energy", "s", 0, total), [[0., 7.], [2., None]])
            self.assertEqual(history.page("missing", "energy", "s", 0, total), [])
            self.assertFalse(history.read())

    # A long full-history chart fetches bounded pages. Samples appended after an earlier
    # page was fetched must be retrievable without a gap or a replay of the earlier points.
    def test_diagnostic_pages_during_tracking(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "diagnostics.csv"
            size = BeamHistory.PAGE_SIZE
            with path.open("w") as stream:
                stream.write("step,bunch,t,s,energy\n")
                for i in range(size + 5):
                    stream.write(f"{i},0,0,0,{i}\n")
            history = BeamHistory(path)
            while history.read():
                pass
            self.addCleanup(history.stream.close)
            first = history.page("0", "energy", "step", 0, size + 5)
            self.assertEqual(len(first), size)
            with path.open("a") as stream:
                stream.write(f"{size+5},0,0,0,{size+5}\n")
            self.assertTrue(history.read())
            rest = history.page("0", "energy", "step", size, history.count("0"))
            self.assertEqual([p[0] for p in first + rest], list(range(size + 6)))


if __name__ == "__main__":
    unittest.main()
