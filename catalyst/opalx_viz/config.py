"""Resolve deck selections once on rank zero, without importing ParaView or trame."""
import argparse
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
LAYERS = ("particles", "fields", "geometry")
TOOLS = ("diagnostics", "capture", "steering")
# Resolve aliases at lookup time so older decks and presets keep their original view.
STYLE_ALIASES = {
    "fields": {"electric-magnitude": "slice-y-electric-magnitude",
               "slice_x-electric-magnitude": "slice-x-electric-magnitude",
               "slice_y-electric-magnitude": "slice-y-electric-magnitude"},
    "geometry": {"wireframe": "wireframe-by-type"},
}


def read_object(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def check_keys(obj, keys):
    extra = set(obj) - set(keys)
    if extra:
        raise ValueError(f"Unknown settings {sorted(extra)}. Expected {sorted(keys)}")


def positive(value):
    return isinstance(value, (int, float)) and math.isfinite(value) and value > 0


def resource_files(directories, kind):
    """A name may be reused across layers, never within a layer or preset catalogue."""
    origins = {}
    for directory in directories:
        if directory.exists() and not directory.is_dir():
            raise ValueError(f"Expected a directory at {directory}")
        for path in sorted(directory.glob("*.json")):
            name = path.stem
            if name in origins:
                raise ValueError(f"Duplicate {kind} '{name}' in {origins[name]} and {path}")
            origins[name] = path
            yield name, path


def read_style(layer, path):
    style = read_object(path)
    if layer == "particles":
        check_keys(style, ("colour", "array", "size", "representation", "palette"))
        if style.get("representation") not in ("Points", "Gaussian spheres", "Gaussian blur"):
            raise ValueError("Invalid particle representation")
        if not positive(style.get("size", 1)) or isinstance(style.get("size"), bool):
            raise ValueError("Particle size must be positive")
        if "array" in style:
            if style["array"] not in ("E", "B") or "colour" in style:
                raise ValueError("Choose a solid colour or a particle array E or B")
            style.setdefault("palette", "Viridis")
        else:
            style.setdefault("colour", "#ffff00")
            if not re.fullmatch("#[0-9a-fA-F]{6}", style["colour"]):
                raise ValueError("Expected a #rrggbb particle colour")
    elif layer == "fields":
        check_keys(style, ("array", "opacity", "palette", "representation", "axis"))
        mode = style.get("representation", "Slice")
        if mode not in ("Slice", "X and Y slices", "Vector arrows"):
            raise ValueError("Invalid field representation")
        if "axis" in style and (mode != "Slice" or style["axis"] not in ("X", "Y", "Z")):
            raise ValueError("Expected one slice normal X, Y or Z")
        if style.get("array") != "E_self":
            raise ValueError("Expected E_self")
        style.setdefault("palette", "Cool to Warm")
        style.setdefault("opacity", 1.)
    else:
        check_keys(style, ("opacity", "representation", "by_type"))
        if style.get("representation") not in ("Surface", "Wireframe"):
            raise ValueError("Invalid geometry representation")
        if not isinstance(style.setdefault("by_type", True), bool):
            raise ValueError("by_type must be true or false")
        style.setdefault("opacity", .22)
    if "palette" in style and (not isinstance(style["palette"], str) or not style["palette"]):
        raise ValueError("Expected a palette name")
    if isinstance(style.get("opacity"), bool) or not 0 <= style.get("opacity", 1) <= 1:
        raise ValueError("Opacity must be between 0 and 1")
    return style


def load_styles(custom_dir):
    styles = {layer: {} for layer in LAYERS}
    for layer in LAYERS:
        bundled = ROOT / "styles" / layer
        folders = (bundled, custom_dir / "styles" / layer)
        for name, path in resource_files(folders, f"{layer} style"):
            if name == "OFF" or (path.parent != bundled and name in STYLE_ALIASES.get(layer, {})):
                raise ValueError(f"Reserved {layer} style name '{name}' in {path}")
            try:
                styles[layer][name] = read_style(layer, path)
            except (TypeError, ValueError) as error:
                raise ValueError(f"{path}: {error}") from error
    return styles


def camera(settings):
    check_keys(settings, ("fit", "angle", "zoom", "layout"))
    def array(key, default):
        value = settings.get(key, default)
        return value if isinstance(value, list) else [value]
    fits = ["AUTO" if fit == "STYLE" else fit for fit in array("fit", "AUTO")]
    zooms = array("zoom", 1.)
    angles = array("angle", [37., 12.])
    count = len(fits)
    if not count or any(x not in ("AUTO", "BEAM", "SCENE") for x in fits):
        raise ValueError("CAMERA_FIT expects AUTO, BEAM or SCENE")
    rows = settings.get("layout", [count])
    if not isinstance(rows, list) or not rows or any(type(n) is not int or n < 1 for n in rows):
        raise ValueError("LAYOUT expects a list of positive integer panel counts")
    if sum(rows) != count:
        raise ValueError(f"LAYOUT specifies {sum(rows)} panels but CAMERA_FIT has {count} entries")
    if len(zooms) not in (1, count) or not all(map(positive, zooms)):
        raise ValueError("ZOOM requires one positive value or one per panel")
    if (len(angles) not in (2, 2 * count) or not all(map(math.isfinite, angles))
            or any(abs(el) > 90 for el in angles[1::2])):
        raise ValueError("CAMERA_ANGLE requires azimuth/elevation pairs with elevation between -90 and 90")
    pairs = list(zip(angles[::2], angles[1::2]))
    return dict(fits=fits, layout=rows, zooms=zooms * count if len(zooms) == 1 else zooms,
                angles=pairs * count if len(pairs) == 1 else pairs)


def resolve(scene, styles, defaults):
    check_keys(scene, (*LAYERS, "camera", "legend", "time", "passage", "hidden_types", "min_span"))
    result = {}
    for layer in LAYERS:
        name = scene.get(layer, "OFF")
        if name != "OFF":
            name = STYLE_ALIASES.get(layer, {}).get(name, name)
            if name not in styles[layer]:
                raise ValueError(f"Unknown {layer} style {name}")
            result[layer] = styles[layer][name]
    if not any(k in result for k in LAYERS):
        raise ValueError("Select at least one visible layer")
    for key in ("legend", "time"):
        if not isinstance(scene.get(key, False), bool):
            raise ValueError(f"{key} must be true or false")
        result[key] = scene.get(key, False)
    if scene.get("passage", "Surface") not in ("Surface", "Wireframe", "Hidden"):
        raise ValueError("Invalid passage style")
    if not isinstance(scene.get("hidden_types", []), list) or not all(isinstance(t, str) for t in scene.get("hidden_types", [])):
        raise ValueError("hidden_types must be a list of element types")
    if "min_span" in scene and not positive(scene["min_span"]):
        raise ValueError("min_span must be positive")
    result.update({key: scene[key] for key in ("passage", "hidden_types", "min_span") if key in scene})
    result.update(camera({**defaults, **scene.get("camera", {})}))
    if "BEAM" in result["fits"] and "particles" not in result:
        raise ValueError("CAMERA_FIT=BEAM requires a visible particle layer")
    result["set_camera"] = bool(scene.get("camera"))
    return result


def output_options(options):
    result, view, resolution = {}, {}, []
    for token in options:
        key, value = token.split("=", 1)
        if key in ("fit", "angle", "zoom"):
            view.setdefault(key, []).append(value if key == "fit" else float(value))
        elif key == "layout":
            count = float(value)
            if not count.is_integer():
                raise ValueError("LAYOUT requires integer panel counts")
            view.setdefault(key, []).append(int(count))
        elif key == "resolution":
            resolution.append(float(value))
        else:
            result[key] = value
    if resolution and (len(resolution) != 2 or any(not x.is_integer() or not 1 <= x <= 16384 for x in resolution)):
        raise ValueError("RESOLUTION expects two positive integer dimensions up to 16384")
    return result, view, list(map(int, resolution))


def unavailable(scene, layers, colours, fields):
    if "particles" in scene:
        if "particles" not in layers:
            return "No particles in this bunch"
        array = scene["particles"].get("array")
        if array and array not in colours:
            return f"No particle array {array}"
    if "fields" in scene and scene["fields"]["array"] not in fields:
        return "No self-field in this bunch"
    if "geometry" in scene and "overlay" not in layers:
        return "No beamline geometry"
    if scene.get("set_camera"):
        fits = scene["fits"]
        if len(fits) > 1 and (fits not in (["AUTO", "SCENE"], ["BEAM", "SCENE"])
                              or scene["layout"] != [2] or "fields" in scene
                              or "geometry" not in scene or "particles" not in scene):
            return "Browser split view requires Beam then Beamline side by side, without a field layer"
    return ""


def configuration(args):
    directory = getattr(args, "custom_viz_dir", None)
    custom_dir = args.deck / (directory if directory is not None else "custom_viz")
    if (directory is not None or custom_dir.exists()) and not custom_dir.is_dir():
        raise ValueError(f"CUSTOM_VIZ_DIR is not a directory: {custom_dir}")
    styles = load_styles(custom_dir)
    defaults = {}
    if args.camera_fit:
        defaults["fit"] = args.camera_fit
    if args.camera_angle:
        defaults["angle"] = [float(a) for pair in args.camera_angle for a in pair.split(",")]
    if args.zoom:
        defaults["zoom"] = args.zoom
    raw, catalogue = {}, {}
    preset_dirs = [ROOT / "presets", custom_dir / "presets"]
    if directory is None:
        preset_dirs.append(args.deck / "presets")  # Existing decks before CUSTOM_VIZ_DIR.
    for name, path in resource_files(preset_dirs, "visual preset"):
        if name.lower() == "custom":
            raise ValueError(f"Custom is reserved for manual edits in the browser: {path}")
        try:
            raw[name] = read_object(path)
            spec = resolve(raw[name], styles, {})
            # A global opt-out also applies when selecting a different preset in trame.
            if args.geometry is False:
                spec.pop("geometry", None)
                if not any(layer in spec for layer in LAYERS):
                    continue
            catalogue[name] = spec
        except (TypeError, ValueError) as error:
            raise ValueError(f"{path}: {error}") from error

    def preset(name):
        if name not in raw:
            raise ValueError(f"Unknown VISUAL_PRESET {name}")
        if name == "default":
            # The deck can override the shared starting camera for all default views.
            return {**raw[name], "camera": {**raw[name].get("camera", {}), **defaults}}
        return raw[name]

    def selected(scene):
        if args.geometry is False:
            scene = {**scene, "geometry": "OFF"}
        return resolve(scene, styles, defaults)

    initial_name = args.preset or "default"
    global_scene = preset(initial_name)
    if not args.preset and args.pipeline in ("field-slice", "particles-and-field-slice"):
        # Keep the explicit field pipelines available without requiring a named preset.
        initial_name = "Custom"
        global_scene = {**global_scene, "fields": "slice-y-electric-magnitude", "legend": True}
        if args.pipeline == "field-slice":
            global_scene["particles"] = "OFF"
            if not args.geometry:
                global_scene["geometry"] = "OFF"
    active = selected(global_scene)
    # The initial deck may request a camera even when its visual preset leaves
    # the viewpoint unchanged on later selections in the browser.
    if defaults:
        active["set_camera"] = True
    images = []
    for name, interval, *options in args.output:
        try:
            local, view, size = output_options(options)
            key = local.pop("preset", None)
            explicit_layers = any(value != "OFF" for value in local.values())
            base = preset(key) if key else ({} if explicit_layers else global_scene)
            settings = {**base, **local, "camera": {**base.get("camera", {}), **view}}
            spec = selected(settings)
            if size and (size[0] < max(spec["layout"]) or size[1] < len(spec["layout"])):
                raise ValueError("RESOLUTION must leave at least one pixel per panel in LAYOUT")
            images.append(dict(name=name, interval=int(interval), resolution=size, scene=spec))
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error
    if args.png and not images:
        images.append(dict(name="", interval=args.interval, resolution=[], scene=active))
    required = [item["scene"] for item in images]
    if args.live:
        required.append(active)
    for i, scene in enumerate(required):
        target = images[i]["name"] or "PNG" if i < len(images) else "Live"
        if "fields" in scene and not args.mesh:
            raise ValueError(f"{target} requires E_self from Cartesian PIC3D")
    geometry = args.geometry if args.geometry is not None else any("geometry" in scene for scene in required)
    features = {}
    if args.trame:
        for path in sorted((ROOT / "trame/features").glob("*.json")):
            features[path.stem] = read_object(path)["features"]
        if args.features not in features:
            custom = read_object(args.deck / args.features)
            check_keys(custom, ("features",))
            features[args.features] = custom["features"]
        for name, selected in features.items():
            if not isinstance(selected, list) or not set(selected) <= set(TOOLS):
                raise ValueError(f"Invalid features in {name}, choose from {TOOLS}")
        if args.live and len(active["fits"]) > 2:
            raise ValueError("The trame viewer supports at most two camera panels")
        if args.live and active["set_camera"]:
            reason = unavailable(active, ["particles", "overlay"] if geometry else ["particles"],
                                 ["Solid", "B", "E"], ["E_self"] if args.mesh else [])
            if reason:
                raise ValueError(f"Cannot start trame with {initial_name}: {reason}")
    return dict(pipeline=args.pipeline, initial=active, visual_preset=initial_name, geometry=geometry,
                presets=catalogue, features=features, level=args.features, images=images,
                mesh=any("fields" in scene for scene in required))


def main():
    parser = argparse.ArgumentParser()
    for key in ("deck", "destination"):
        parser.add_argument("--" + key, type=Path, required=True)
    for key in ("pipeline", "features", "preset"):
        parser.add_argument("--" + key)
    for key in ("live", "png", "trame", "mesh"):
        parser.add_argument("--" + key, action="store_true")
    parser.add_argument("--custom-viz-dir", type=Path)
    parser.add_argument("--geometry", action=argparse.BooleanOptionalAction)
    parser.add_argument("--interval", type=int, required=True)
    parser.add_argument("--camera-angle", action="append")
    parser.add_argument("--camera-fit", nargs="+")
    parser.add_argument("--zoom", nargs="+", type=float)
    parser.add_argument("--output", nargs="+", action="append", default=[])
    args = parser.parse_args()
    try:
        cfg = configuration(args)
        args.destination.write_text(json.dumps(cfg, indent=2, allow_nan=False) + "\n")
        flags = f"{int(cfg['mesh'])} {int(cfg['geometry'])}\n"
        args.destination.with_name("scene-requirements").write_text(flags)
    except (OSError, TypeError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
