"""Provision the build and install trees. This module never runs during tracking."""
import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from opalx_viz.live.launcher import paraview_environment, paraview_executable
from opalx_viz.trame.dependencies import target


def run(command, env=None):
    result = subprocess.run(command, text=True, check=True, stdout=subprocess.PIPE, env=env)
    if not result.stdout.strip():
        raise RuntimeError(f"{command[0]} did not report its Python version.")
    return json.loads(result.stdout.strip().splitlines()[-1])


def geometry_versions():
    try:
        import numpy, pyvista, vtk
        from opalx_viz.geometry import converter
    except Exception as error:
        sys.exit(f"Check OPALX_VIZ_PYTHON. Geometry imports failed with {sys.executable}: {error}")
    return dict(target(), numpy=numpy.__version__, pyvista=pyvista.__version__, vtk=vtk.__version__)


def geometry(python):
    print(f"Checking OPALX geometry with {python}", flush=True)
    if not Path(python).is_absolute() or not os.access(python, os.X_OK):
        raise RuntimeError(f"Check OPALX_VIZ_PYTHON. Expected an executable at {python}")
    return run([python, "-I", "-B", __file__, "geometry-versions"])


def paraview(args, packages=None):
    executable = args.pvpython or paraview_executable("pvpython")
    print(f"Checking OPALX Trame with {executable}", flush=True)
    command = [executable, "--no-mpi", "--disable-registry", ROOT / "opalx_viz/trame/dependencies.py"]
    command.extend(["check", packages] if packages else ["target"])
    return run(command, paraview_environment(executable))


def check_target(kind, info):
    version = tuple(map(int, info["python"].split(".")[:2]))
    minimum = 12 if kind == "geometry" else 11
    if (not (3, minimum) <= version <= (3, 14) or not info["abi"].startswith(f"cpython-3{version[1]}-")
            or info["platform"] not in ("linux-x86_64", "linux-aarch64")
            or info["platform"] != sysconfig.get_platform()):
        alternative = "set OPALX_VIZ_PYTHON" if kind == "geometry" else "use site Trame with OPALX_INSTALL_TRAME=OFF"
        raise RuntimeError(f"No managed {kind} wheels for {info}. Use native Linux CPython "
                           f"3.{minimum}–3.14 on x86_64 or aarch64, or {alternative}.")


