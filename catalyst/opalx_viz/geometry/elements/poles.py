"""Magnet windings, open pole faces and the bounds of exported field regions."""
import numpy as np
import pyvista as pv

from ..contours import loop
from ..shapes import _compute_path_frames


def solenoid(draw, x, y, length):
    draw.tube(x, y, 0, length, fill=False)
    for c in (.075, .925):
        draw.tube(1.055*x, 1.055*y, (c-.041)*length, (c+.041)*length, rails=False)
    count = int(np.clip(round(.72*length/x), 4, 12))
    u = np.linspace(0., 1., 40*count+1)
    phase = 2*np.pi*count*u
    draw.line(np.column_stack([x*np.sin(phase), y*np.cos(phase), length*(.13+.74*u)]))


def multipole(draw, e, x, y, length):
    kind = e["type"]
    spec = e.get("display", {})
    # In older exports multipole_order may be only the highest coefficient.
    order = spec.get("pure_order", 0)
    if kind == "QUADRUPOLE":
        order = 2
    if not order or order > 32:
        orders = sorted(int(key[6:]) for key in spec if key.startswith("order_"))
        draw.label = "Orders " + ", ".join(map(str, orders)) if orders else "Unknown order"
        draw.tube(x, y, 0, length, fill=False, dashed=True)
        return
    if kind == "MULTIPOLET" and (strength := spec.get(f"order_{int(order)}")):
        draw.label = f"Order {int(order)}, coefficient {strength:+g}"
    depth = e.get("pole_depth") or 0.
    if depth < 0 or not np.isfinite(depth):
        raise ValueError("pole_depth must be a finite, nonnegative length in metres")
    count = 2*int(order)
    path = np.asarray(e.get("design_path", []))
    if len(path):
        _, radial, vertical = _compute_path_frames(path)
    for angle in 2*np.pi*np.arange(count)/count:
        phi = angle + np.linspace(-.55, .55, 17)*np.pi/count
        front = np.column_stack((x*np.cos(phi), y*np.sin(phi), np.zeros_like(phi)))
        if len(path):
            # Sweep the same pole profiles along the exported design path.
            profiles = (path[:, None, :] + radial[:, None, :]*front[None, :, :1]
                        + vertical[:, None, :]*front[None, :, 1:2])
            for a, b in zip(profiles, profiles[1:]):
                draw.strip(a, b)
            draw.line(np.vstack([profiles[0], profiles[:, -1], profiles[-1, ::-1],
                                 profiles[::-1, 0]]), closed=True)
            for f in (.1, .9):
                draw.line(profiles[round(f*(len(path)-1))])
        else:
            back = front + [0., 0., length]
            draw.strip(front, back)
            draw.line(np.vstack([front, back[::-1]]), closed=True)
            if kind == "MULTIPOLET":
                for f in (.1, .9):
                    draw.line(front + [0., 0., length*f])
            if depth:
                offset = depth*np.array([np.cos(angle), np.sin(angle), 0.])
                for rim in (front, back):
                    draw.line(rim + offset)
                    for point in (rim[0], rim[-1]):
                        draw.line([point, point+offset])
                for i in (0, -1):
                    draw.line([front[i]+offset, back[i]+offset])


def channel(draw, path, x, y, *, rectangular=False, sector_angles=None):
    """Only the two pole faces are filled. The ends and the beam path remain clear."""
    path = np.asarray(path, dtype=float)
    if rectangular:
        path = path[[0, -1]]
        # OPALX stores a rectangular body in the frame of its entrance face.
        radial, vertical = np.array([1., 0., 0.]), np.array([0., 1., 0.])
    elif sector_angles is not None:
        radial = np.column_stack([np.cos(sector_angles), np.zeros(len(path)), np.sin(sector_angles)])
        vertical = np.array([0., 1., 0.])
    else:
        _, radial, vertical = _compute_path_frames(path)
    ribbons = [path + a*x*radial + b*y*vertical for a,b in ((-1,-1),(1,-1),(1,1),(-1,1))]
    for edge in ribbons:
        draw.line(edge)
    for i in range(4) if sector_angles is not None else (0, 2):
        draw.strip(ribbons[i], ribbons[(i+1)%4])
    for i in (0, -1):
        draw.line([edge[i] for edge in ribbons], closed=True)
    if sector_angles is not None:
        for i in (16,32,48):
            draw.line([ribbons[2][i], ribbons[3][i]], dashes=9)


def sector(draw, spec):
    a, b = spec["r_min"], spec["r_max"]
    r = (a+b)/2
    y = (spec["y_min"] + spec["y_max"])/2
    phi = np.linspace(0., spec["angle"], 65)
    path = np.column_stack([r*np.cos(phi)-spec["radius"], np.full_like(phi,y), r*np.sin(phi)])
    channel(draw, path, (b-a)/2, (spec["y_max"]-spec["y_min"])/2, sector_angles=phi)


def ffa(draw, e):
    surface = e.get("surface")
    if not surface:
        return
    # Keep the signed, skewed field support produced by MeshGenerator. Extract
    # boundary and crease contours without drawing the internal triangles.
    mesh = pv.PolyData.from_regular_faces(np.asarray(surface["vertices"], dtype=float),
                                          np.asarray(surface["triangles"], dtype=int))
    edges = mesh.extract_feature_edges(feature_angle=45., manifold_edges=False)
    for a, b in edges.lines.reshape(-1,3)[:,1:]:
        draw.line(edges.points[[a,b]])
    draw.surface = mesh


def vertical_ffa(draw, spec, length):
    x, low, high = spec["width"]/2, spec["y_min"], spec["y_max"]
    if x <= 0 or low >= high:
        return
    for z in (0., length):
        draw.line([[-x,low,z],[x,low,z],[x,high,z],[-x,high,z]], closed=True)
    for a in (-x,x):
        for b in (low,high):
            draw.line([[a,b,0],[a,b,length]])
        draw.strip([[a,low,0],[a,high,0]], [[a,low,length],[a,high,length]])
        for z in (.17*length,.83*length):
            draw.line([[a,low,z],[a,high,z]])


def focusing(draw, radius, length):
    draw.tube(radius, radius, 0., length, rails=False, fill=False, dashed=True)
    for z in np.linspace(.16, .84, 4)*length:
        draw.line(loop(radius, radius, z), closed=True)
    for sign in (-1, 1):
        for z in (.26*length, .5*length, .74*length):
            draw.line([[a*radius, sign*b*radius, z] for a,b in ((-.15,1.33),(0,1.04),(.15,1.33))])
