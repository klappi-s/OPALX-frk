"""Schematic accelerating structures. Cell and band counts are visual cues."""
from ..contours import loop


def cavity(draw, element, x, y, length):
    kind = element["type"]
    spec = element.get("display", {})
    if "gap_min" in spec:
        # The single-gap profile is radial in the local x direction and has zero depth.
        a, b = spec["gap_min"], spec["gap_max"]
        draw.line([[a, 0, 0], [b, 0, 0]])
        for edge in (a, b):
            draw.line([[edge, 0, -.02*(b-a)], [edge, 0, .02*(b-a)]])
        draw.label = "Single gap"
    elif length <= 0:
        return
    elif kind == "VARIABLE_RF_CAVITY":
        draw.tube(x, y, 0, length, box=True)
        for z in (0, length):
            wall = min(.04, y/5)
            draw.line(loop(x+wall, y+wall, z, box=True), closed=True)
    elif kind == "RFCAVITY":
        # The same profile defines the raised cells and all four longitudinal lines.
        neck = .59
        profile = [(0., neck)]
        for left, right in ((.08, .28), (.40, .60), (.72, .92)):
            profile.extend([(left, neck), (left, 1.), (right, 1.), (right, neck)])
            for z in (left*length, right*length):
                inner, outer = loop(neck*x, neck*y, z), loop(x, y, z)
                draw.line(inner, closed=True)
                draw.line(outer, closed=True)
                draw.strip(inner, outer, closed=True)
        profile.append((1., neck))
        for z in (0, length):
            draw.line(loop(neck*x, neck*y, z), closed=True)
        for a, b in ((x, 0), (-x, 0), (0, y), (0, -y)):
            draw.line([[r*a, r*b, z*length] for z, r in profile])
    elif kind == "TRAVELINGWAVE":
        draw.tube(x, y, 0, length, fill=False)
        pitch = length / 6
        for j in range(6):
            draw.tube(x, y, (j+.39)*pitch, (j+.60)*pitch, rails=False)
    else:
        first, last = draw.tube(x, y, 0, length, fill=False)
        for end, z in ((first, .155*length), (last, .845*length)):
            inset = loop(x, y, z)
            draw.line(inset, closed=True)
            draw.strip(end, inset, closed=True)
