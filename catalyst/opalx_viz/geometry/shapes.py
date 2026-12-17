"""Local geometry, aperture and placement helpers for PyVista."""
import math
import numpy as np
import pyvista as pv


def pose_matrix(element):
    """4x4 homogeneous matrix mapping element-local to global coordinates."""
    T = np.eye(4)
    T[:3, :3] = np.asarray(element['rotation'], dtype=float)
    T[:3, 3] = np.asarray(element['position'], dtype=float)
    return T


def place(mesh, element):
    """Transform mesh from element-local to global coordinates in-place."""
    mesh.transform(pose_matrix(element), inplace=True)
    return mesh


# -----------------------------------------------------------------------------
# Aperture clamping
# -----------------------------------------------------------------------------

def beam_tube_semis(args, reference):
    """The clamp target: --clamp-scale times the beam-tube reference."""
    if reference is not None:
        return (args.clamp_scale * reference[0], args.clamp_scale * reference[1])
    return (0.1 * args.clamp_scale, 0.1 * args.clamp_scale)


def effective_transverse(element, args, reference):
    """Return ((semi_x, semi_y), clamped) applying the clamp policy."""
    transverse = element.get('transverse')
    absurd = (
        transverse is None
        or transverse['semi_x'] > args.clamp_threshold
        or transverse['semi_y'] > args.clamp_threshold
    )
    if not absurd:
        return (transverse['semi_x'], transverse['semi_y']), False
    if args.no_clamp and transverse is not None:
        return (transverse['semi_x'], transverse['semi_y']), False
    return beam_tube_semis(args, reference), True


# -----------------------------------------------------------------------------
# Cross-section definitions
# -----------------------------------------------------------------------------

def elliptical_loop(semi_x, semi_y, n=32):
    """Return an elliptical cross-section loop in (u, v) coordinates.

    u is the radial/horizontal direction, v is the vertical direction.
    Vertices are ordered counter-clockwise when looking along -z (i.e. from the
    end of the element back toward its start), which gives outward-pointing
    side normals after sweeping along a path.
    """
    theta = np.linspace(0.0, 2.0 * math.pi, n, endpoint=False)
    return np.column_stack([semi_x * np.cos(theta), semi_y * np.sin(theta)])


def rectangular_loop(semi_x, semi_y):
    """Return a rectangular cross-section loop in (u, v) coordinates."""
    return np.array([
        [semi_x, semi_y],
        [-semi_x, semi_y],
        [-semi_x, -semi_y],
        [semi_x, -semi_y],
    ])


def hollow_elliptical_loop(outer_semi_x, outer_semi_y, inner_scale=0.45, n=32):
    """Return outer and inner elliptical loops for a hollow tube.

    The inner loop is reversed so that its winding is opposite to the outer
    loop, which keeps the side-surface normals consistent.
    """
    outer = elliptical_loop(outer_semi_x, outer_semi_y, n)
    inner = elliptical_loop(
        inner_scale * outer_semi_x, inner_scale * outer_semi_y, n
    )[::-1]
    return [outer, inner]


# -----------------------------------------------------------------------------
# Generic sweep along a path
# -----------------------------------------------------------------------------

def _compute_path_frames(path):
    """Compute (tangent, normal, binormal) frames along a path.

    The path is assumed to be a planar bend in the x-z plane or a straight line
    along z. normal lies in the bend plane (radial direction), binormal is
    vertical (y).
    """
    path = np.asarray(path, dtype=float)
    n = len(path)
    tangents = np.empty((n, 3))
    for i in range(n):
        if i == 0:
            delta = path[1] - path[0]
        elif i == n - 1:
            delta = path[-1] - path[-2]
        else:
            delta = path[i + 1] - path[i - 1]
        norm = np.linalg.norm(delta)
        if norm > 0.0:
            tangents[i] = delta / norm
        else:
            tangents[i] = np.array([0.0, 0.0, 1.0])

    normals = np.empty((n, 3))
    binormals = np.empty((n, 3))
    up = np.array([0.0, 1.0, 0.0])
    for i in range(n):
        t = tangents[i]
        ref = up
        if abs(np.dot(t, up)) > 0.99:
            ref = np.array([1.0, 0.0, 0.0])
        nvec = np.cross(ref, t)
        nnorm = np.linalg.norm(nvec)
        if nnorm < 1e-12:
            nvec = np.cross(np.array([0.0, 0.0, 1.0]), t)
            nnorm = np.linalg.norm(nvec)
        nvec /= nnorm
        bvec = np.cross(t, nvec)
        bnorm = np.linalg.norm(bvec)
        if bnorm > 0.0:
            bvec /= bnorm
        normals[i] = nvec
        binormals[i] = bvec

    return tangents, normals, binormals


