"""Open apertures, measuring planes and schematic laser direction."""
import numpy as np
from ..contours import loop


def probe(draw, path):
    # The endpoints are already in the laboratory frame. A probe is unbounded in y.
    a, b = np.asarray(path)
    height = np.array([0., .5, 0.])
    corners = np.array([a-height, b-height, b+height, a+height])
    for start, stop in zip(corners, np.roll(corners, -1, axis=0)):
        count = int(np.clip(round(np.linalg.norm(stop-start)/.22), 4, 24))
        draw.line([start, stop], dashes=count)


def station(draw, kind, x, y):
    marker = kind == "MARKER"
    if marker:
        draw.line([[0,1.28*y,0],[0,1.7*y,0],[.53*x,1.5*y,0],[0,1.34*y,0]])
    else:
        draw.line(loop(x,y,0), closed=True)
    for a,b in ((x,0), (-x,0), (0,y), (0,-y)):
        draw.line([[f*a, f*b, 0] for f in ((.78,1.18) if marker else (1.,1.22))])


def aperture(draw, element, x, y, length, box):
    wall = element.get('wall_thickness')
    if wall is not None and wall <= 0:
        raise ValueError("Pipe wall thickness must be positive")
    collimator = element['type'] == "COLLIMATOR"
    first, last = draw.tube(x, y, 0., length, box=box, fill=collimator)
    if collimator or wall:
        for z, inner in ((0,first), (length,last)):
            outer = loop(x+(wall or .18*x), y+(wall or .18*y), z, box)
            draw.line(outer, closed=True)
            if collimator:
                draw.strip(inner, outer, closed=True)


def jaw(draw, element, x, y, length):
    first, last = draw.tube(x, y, 0, length, box=True, fill=element.get("solid", False))
    if "jaw_face" in element:
        axis, sign = element["jaw_face"]
        idx = np.flatnonzero(first[:, axis]*sign > 0)
        draw.strip(first[idx], last[idx])


def laser(draw, element, size):
    spec = element.get("display", {})
    if "lab_dx" not in spec:
        station(draw, "MARKER", size, size)
        draw.label = "Direction unavailable"
        return
    direction = np.array([spec["lab_dx"], spec["lab_dy"], spec["lab_dz"]])
    direction = np.asarray(element["rotation"]).T @ direction
    if not np.linalg.norm(direction):
        return
    direction /= np.linalg.norm(direction)
    u = np.cross(direction, np.eye(3)[np.argmin(abs(direction))])
    u /= np.linalg.norm(u)
    v = np.cross(direction, u)
    # Only the waist is measured. The extent and divergence here are schematic.
    a, b = spec["waist_x"], spec["waist_y"]
    span = 3*max(a,b)
    if span <= 0:
        span = size
    else:
        t = np.linspace(-1, 1, 49)[:, None]
        for phi in np.arange(8)*np.pi/4:
            draw.line(t*span*direction + np.sqrt(1+6*t*t)*(a*np.cos(phi)*u+b*np.sin(phi)*v))
        draw.line(loop(a,b,0)[:,:2] @ np.vstack((u,v)), closed=True)
    draw.line([-span*direction, 1.35*span*direction])
    draw.line(span*np.array([1.1*direction+.13*v,1.35*direction,1.1*direction-.13*v]))
    draw.label = "Schematic laser"
