"""Test preset selection, geometry hints and browser controls without running a server."""
from importlib.util import find_spec
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "catalyst"))
from opalx_viz.config import configuration, unavailable
from opalx_viz.geometry.placements import placements
from opalx_viz.trame.settings import BrowserSettings


class State(SimpleNamespace):
    def update(self, values):
        vars(self).update(values)


class TestPresets(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.deck = Path(folder.name)
        self.presets = self.deck / "presets"
        self.presets.mkdir()
        self.args = SimpleNamespace(deck=self.deck, preset=None, pipeline="particles", features="default",
                                    camera_fit=None, camera_angle=None, zoom=None, live=True, trame=True,
                                    geometry=None, mesh=False, png=False, interval=7, output=[])

    # Omitting VISUAL_PRESET uses the same coloured lattice and deck camera as an explicit default.
    def test_automatic_default(self):
        self.args.camera_angle = ["18,64"]
        self.args.png = True
        cfg = configuration(self.args)
        self.args.preset = "default"
        self.assertEqual(cfg, configuration(self.args))
        self.assertEqual(cfg["visual_preset"], "default")
        self.assertTrue(cfg["geometry"])
        self.assertTrue(cfg["initial"]["geometry"]["by_type"])
        self.assertEqual(cfg["initial"]["angles"], [(18., 64.)])
        self.assertEqual(cfg["images"][0]["scene"], cfg["initial"])
        self.assertFalse(cfg["mesh"])
        self.args.trame = False
        self.assertEqual(configuration(self.args)["initial"], cfg["initial"])

    # Only active views count. A PNG can require the lattice even when Live starts without it.
    def test_active_outputs(self):
        self.args.live, self.args.png = False, True
        self.args.output = [["P", "2", "particles=yellow-points"]]
        self.assertFalse(configuration(self.args)["geometry"])
        self.args.live = True
        self.assertTrue(configuration(self.args)["geometry"])
        (self.presets / "particles.json").write_text('{"particles":"yellow-points"}')
        self.args.preset = "particles"
        self.assertFalse(configuration(self.args)["geometry"])
        self.args.output.append(["G", "3", "preset=beamline"])
        cfg = configuration(self.args)
        self.assertTrue(cfg["geometry"])
        self.assertNotIn("geometry", cfg["initial"])
        self.assertNotIn("geometry", cfg["images"][0]["scene"])
        self.assertIn("geometry", cfg["images"][1]["scene"])

    # FALSE removes geometry from Live, trame choices and PNGs. TRUE can preload a hidden model.
    def test_geometry_overrides(self):
        self.args.geometry, self.args.png = False, True
        self.args.output = [["A", "1", "preset=beamline"]]
        cfg = configuration(self.args)
        self.assertFalse(cfg["geometry"])
        self.assertNotIn("geometry", cfg["initial"])
        self.assertNotIn("geometry", cfg["images"][0]["scene"])
        self.assertNotIn("geometry", cfg["presets"]["beamline"])
        self.args.geometry = True
        self.args.output = [["P", "1", "geometry=OFF"]]
        self.args.live = False
        cfg = configuration(self.args)
        self.assertTrue(cfg["geometry"])
        self.assertNotIn("geometry", cfg["images"][0]["scene"])
        self.assertIn("particles", cfg["images"][0]["scene"])

    # Legacy PIPELINE field selections must still request the mesh and honour the particle choice.
    def test_pipeline_fields(self):
        self.args.mesh = True
        for pipeline in ("field-slice", "particles-and-field-slice"):
            self.args.pipeline = pipeline
            cfg = configuration(self.args)
            self.assertTrue(cfg["mesh"])
            self.assertIn("fields", cfg["initial"])
            self.assertEqual("particles" in cfg["initial"], pipeline != "field-slice")

    # Every level uses the same catalogue. Hiding an open tool keeps recording and camera state intact.
    def test_levels(self):
        cfg = configuration(self.args)
        self.assertEqual(cfg["features"], dict(simple=[], default=["diagnostics", "capture"],
                                               advanced=["diagnostics", "capture", "steering"]))
        state = State(drawer="Steering", drawer_open=True, recording=True, camera="Both", diagnostics_open=True)
        settings = BrowserSettings(SimpleNamespace(state=state))
        settings.configure(cfg)
        self.assertFalse(state.drawer_open)
        self.assertEqual(state.feature_level, "default")
        for level in ("simple", "advanced", "default"):
            settings.level(level)
            self.assertEqual(state.features, cfg["features"][level])
            self.assertEqual(settings.catalogue, cfg["presets"])
            self.assertTrue(state.recording)
            self.assertEqual(state.camera, "Both")
        self.assertFalse(state.diagnostics_open)

    # A custom tool file may select a subset, but misspelled tool names must fail during setup.
    def test_custom_tools(self):
        self.args.features = "tools.json"
        path = self.deck / self.args.features
        path.write_text('{"features":["capture"]}')
        self.assertEqual(configuration(self.args)["features"]["tools.json"], ["capture"])
        path.write_text('{"features":["unknown"]}')
        with self.assertRaisesRegex(ValueError, "Invalid features"):
            configuration(self.args)

    # The global preset, two independent images and an inactive field preset must share no overrides.
    def test_image_overrides(self):
        (self.presets / "my-view.json").write_text(json.dumps(dict(particles="yellow-points",
            geometry="wireframe", camera=dict(angle=[20, 10]))))
        self.args.geometry, self.args.png, self.args.preset = True, True, "my-view"
        self.args.camera_angle = ["30,5"]
        self.args.output = [["A", "7"], ["B", "3", "preset=my-view", "angle=90", "angle=0",
                                          "geometry=OFF", "resolution=640", "resolution=400"]]
        cfg = configuration(self.args)
        first, second = cfg["images"]
        self.assertEqual(first["scene"], cfg["initial"])
        self.assertEqual(first["scene"]["angles"], [(20, 10)])
        self.assertEqual(second["scene"]["angles"], [(90, 0)])
        self.assertEqual(second["resolution"], [640, 400])
        self.assertNotIn("geometry", second["scene"])
        self.assertIn("geometry", cfg["presets"]["my-view"])
        self.assertFalse(cfg["mesh"])
        self.assertIn("electric-field", cfg["presets"])
        self.assertTrue(unavailable(cfg["presets"]["electric-field"], ["particles"], ["Solid"], []))

    # Explicit layers replace the default scene. Enabling the electric field needs the PIC3D input.
    def test_field_requirements(self):
        self.args.output = [["F", "1", "fields=electric-magnitude"]]
        with self.assertRaisesRegex(ValueError, "PIC3D"):
            configuration(self.args)
        self.args.mesh = True
        cfg = configuration(self.args)
        self.assertTrue(cfg["mesh"])
        self.assertNotIn("particles", cfg["images"][0]["scene"])

    # Ambiguous or broken deck presets must produce an actionable configuration error.
    def test_invalid_presets(self):
        p = self.presets / "default.json"
        p.write_text('{"particles":"yellow-points"}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            configuration(self.args)
        p.rename(self.presets / "other.json")
        (self.presets / "other.json").write_text('{"geometry":"unknown"}')
        with self.assertRaisesRegex(ValueError, "unknown"):
            configuration(self.args)

    # Distinct occurrences keep their IDs and must be selected explicitly when a name repeats.
    def test_placement_groups(self):
        elements = [dict(name="M", type="FIELDMAP", transverse=dict(semi_x=.1)) for _ in range(2)]
        self.assertEqual([e["placement_id"] for e in placements(elements)], ["M[1]", "M[2]"])
        path = self.deck / "groups.json"
        group = dict(type="SOLENOID", sources=["M"], dimensions="M[1]", wall=.02)
        path.write_text(json.dumps(dict(groups=[group])))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            placements(elements, path)
        group["sources"] = ["M[1]", "M[2]"]
        path.write_text(json.dumps(dict(groups=[group])))
        body, = placements(elements, path)
        self.assertEqual(body["source_ids"], group["sources"])
        path.write_text(json.dumps(dict(groups=[group, group])))
        with self.assertRaisesRegex(ValueError, "Multiple groups"):
            placements(elements, path)

    # The transverse directions are local to the jaw station. Duplicate names, a bend
    # and reversed placement order must all preserve separate, inward-facing jaws.
    def test_jaw_pairs(self):
        rotation = [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]
        def jaw(position):
            return dict(name="J", type="BOX", rotation=rotation, position=position,
                        transverse=dict(semi_x=.3, semi_y=.2), length=.1)

        jaws = [jaw([3, 1, 4]), jaw([3, 1, 5]), jaw([4, 0, 5]), jaw([4, 1, 5])]
        paired = placements(jaws)
        self.assertEqual([j["jaw_face"] for j in paired], [(0, -1), (0, 1), (1, 1), (1, -1)])
        self.assertEqual([j["placement_id"] for j in paired], ["J[1]", "J[2]", "J[3]", "J[4]"])
        hints = self.deck / "placements.json"
        hints.write_text('{"box_style": "solid"}')
        self.assertFalse(any("jaw_face" in j for j in placements(jaws, hints)))
        hints.write_text('{"box_style": "unknown"}')
        with self.assertRaisesRegex(ValueError, "box_style"):
            placements(jaws, hints)

    # A lone block, overlapping blocks, separate stations and ambiguous neighbours stay solid.
    def test_unpaired_boxes(self):
        def box(x, y=0, z=0):
            return dict(name="B", type="BOX", rotation=np.eye(3).tolist(), position=[x, y, z],
                        transverse=dict(semi_x=.3, semi_y=.2), length=.1)

        for boxes in ([box(0)], [box(0), box(.5)], [box(0), box(1, z=.2)],
                      [box(0), box(1, y=1)], [box(0), box(1), box(2)],
                      [box(0), box(1), box(0, y=1)]):
            self.assertFalse(any("jaw_face" in j for j in placements(boxes)))

    # PyVista is optional for the parser tests. Verify both mesh topology and placement
    # when using the same Python environment that generates the VTM overlay.
    @unittest.skipUnless(find_spec("pyvista"), "requires the geometry converter's PyVista")
    def test_jaw_mesh(self):
        from opalx_viz.geometry.elements import OpalXBoxSource
        box = dict(name="J", type="BOX", rotation=np.eye(3).tolist(), position=[2, 3, 4],
                   transverse=dict(semi_x=1.905, semi_y=1.), length=.1)
        for axis, sign in ((0, -1), (0, 1), (1, -1), (1, 1)):
            mesh = OpalXBoxSource(dict(box, jaw_face=(axis, sign)), None, None).execute()
            self.assertEqual(mesh.n_cells, 13)
            self.assertEqual(mesh.n_lines, 12)
            self.assertEqual(mesh.faces.tolist()[0], 4)
            expected = box["position"][axis] + sign * (1.905, 1.)[axis]
            np.testing.assert_allclose(mesh.points[mesh.faces[1:], axis], expected, atol=1e-6)
            edges = mesh.lines.reshape(-1, 3)[:, 1:]
            self.assertEqual(len({tuple(sorted(edge)) for edge in edges}), 12)
            lengths = np.linalg.norm(mesh.points[edges[:, 1]] - mesh.points[edges[:, 0]], axis=1)
            np.testing.assert_allclose(sorted(lengths), np.repeat([.1, 2., 3.81], 4), atol=1e-6)
        solid = OpalXBoxSource(box, None, None).execute()
        self.assertEqual((solid.n_cells, solid.n_lines), (6, 0))

    # A deck camera must set the initial browser mode even on a preset that leaves
    # an interactive camera unchanged when selected again.
    def test_deck_camera_for_beamline(self):
        self.args.preset = "beamline"
        self.args.camera_fit = ["SCENE"]
        cfg = configuration(self.args)
        self.assertTrue(cfg["initial"]["set_camera"])
        self.assertEqual(cfg["initial"]["fits"], ["SCENE"])
        self.assertFalse(cfg["presets"]["beamline"]["set_camera"])

    # All three diagnostics use neon pink and stay distinct from coral material.
    def test_diagnostic_colours(self):
        from opalx_viz.geometry.colors import ETYPE_COLORS
        for kind in ("MONITOR", "PROBE", "MARKER"):
            self.assertEqual(tuple(round(255*c) for c in ETYPE_COLORS[kind]), (255, 66, 208))
            self.assertNotEqual(ETYPE_COLORS[kind], ETYPE_COLORS["BOX"])


@unittest.skipUnless(find_spec("pyvista"), "requires the geometry converter's PyVista")
class TestBeamlineIllustration(unittest.TestCase):
    @staticmethod
    def parts(kind, **overrides):
        from opalx_viz.geometry.illustrated import illustration
        args = SimpleNamespace(no_clamp=False, clamp_scale=1., clamp_threshold=10.)
        element = dict(type=kind, name="A", rotation=np.eye(3), position=[0., 0., 0.],
                       length=6., transverse=dict(semi_x=1., semi_y=.5))
        element.update(overrides)
        return {m.field_data["display_part"][0]: m for m in illustration(element, args, None)}

    # Six short bands sit on the tube itself. The gap and longitudinal rails
    # remain clear, and the constant-field model has only two filled end bands.
    def test_flush_bands(self):
        wave = self.parts("TRAVELINGWAVE")
        x, y, z = wave["face"].points.T
        np.testing.assert_allclose(x*x + (2*y)**2, 1.)
        bands = np.unique(z).reshape(-1, 2)
        self.assertEqual(len(bands), 6)
        np.testing.assert_allclose(bands[:, 1] - bands[:, 0], .21)
        # Each VTK line has two points so distributed clipping needs no fallback.
        segments = wave["outline"].lines.reshape(-1, 3)
        self.assertTrue(np.all(segments[:, 0] == 2))
        limits = wave["outline"].points[segments[:, 1:], 2]
        self.assertEqual(np.count_nonzero(np.ptp(limits, axis=1)), 4)
        ends = self.parts("CONSTANTEFIELDCAVITY")["face"]
        np.testing.assert_allclose(np.unique(ends.points[:, 2]), [0., .93, 5.07, 6.])

    # A three-cell cavity has six annular shoulders, no end caps and four
    # continuous stepped rails. A cyclotron gap instead uses its radial profile.
    def test_rf_cavity(self):
        rf = self.parts("RFCAVITY")
        self.assertEqual(len(np.unique(rf["face"].points[:, 2])), 6)
        segments = rf["outline"].lines.reshape(-1, 3)
        rails = rf["outline"].points[segments[-4*13:, 1:]].reshape(4, 13, 2, 3)
        for rail in rails:
            np.testing.assert_allclose(rail[1:, 0], rail[:-1, 1])
            x, y, _ = np.vstack([rail[:, 0], rail[-1, 1]]).T
            np.testing.assert_allclose(np.hypot(x, 2*y), [.59] + [.59, 1., 1., .59]*3 + [.59])
        gap = self.parts("RFCAVITY", length=0., display=dict(gap_min=1., gap_max=4.))
        self.assertEqual(list(gap), ["outline"])
        np.testing.assert_allclose(gap["outline"].bounds[:2], [1., 4.])

    # The probe is already in laboratory coordinates. Dashes on all four sides
    # leave its centre empty even for a nonzero placement translation.
    def test_diagnostic_geometry(self):
        probe = self.parts("PROBE", position=[3., 0., 0.], design_path=[[1., 0., 2.], [2., 0., 2.]])
        self.assertEqual(list(probe), ["outline"])
        mesh = probe["outline"]
        np.testing.assert_allclose(mesh.bounds, [1., 2., -.5, .5, 2., 2.])
        self.assertGreaterEqual(mesh.n_lines, 16)
        self.assertTrue(all(mesh.get_cell(i).n_points == 2 for i in range(mesh.n_lines)))
        for kind in ("MARKER", "MONITOR"):
            self.assertEqual(list(self.parts(kind)), ["outline"])

    # A mixed magnet has no implied pole count. The pure and curved variants
    # follow the given order, path and placement.
    def test_pole_order(self):
        pure = self.parts("MULTIPOLE", display=dict(pure_order=3))
        edges = pure["outline"].lines.reshape(-1, 3)[:, 1:]
        self.assertEqual(np.count_nonzero(np.ptp(pure["outline"].points[edges, 2], axis=1)), 12)
        mixed = self.parts("MULTIPOLE", multipole_order=3, display=dict(pure_order=0, order_1=1, order_3=1))
        self.assertEqual(list(mixed), ["outline"])
        self.assertEqual(mixed["outline"].field_data["display_shape"][0], "Orders 1, 3")
        curved = self.parts("MULTIPOLET", design_path=[[0., 0., 0.], [0., 0., 2.], [-2., 0., 4.]],
                            display=dict(pure_order=2, rotation=np.pi/2))
        self.assertLess(curved["face"].bounds[2], -2.)

    # Sectors must end on their radial limits and keep the entrance and exit open.
    def test_sector(self):
        spec = dict(r_min=1.9, r_max=4.7, radius=3.3, y_min=-.05, y_max=.05, angle=np.pi/4)
        a = self.parts("CYCLOTRONSECTOR", display=spec)["face"]
        x, _, z = a.points.T
        radii = np.hypot(x + spec["radius"], z)
        np.testing.assert_allclose([radii.min(), radii.max()], [1.9, 4.7])
        for cell in a.regular_faces:
            self.assertGreater(np.ptp(np.arctan2(z[cell], x[cell]+spec["radius"])), .001)

    # A matched box tints just the inward face. Ambiguous blocks, drifts,
    # unknown 3D bend paths and map limits must never obscure the beam.
    def test_open_elements(self):
        jaw = self.parts("BOX", jaw_face=(0, -1))
        self.assertEqual(jaw["face"].n_cells, 1)
        np.testing.assert_allclose(jaw["face"].points[:, 0], -1.)
        for kind in ("BOX", "DRIFT", "RBEND3D"):
            self.assertEqual(list(self.parts(kind)), ["outline"])
        support = self.parts("FIELDMAP", start_z=-1.5)
        np.testing.assert_allclose(support["outline"].bounds[4:], [-1.5, 4.5])


if __name__ == "__main__":
    unittest.main()
