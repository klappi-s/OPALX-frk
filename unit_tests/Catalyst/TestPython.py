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
from opalx_viz.trame.dependencies import bundle, target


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

    # Reject incompatible wheels before launching pip for a different CPU architecture.
    def test_foreign_architecture(self):
        with self.assertRaisesRegex(RuntimeError, "OPALX_VIZ_PYTHON"):
            setup.check_target("geometry", dict(target(), platform="foreign"))


if __name__ == "__main__":
    unittest.main()