def configure(args):
    if args.python:
        geometry(args.python)
    else:
        check_target("geometry", target())
    if args.trame:
        check_target("trame", paraview(args))
    if args.trame or not args.python:
        try:
            import ensurepip
            import venv
        except ImportError as error:
            raise RuntimeError(f"{sys.executable} needs venv and ensurepip for managed packages. {error}") from error
        if args.wheelhouse and not Path(args.wheelhouse).is_dir():
            raise RuntimeError(f"OPALX_VIZ_WHEELHOUSE is not a directory: {args.wheelhouse}")


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def write_json(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as stream:
        json.dump(data, stream, sort_keys=True, indent=2)
        stream.write("\n")
    temp = Path(stream.name)
    temp.chmod(0o644)
    temp.replace(path)


def prepare_wheels(args, cache, command, requirements):
    wheels = cache / "wheels"
    # Check a requested offline source even when a previous build populated the cache.
    if not args.install and (args.wheelhouse or not wheels.exists()):
        source = ["--no-index", "--find-links", args.wheelhouse] if args.wheelhouse else []
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            staged = Path(temp) / "wheels"
            subprocess.run(command + ["download", "--dest", staged, *source, *requirements], check=True)
            if not wheels.exists():
                staged.rename(wheels)
            else:
                for wheel in staged.glob("*.whl"):
                    wheel.replace(wheels / wheel.name)
    return wheels


def provision(args, kind):
    if kind == "geometry" and args.python:
        return dict(geometry(args.python), path=args.python, managed=False)

    info = target() if kind == "geometry" else paraview(args)
    check_target(kind, info)
    lock = ROOT / "requirements" / (kind + ".txt")
    info["requirements_sha256"] = digest(lock)
    signature = json.dumps([info, sys.executable], sort_keys=True)
    key = hashlib.sha256(signature.encode()).hexdigest()[:16]
    cache = args.cache / kind / key
    pip = cache / "installer/bin/python"
    if not args.install:
        import venv
        if not pip.exists():
            venv.EnvBuilder(with_pip=True, symlinks=True).create(pip.parents[1])
    if not pip.exists():
        raise RuntimeError(f"Missing {kind} installer. Build the opalx_viz_python target first.")

    requirements = ["--require-hashes", "--only-binary=:all:", "-r", lock]
    if kind == "trame":
        # pip runs under the host Python. Resolve extension wheels for pvpython instead.
        version = ".".join(info["python"].split(".")[:2])
        requirements += ["--python-version", version, "--abi", "cp" + version.replace(".", ""),
                         "--implementation", "cp", "--no-deps"]
    command = [pip, "-I", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir", "-q"]
    wheels = prepare_wheels(args, cache, command, requirements)

    # A prefix change requires a fresh venv even if an old tree was copied here.
    info["wheels"] = {p.name: digest(p) for p in sorted(wheels.glob("*.whl"))}
    hashes = lock.read_text()
    if not info["wheels"] or any(h not in hashes for h in info["wheels"].values()):
        raise RuntimeError(f"Missing or untrusted {kind} wheels in {wheels}. Rebuild opalx_viz_python.")
    if kind == "geometry":
        parent = args.lib / "python"
        key += "-" + hashlib.sha256(str(parent).encode()).hexdigest()[:8]
    else:
        parent = args.lib / "trame" / info["abi"] / info["platform"]
    if args.install:
        built = json.loads((args.cache / (kind + ".json")).read_text())
        if info["wheels"] != built.get("wheels"):
            raise RuntimeError(f"Cached {kind} wheels differ from the build. Rebuild opalx_viz_python.")

    # Allocate a new, final path for every upgrade. Ignore interrupted attempts.
    marker = ".opalx-verified.json"
    location = next((d for d in parent.glob(key + "*") if (d / marker).is_file()
                     and json.loads((d / marker).read_text())["wheels"] == info["wheels"]), None)
    fresh = location is None
    if fresh:
        parent.mkdir(parents=True, exist_ok=True)
        location = Path(tempfile.mkdtemp(dir=parent, prefix=key + "-"))
        location.chmod(0o755)
    path = location / "venv/bin/python3" if kind == "geometry" else location
    try:
        if fresh:
            install = ["install", "--no-index", "--find-links", wheels, "--no-compile", *requirements]
            if kind == "geometry":
                import venv
                venv.EnvBuilder(symlinks=True).create(location / "venv")
                command += ["--python", path]
            else:
                install += ["--target", path]
            subprocess.run(command + install, check=True)
        if kind == "geometry":
            info.update(geometry(path))
        else:
            paraview(args, path)
        if fresh:
            write_json(location / marker, info)
    except Exception:
        if fresh:
            shutil.rmtree(location)
        raise
    return dict(info, path=os.path.relpath(path, args.resources), managed=True)


def publish(resources, records):
    resources.mkdir(parents=True, exist_ok=True)
    # C++ can read the interpreter link without bringing in a JSON parser. Keep
    # the venv's own bin/python3 symlink intact so Python finds pyvenv.cfg.
    link = resources / f".python-{os.getpid()}"
    link.symlink_to(records["geometry"]["path"])
    write_json(resources / "python-dependencies.json", records)
    link.replace(resources / "python")


def main():
    if sys.argv[1:] == ["geometry-versions"]:
        from opalx_viz.geometry import prefer_vtk_libraries
        prefer_vtk_libraries()
        print(json.dumps(geometry_versions()))
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=("check", "geometry", "trame", "publish", "install"))
    parser.add_argument("--python")
    parser.add_argument("--pvpython")
    parser.add_argument("--trame", action="store_true")
    parser.add_argument("--wheelhouse")
    for name in ("cache", "lib", "resources"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    args.install = args.step == "install"
    for name in ("PYTHONHOME", "PYTHONPATH", "LD_PRELOAD", "OPALX_TRAME_VIEW"):
        os.environ.pop(name, None)
    os.environ.update(PIP_CONFIG_FILE=os.devnull, PYTHONDONTWRITEBYTECODE="1")
    if args.step == "check":
        configure(args)
        return
    kinds = ["geometry", "trame"] if args.trame else ["geometry"]
    if args.step in kinds:
        args.cache.mkdir(parents=True, exist_ok=True)
        write_json(args.cache / (args.step + ".json"), provision(args, args.step))
    elif args.install:
        publish(args.resources, {name: provision(args, name) for name in kinds})
    else:
        publish(args.resources, {name: json.loads((args.cache / (name + ".json")).read_text()) for name in kinds})


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"OPALX visualization setup failed with {error.cmd[0]}. See the diagnostic above.")
    except (OSError, ValueError, ImportError, RuntimeError) as error:
        sys.exit(f"OPALX visualization setup failed. {error}")
