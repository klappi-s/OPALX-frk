"""Build the default Catalyst illustration in local coordinates, then place it once."""
import numpy as np

from .contours import Contours, loop
from .elements.accelerators import cavity
from .elements.instruments import aperture, jaw, laser, probe, station
from .elements.poles import channel, ffa, focusing, multipole, sector, solenoid, vertical_ffa
from .shapes import beam_tube_semis, effective_transverse, place


def illustration(element, args, reference):
    kind = element["type"]
    length = element.get("length", 0.)
    spec = element.get("display", {})
    path = element.get("design_path", [])
    (x, y), clamped = effective_transverse(element, args, reference)
    if not args.no_clamp:
        # Respect the bounded axis of a partly specified aperture.
        tx, ty = beam_tube_semis(args, reference)
        if clamped:
            raw = element.get("transverse") or {}
            def bounded(key, fallback):
                value = raw.get(key, 0)
                return value if 0 < value < args.clamp_threshold else min(fallback, .1)
            x, y = bounded("semi_x", tx), bounded("semi_y", ty)
        elif kind in ("DRIFT", "COLLIMATOR") and "wall_thickness" not in element:
            clamped = x > tx or y > ty
            x, y = min(x, tx), min(y, ty)
    if min(x, y) <= 0:
        x, y = beam_tube_semis(args, reference)
        clamped = True
    draw = Contours()
    if kind in ("RFCAVITY", "TRAVELINGWAVE", "CONSTANTEFIELDCAVITY", "VARIABLE_RF_CAVITY"):
        cavity(draw, element, x, y, length)
    elif kind == "PROBE" and len(path) == 2:
        probe(draw, path)
    elif kind in ("MONITOR", "MARKER", "PROBE"):
        station(draw, kind, x, y)
    elif kind == "LASER":
        laser(draw, element, min(x, y))
    elif kind == "SCALINGFFAMAGNET":
        ffa(draw, element)
    elif kind == "CYCLOTRONSECTOR" and "r_min" in spec:
        sector(draw, spec)
    elif kind == "VERTICALFFAMAGNET" and "width" in spec:
        vertical_ffa(draw, spec, length)
    elif kind in ("SBEND", "RBEND", "RBEND3D") and len(path) >= 2:
        if kind != "RBEND3D":
            channel(draw, path, x, y, rectangular=kind == "RBEND")
        draw.line(path, dashes=13)
    elif kind == "RBEND3D":
        station(draw, "MARKER", x, y)
        draw.label = "Location only, no 3D path"
    elif kind == "BOX":
        jaw(draw, element, x, y, length)
    elif kind == "CONSTANTFOCUSING":
        focusing(draw, spec.get("radius") or min(x, y), length)
    elif length <= 0:
        station(draw, "MARKER", x, y)
        draw.label = "Location only"
    elif kind in ("QUADRUPOLE", "MULTIPOLE", "MULTIPOLET"):
        multipole(draw, element, x, y, length)
    elif kind == "SOLENOID":
        solenoid(draw, x, y, length)
    elif kind in ("COLLIMATOR", "DRIFT"):
        box = (element.get('transverse') or {}).get('kind') == 'rectangular'
        aperture(draw, element, x, y, length, box)
    else:
        z = element.get("start_z", 0.)
        draw.label = "Field support" if kind == "FIELDMAP" else "Schematic envelope"
        draw.tube(x, y, z, z+length, box=True, fill=False, dashed=True)
        for fraction in (.25, .5, .75):
            draw.line(loop(x, y, z+fraction*length, True), closed=True, dashes=16)
    if not draw.paths:
        station(draw, "MARKER", x, y)
        draw.label = "Location only, missing dimensions"
    for role, mesh in draw.parts():
        if kind == "MULTIPOLET":
            # Invert MultipoleTBase::rotateFrame in reverse order.
            mesh.rotate_y(-np.degrees(spec.get("entrance", 0.)), inplace=True)
            mesh.rotate_z(np.degrees(spec.get("rotation", 0.)), inplace=True)
        if kind != "PROBE" or len(path) != 2:
            place(mesh, element)
        mesh.field_data["display_part"] = [role]
        mesh.field_data["element_type"] = [kind]
        mesh.field_data["element_name"] = [element["name"]]
        mesh.field_data["clamped"] = [np.uint8(clamped)]
        if draw.label:
            mesh.field_data["display_shape"] = [draw.label]
        yield mesh
