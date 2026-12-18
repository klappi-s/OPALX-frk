"""Optional display dimensions and groups of maps representing a single physical body."""
from collections import Counter, defaultdict
from itertools import combinations
import json
import math

import numpy as np


def bend_body(main, incoming, outgoing, half_width, half_height):
    centre = np.asarray(main["position"])
    headings = []
    distances = []
    for monitor in (incoming, outgoing):
        forward = np.asarray(monitor["rotation"])[:, 2]
        angle = math.atan2(forward[0], forward[2])
        normal = np.array([math.cos(angle), 0, -math.sin(angle)])
        headings.append(angle)
        distances.append((centre - monitor["position"]) @ normal)

    # The map origin is the arc midpoint. Its signed distance from either
    # tangent is R * (1 - cos(turn/2)). The sign preserves the reverse bend.
    turn = math.remainder(headings[1] - headings[0], 2 * math.pi)
    if abs(turn) < 1e-6 or abs(distances[1] - distances[0]) > 1e-4:
        raise ValueError(f'{main["name"]} and its two monitors do not define a symmetric sector')
    radius = np.mean(distances) / (2 * math.sin(turn / 4) ** 2)
    if radius * turn <= 0:
        raise ValueError(f'{main["name"]} has inconsistent bend direction')
    middle = headings[0] + turn / 2
    angles = np.linspace(headings[0], headings[0] + turn, 65)
    path = np.column_stack((radius * (math.cos(middle) - np.cos(angles)),
                            np.zeros_like(angles), radius * (np.sin(angles) - math.sin(middle))))
    return dict(main, type="SBEND",
                rotation=np.eye(3).tolist(), design_path=path.tolist(), length=radius * turn,
                transverse=dict(kind="rectangular", semi_x=half_width, semi_y=half_height))


def body(group, sources, lookup):
    main = sources[0]
    dimensions = lookup(group["dimensions"])
    transverse = dimensions["transverse"]
    radius = transverse["semi_x"]
    kind = group["type"]
    if kind == "SOLENOID":
        outer = radius + group["wall"]
        result = dict(dimensions, type=kind, inner_scale=radius / outer,
                      transverse=dict(kind="elliptical", semi_x=outer, semi_y=outer))
    elif kind == "SBEND":
        if any(not np.allclose(s["position"], main["position"], rtol=0, atol=1e-6) for s in sources):
            raise ValueError("Grouped bend maps must have the same origin")
        before, after = map(lookup, group["tangents"])
        result = bend_body(main, before, after, radius, group["half_height"])
    elif kind == "MULTIPOLE":
        length = dimensions["length"]
        entrance = np.asarray(main["position"]) - .5 * length * np.asarray(main["rotation"])[:, 2]
        result = dict(main, type=kind, multipole_order=group["order"], length=length,
                      position=entrance.tolist(), transverse=transverse, pole_depth=group.get("pole_depth"),
                      display={"pure_order": group["order"]})
    else:
        raise ValueError(f"Unknown display body {kind}")
    result.update(name=group.get("name", main["name"]), placement_id=main["placement_id"],
                  source_ids=[s["placement_id"] for s in sources])
    return result


def jaw_faces(elements):
    """Find opposing BOX faces only when both placements have a unique partner."""
    boxes = [e for e in elements if e["type"] == "BOX" and e.get("position") is not None
             and e.get("rotation") is not None]
    matches = defaultdict(list)
    for first, second in combinations(boxes, 2):
        if first["length"] != second["length"] or first["transverse"] != second["transverse"]:
            continue
        rotation = np.asarray(first["rotation"])
        if not np.allclose(rotation, second["rotation"], atol=1e-8, rtol=0):
            continue
        # In the jaw frame the entrance centres must differ along just one transverse axis.
        delta = rotation.T @ (np.asarray(second["position"]) - first["position"])
        axis = int(np.argmax(np.abs(delta[:2])))
        half = first["transverse"][("semi_x", "semi_y")[axis]]
        if abs(delta[2]) > 1e-6 or abs(delta[1 - axis]) > 1e-6 or abs(delta[axis]) <= 2 * half:
            continue
        sign = 1 if delta[axis] > 0 else -1
        a, b = first["placement_id"], second["placement_id"]
        matches[a].append((b, axis, sign))
        matches[b].append((a, axis, -sign))

    faces = {}
    for key, candidates in matches.items():
        if len(candidates) == 1:
            partner, axis, sign = candidates[0]
            if len(matches[partner]) == 1:
                faces[key] = (axis, sign)
    return faces


def placements(elements, hints=None):
    """Allow unindexed names only for unique placements. Preserve source order."""
    counts = Counter()
    by_id = {}
    for element in elements:
        name = element["name"]
        counts[name] += 1
        key = element.setdefault("placement_id", f"{name}[{counts[name]}]")
        if key in by_id:
            raise ValueError(f"Duplicate placement {key}")
        by_id[key] = element
    config = json.loads(hints.read_text()) if hints is not None else {}
    style = config.get("box_style", "face-and-outline")
    if style not in ("face-and-outline", "solid"):
        raise ValueError("box_style must be 'face-and-outline' or 'solid'")
    faces = jaw_faces(elements) if style == "face-and-outline" else {}
    if not faces and not config:
        return elements
    by_name = {e["name"]: e for e in elements if counts[e["name"]] == 1}

    def lookup(name):
        if name in by_id:
            return by_id[name]
        if name not in by_name:
            raise ValueError(f"Unknown or ambiguous placement {name}. Use a placement_id.")
        return by_name[name]

    replacements = {}
    for group in config.get("groups", []):
        sources = list(map(lookup, group["sources"]))
        for source in sources:
            key = source["placement_id"]
            if key in replacements:
                raise ValueError(f"Multiple groups use {key}")
            replacements[key] = None
        replacements[sources[0]["placement_id"]] = body(group, sources, lookup)
    walls = config.get("walls", {})
    result = []
    for key, element in by_id.items():
        item = replacements.get(key, element)
        if item is not None:
            if item["type"] == "BOX" and style == "solid":
                item = dict(item, solid=True)
            if key in faces and item["type"] == "BOX":
                item = dict(item, jaw_face=faces[key])
            if item["type"] in walls:
                item = dict(item, wall_thickness=walls[item["type"]])
            result.append(item)
    return result
