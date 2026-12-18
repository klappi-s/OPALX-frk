"""Check the Catalyst build tree, interpreter isolation and Trame compatibility without MPI or a display."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

resources = Path(sys.argv.pop(1))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "catalyst"))
import python_setup as setup
from opalx_viz.geometry import prefer_vtk_libraries
from opalx_viz.trame.dependencies import bundle, load_numpy, target


class TestPython(unittest.TestCase):
    # The executable link and manifest must select the same interpreter, including venv/bin.
    def test_geometry(self):
        record = json.loads((resources / "python-dependencies.json").read_text())["geometry"]
        self.assertEqual(os.readlink(resources / "python"), record["path"])
        self.assertEqual(Path(record["path"]).is_absolute(), not record["managed"])
        with patch.dict(os.environ, PYTHONHOME="/missing", PYTHONPATH="/missing"):
            versions = setup.geometry(resources / record["path"])
        for key, value in versions.items():
            self.assertEqual(record[key], value)

    # A conflicting ParaView path must come after the wheel. Preserve other paths, venv and flags,
    # and do not restart again when the correct VTK directory already has priority.
    @unittest.skipUnless(sys.platform == "linux", "Linux library lookup")
    def test_geometry_library_order(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, LD_LIBRARY_PATH="/pv/lib:/mpi/lib"):
            modules = Path(folder) / "vtkmodules"
            modules.mkdir()
            (modules / "__init__.py").touch()
            with patch.object(sys, "path", [folder, *sys.path]), patch("os.execve") as restart:
                prefer_vtk_libraries()
                restart.assert_not_called()
                (modules / "libvtkCommonCore.so").touch()
                prefer_vtk_libraries()
                restart.assert_called_once()
                executable, args, env = restart.call_args.args
                self.assertEqual(executable, sys.executable)
                self.assertEqual(args, [sys.executable, *sys.orig_argv[1:]])
                self.assertEqual(env["LD_LIBRARY_PATH"], f"{modules}:/pv/lib:/mpi/lib")
                self.assertEqual(os.environ["LD_LIBRARY_PATH"], "/pv/lib:/mpi/lib")
                with patch.dict(os.environ, env):
                    prefer_vtk_libraries()
                restart.assert_called_once()

    # A failed import from an explicitly configured interpreter must stop setup before publication.
    def test_missing_interpreter(self):
        with self.assertRaisesRegex(RuntimeError, "OPALX_VIZ_PYTHON"):
            setup.geometry(resources / "missing-interpreter")

    # Moving the resources must preserve relative Trame lookup, while an ABI mismatch must fail.
    def test_bundle(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaisesRegex(RuntimeError, "OPALX_INSTALL_TRAME"):
                bundle(root)
            data = {"geometry": {"path": sys.executable}, "trame": dict(target(), path="../packages")}
            setup.publish(root, data)
            self.assertEqual(Path(bundle(root)), root.parent / "packages")
            for key in ("platform", "abi"):
                with self.subTest(key=key), patch.dict(data["trame"], {key: "incompatible"}):
                    setup.publish(root, data)
                    with self.assertRaisesRegex(RuntimeError, "incompatible"):
                        bundle(root)

    # Even when the local ParaView already provides NumPy, the managed bundle must work without it.
    def test_trame_includes_numpy(self):
        record = json.loads((resources / "python-dependencies.json").read_text()).get("trame")
        if not record:
            self.skipTest("Requires OPALX_INSTALL_TRAME")
        packages = resources / record["path"]
        self.assertTrue((packages / "numpy/__init__.py").is_file())

    # Keep site NumPy when available. Otherwise load only NumPy from the fallback and restore sys.path.
    def test_numpy_lookup(self):
        with TemporaryDirectory() as folder:
            for name in ("site", "fallback"):
                directory = Path(folder) / name
                directory.mkdir()
                (directory / "numpy.py").write_text(f"source = {name!r}")
            for expected in ("site", "fallback"):
                paths = [str(Path(folder) / "site")] if expected == "site" else []
                with self.subTest(expected=expected), patch.dict(sys.modules), patch.object(sys, "path", paths.copy()):
                    sys.modules.pop("numpy", None)
                    self.assertEqual(load_numpy([Path(folder) / "fallback"]).source, expected)
                    self.assertEqual(sys.path, paths)

    # Reject incompatible wheels before launching pip for a different CPU architecture.
    def test_foreign_architecture(self):
        with self.assertRaisesRegex(RuntimeError, "OPALX_VIZ_PYTHON"):
            setup.check_target("geometry", dict(target(), platform="foreign"))


if __name__ == "__main__":
    unittest.main()