def sweep_profile(path, loops, caps=True):
    """Sweep one or more closed loops along a 3D path.

    Parameters
    ----------
    path : (N, 3) array-like
        Path points in local coordinates.
    loops : list of (M, 2) array-like
        Cross-section loops given as (u, v) coordinates. u maps to the local
        normal/radial direction, v to the local vertical direction.
    caps : bool
        If True and a single loop is supplied, close the start and end with
        triangulated caps. Multi-loop (hollow) profiles are left open.

    Returns
    -------
    pv.PolyData or None
    """
    path = np.asarray(path, dtype=float)
    if len(path) < 2:
        return None

    loops = [np.asarray(loop, dtype=float) for loop in loops]
    if not loops or any(len(loop) < 3 for loop in loops):
        return None

    _, normals, binormals = _compute_path_frames(path)
    n_points = len(path)
    vertices_per_cross = sum(len(loop) for loop in loops)

    # Build all 3D vertices: path[i] + u*normal[i] + v*binormal[i]
    vertices = np.empty((n_points * vertices_per_cross, 3))
    for i in range(n_points):
        base = i * vertices_per_cross
        offset = 0
        p = path[i]
        N = normals[i]
        B = binormals[i]
        for loop in loops:
            m = len(loop)
            segment = loop[:, 0, np.newaxis] * N + loop[:, 1, np.newaxis] * B
            vertices[base + offset : base + offset + m] = p + segment
            offset += m

    faces = []

    # Side walls between consecutive cross-sections
    for i in range(n_points - 1):
        base0 = i * vertices_per_cross
        base1 = (i + 1) * vertices_per_cross
        offset = 0
        for loop in loops:
            m = len(loop)
            for j in range(m):
                j0 = offset + j
                j1 = offset + (j + 1) % m
                v00 = base0 + j0
                v01 = base0 + j1
                v10 = base1 + j0
                v11 = base1 + j1
                faces.append([3, v00, v01, v11])
                faces.append([3, v00, v11, v10])
            offset += m

    # Caps (only for single-loop, solid profiles)
    if caps and len(loops) == 1:
        m = len(loops[0])

        # Start cap: reverse winding so outward normal points toward -z
        centroid_start = len(vertices)
        vertices = np.vstack([vertices, path[0].reshape(1, 3)])
        for j in range(m):
            faces.append(
                [3, centroid_start, (j + 1) % m, j]
            )

        # End cap: normal winding so outward normal points toward +z
        centroid_end = len(vertices)
        base_end = (n_points - 1) * vertices_per_cross
        vertices = np.vstack([vertices, path[-1].reshape(1, 3)])
        for j in range(m):
            faces.append(
                [3, centroid_end, base_end + j, base_end + (j + 1) % m]
            )

    if not faces:
        return None

    faces_arr = np.hstack(faces)
    return pv.PolyData(vertices, faces_arr)


# -----------------------------------------------------------------------------
# Low-level primitive helpers
# -----------------------------------------------------------------------------

def cylinder(length, semi_x, semi_y, capped=False, z0=0.0, scale=1.0):
    """Cylinder along local z from z0 to z0+length, elliptical via semi_x/semi_y."""
    height = max(length, 1e-9)
    mesh = pv.Cylinder(
        center=(0.0, 0.0, z0 + 0.5 * height),
        direction=(0.0, 0.0, 1.0),
        height=height,
        radius=max(scale * semi_x, 1e-9),
        resolution=36,
        capping=capped,
    )
    if semi_x > 0.0 and semi_y != semi_x:
        mesh.scale([1.0, semi_y / semi_x, 1.0], inplace=True)
    return mesh


def hollow_tube(length, semi_x, semi_y, inner_scale=0.45, z0=0.0, n=32):
    """Open hollow tube along local z, elliptical cross-section."""
    path = np.array([[0.0, 0.0, z0], [0.0, 0.0, z0 + length]])
    loops = hollow_elliptical_loop(semi_x, semi_y, inner_scale, n)
    return sweep_profile(path, loops, caps=False)


def hollow_rectangular_loop(outer_semi_x, outer_semi_y, inner_scale=0.45):
    """Return outer and inner rectangular loops for a hollow box tube.

    The inner loop is reversed so that its winding is opposite to the outer
    loop, which keeps the side-surface normals consistent.
    """
    outer = rectangular_loop(outer_semi_x, outer_semi_y)
    inner = rectangular_loop(
        inner_scale * outer_semi_x, inner_scale * outer_semi_y
    )[::-1]
    return [outer, inner]


def hollow_rectangular_tube(length, semi_x, semi_y, inner_scale=0.45, z0=0.0):
    """Open hollow rectangular tube along local z."""
    path = np.array([[0.0, 0.0, z0], [0.0, 0.0, z0 + length]])
    loops = hollow_rectangular_loop(semi_x, semi_y, inner_scale)
    return sweep_profile(path, loops, caps=False)


def build_quadrupole(length, semi_x, semi_y, pole_depth=None):
    """Four poles outside the bore. A zero radial depth draws only their inner faces."""
    if pole_depth is not None and (not math.isfinite(pole_depth) or pole_depth < 0):
        raise ValueError("pole_depth must be a finite, nonnegative length in metres")

    poles = []
    for axis, (bore, cross_bore) in enumerate(((semi_x, semi_y), (semi_y, semi_x))):
        half_width = min(max(0.75 * cross_bore, 0.1), 0.5)
        depth = 2 * min(max(0.45 * bore, 0.05), 0.3) if pole_depth is None else pole_depth
        for sign in (+1, -1):
            if depth == 0:
                center = [0., 0., length / 2]
                center[axis] = sign * bore
                inward = [0., 0., 0.]
                inward[axis] = -sign
                pole = pv.Plane(center=center, direction=inward, i_size=length,
                                j_size=2 * half_width, i_resolution=1, j_resolution=1)
            else:
                bounds = [(-half_width, half_width), (-half_width, half_width), (0., length)]
                bounds[axis] = (bore, bore + depth) if sign > 0 else (-bore - depth, -bore)
                pole = pv.Box(bounds=np.ravel(bounds))
            poles.append(pole)
    mesh = poles[0]
    for pole in poles[1:]:
        mesh = mesh + pole
    return mesh


def build_cells(length, semi_x, semi_y, profile):
    """Build a cell-like cavity by varying the tube radius along z."""
    mesh = None
    segment = length / len(profile)
    for i, scale in enumerate(profile):
        part = cylinder(segment, semi_x, semi_y, z0=i * segment, scale=scale)
        mesh = part if mesh is None else mesh + part
    return mesh
