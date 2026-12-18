"""Hollow the 110 mm solid. Run in Blender 4.5 from the repository root.

    blender --background --python print/scripts/step6_hollow.py

All geometry is in mm. The grid is used only to construct the negative space.
"""
import os
import sys
import time
import math
import json
import heapq

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import bmesh
import numpy as np
from mathutils import Vector
import step5_print as S

OUT = os.path.join(S.EXPORT, 'chibi_nun_110mm_hollow.stl')
SHOTS = os.path.join(S.C.ROOT, 'renders', 'hollow')
H = .36
WALL = 2.5
RADIUS = 2.16
# x, y, approximate outer z, diameter. All axes point into the model along +Z.
PORTS = [
    (-13.21, 20.93, 0., 3.8),
    (-28.92, 22.43, 0., 3.8),
    (23.04, 27.02, 0., 4.0),
    (17.53, 36.05, 44.5, 3.5),
]
# Clock each polygon to avoid near-coincidences with existing vertices.
PHASES = (.08345, .01935, .01609, .01266)
SIDES = 64
START = time.perf_counter()


def log(*args):
    print('S6 %6.1fs' % (time.perf_counter() - START), *args, flush=True)


def deep_interior(p, f):
    """Sample the inward distance threshold for the centres of rolling balls.

    Use a BVH over the actual triangles. A nearest-distance bound at the
    centre of each 4^3 block skips guaranteed empty or full blocks. Blocks
    near the isosurface get a separate closest-point query per grid node.
    Only blocks farther from the skin than their circumradius need a sign.
    """
    t = S.tree(p, f)
    step = 4
    origin = np.floor(p.min(0) / H - 3) * H
    shape = np.ceil(((p.max(0) - origin) / H + 4) / step).astype(int)
    centers = np.indices(shape).reshape(3, -1).T
    mid = (step - 1) / 2
    locations = origin + H * (step * centers + mid)
    # Discrete sphere centres and smoothing add about 0.10 mm to the
    # median offset here. Check the actual wall after simplification.
    limit = WALL + RADIUS - .10
    span = H * math.sqrt(3) * mid + 1e-4
    near = t.find_nearest
    d = np.array([h if h is not None else 100. for x in locations.tolist()
                  for h in [near(x, limit + span)[3]]])
    ids = np.flatnonzero(d >= limit - span)
    ids = ids[[S.inside(t, x) for x in locations[ids].tolist()]]
    full = np.zeros(tuple(shape), bool)
    full[tuple(centers[ids[d[ids] > limit + span]].T)] = True
    for axis in range(3):
        full = full.repeat(step, axis)
    offsets = np.indices((step,) * 3).reshape(3, -1).T
    border = centers[ids[d[ids] <= limit + span]]
    log('Sampling', len(border) * len(offsets), 'distance queries at', H, 'mm')
    for i in range(0, len(border), 1024):
        pts = (step * border[i:i+1024, None, :] + offsets).reshape(-1, 3)
        xyz = (origin + H * pts).tolist()
        full[tuple(pts.T)] = [near(x, limit)[0] is None for x in xyz]
    return origin, full


def reachable(layer, seeds):
    """4-connected horizontal flood, using contiguous runs in each row."""
    cuts = np.diff(np.pad(layer.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    rows, left = np.nonzero(cuts > 0)
    right = np.nonzero(cuts < 0)[1]
    if not len(rows):
        return layer.copy()
    parent = list(range(len(rows)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    j = 0
    rr, lo, hi = rows.tolist(), left.tolist(), right.tolist()
    for i, row in enumerate(rr):
        while j < i and (rr[j] < row - 1 or (rr[j] == row - 1 and hi[j] <= lo[i])):
            j += 1
        k = j
        while k < i and rr[k] == row - 1 and lo[k] < hi[i]:
            parent[root(k)] = root(i)
            k += 1
    cumulative = np.pad(seeds.cumsum(axis=1), ((0, 0), (1, 0)))
    hit = cumulative[rows, right] > cumulative[rows, left]
    labels = np.array([root(i) for i in range(len(rows))])
    keep = np.zeros(len(rows), bool)
    keep[labels[hit]] = True
    yes = keep[labels]
    cuts[rows[~yes], left[~yes]] = cuts[rows[~yes], right[~yes]] = 0
    return cuts[:, :-1].cumsum(axis=1, dtype=np.int8).astype(bool)


def draining_core(origin, core):
    """Grow upward from the drains, allowing horizontal paths at each height."""
    good = np.zeros_like(core)
    x, y = [origin[k] + H * np.arange(core.shape[k]) for k in (0, 1)]
    base = np.zeros(core.shape[:2], bool)
    for a, b, z, dia in PORTS:
        if z == 0:
            base |= (x[:, None] - a)**2 + (y - b)**2 < (dia / 2)**2
    for k in range(1, core.shape[2]):
        below = good[:, :, k-1]
        if origin[2] + H*k < 6:
            below = below | base
        good[:, :, k] = reachable(core[:, :, k], below)
    return good


def rolling_field(core):
    """Euclidean dilation of the reachable centres, then a Gaussian-like blur.

    Min-plus convolution with x^2, y^2 and z^2 gives exact squared distance
    to the discrete set of centres (clamped beyond the smoothing band).
    """
    reach = math.ceil(RADIUS / H) + 4
    cap = reach * reach
    dist = np.where(core, 0, cap).astype(np.int16)
    for axis in range(3):
        src = np.moveaxis(dist, axis, 0)
        dst = src.copy()
        for i in range(1, reach+1):
            np.minimum(dst[i:], src[:-i] + i*i, out=dst[i:])
            np.minimum(dst[:-i], src[i:] + i*i, out=dst[:-i])
        dist = np.moveaxis(dst, 0, axis)
    field = RADIUS - H * np.sqrt(dist.astype(np.float32))
    tmp = np.empty_like(field)
    for axis in range(3):
        a, b = (np.moveaxis(q, axis, 0) for q in (field, tmp))
        for _ in range(6):
            b[1:-1] = (a[:-2] + a[2:]) * .25 + a[1:-1] * .5
            b[0], b[-1] = a[0], a[-1]
            a, b = b, a
    return field


def surface_nets(origin, field):
    """Dual mesh. Average edge crossings in each cell and join the four
    cells around each sign change with an outward-facing quad."""
    shape = field.shape
    stride = np.array([shape[1] * shape[2], shape[2], 1], np.int32)
    s = field.ravel()
    before = field > 0
    groups = []
    for axis in range(3):
        start = np.flatnonzero(before != np.roll(before, -1, axis)).astype(np.int32)
        end = start + stride[axis]
        xy = np.array(np.unravel_index(start, shape)).T.astype(float)
        xy[:, axis] += s[start] / (s[start] - s[end])
        u, v = stride[(axis+1) % 3], stride[(axis+2) % 3]
        cells = start[:, None] - [0, u, u+v, v]
        rev = s[start] < 0
        cells[rev] = cells[rev, ::-1]
        groups.append((xy, cells))
    q = np.concatenate([a for a, _ in groups])
    _, idx = np.unique(np.concatenate([c for _, c in groups]), return_inverse=True)
    idx = idx.ravel()
    count = np.bincount(idx)
    p = np.array([np.bincount(idx, v.repeat(4)) / count for v in q.T]).T
    return origin + H*p, idx.reshape(-1, 4).astype(np.int32)


def simplify(p, quads, target=110000):
    """Reduce only the cavity mesh. Keep detail where the wall bends."""
    me = bpy.data.meshes.new('Inner offset')
    me.vertices.add(len(p))
    me.vertices.foreach_set('co', p.astype(np.float32).ravel())
    me.loops.add(quads.size)
    me.loops.foreach_set('vertex_index', quads.ravel())
    me.polygons.add(len(quads))
    me.polygons.foreach_set('loop_start', np.arange(0, quads.size, 4, dtype=np.int32))
    me.update(calc_edges=True)
    obj = bpy.data.objects.new('Offset', me)
    bpy.context.scene.collection.objects.link(obj)
    m = obj.modifiers.new('Simplify', 'DECIMATE')
    m.ratio = min(1., target / (2 * len(quads)))
    m.use_collapse_triangulate = True
    e = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    result = S.arrays(e.to_mesh())
    e.to_mesh_clear()
    bpy.data.objects.remove(obj)
    bpy.data.meshes.remove(me)
    return result


def cavity(origin, core):
    good = draining_core(origin, core)
    log('Excluded %.1f mm3 of unreachable sphere centres' % ((core.sum() - good.sum()) * H**3))
    field = rolling_field(good)
    p, quads = surface_nets(origin, field)
    log(len(quads), 'offset quads before simplification')
    p, f = simplify(p, quads)
    log('Cavity', len(f), 'triangles, %.2f cm3' % (S.volume(p, f) / 1000))
    return p, f


def spill_heights(p, f, outlets, grade=0.):
    """Priority flood on the surface. Each label is the lowest spill
    elevation on ANY path from that vertex to a drain (plus optional fall)."""
    edges = S.edges(f)[0]
    adj = [[] for _ in p]
    delta = p[edges[:, 0], :2] - p[edges[:, 1], :2]
    for (a, b), fall in zip(edges.tolist(), (grade * np.linalg.norm(delta, axis=1)).tolist()):
        adj[a].append((b, fall))
        adj[b].append((a, fall))
    height = p[:, 2].tolist()
    best = [math.inf] * len(p)
    todo = []
    for i in outlets:
        best[i] = height[i]
        heapq.heappush(todo, (best[i], i))
    while todo:
        h, i = heapq.heappop(todo)
        if h != best[i]:
            continue
        for j, fall in adj[i]:
            candidate = max(height[j], h + fall)
            if candidate < best[j]:
                best[j] = candidate
                heapq.heappush(todo, (candidate, j))
    return np.array(best)


def floor_seeds(p):
    return np.flatnonzero(np.logical_or.reduce([
        (p[:, 2] < 4) & (np.linalg.norm(p[:, :2] - [a, b], axis=1) < dia*.45)
        for a, b, z, dia in PORTS if z == 0]))


def finish_offset(q, g):
    """Fair the reduced mesh, weighting short edges more strongly. Fill
    residual pits with a small positive grade towards an outlet."""
    a, b = S.edges(g)[0].T
    w = 1 / np.linalg.norm(q[a] - q[b], axis=1)
    total = np.bincount(a, w, len(q)) + np.bincount(b, w, len(q))
    avg = np.array([np.bincount(a, w*v[b], len(q)) + np.bincount(b, w*v[a], len(q))
                    for v in q.T]).T / total[:, None]
    q = q + .45 * (avg - q)
    h = spill_heights(q, g, floor_seeds(q), .006)
    assert np.isfinite(h).all() and (h - q[:, 2]).max() < .3
    q[:, 2] = h
    return q.astype(np.float32).astype(float), g


def clip_skin(p, f, port, inner, phase, sides=SIDES):
    """Clip a height-field patch against a vertical polygonal drill.

    The selected triangles are all downward facing on the positive solid
    or on the positive cavity. Constrain the triangulation to ALL of their
    original edges. Only triangles intersecting the tool may change.
    """
    from mathutils.geometry import delaunay_2d_cdt

    x, y, z, dia = port
    z += WALL if inner else 0
    r = dia/2
    tri = p[f]
    mask = ((tri.min(1) < [x+r, y+r, z+1.1]) &
            (tri.max(1) > [x-r, y-r, z-.65])).all(1)
    src = f[mask]
    normals = S.crosses(p, src)
    assert S.unit(normals)[:, 2].max() < -.3
    old, ids = np.unique(src[:, ::-1], return_inverse=True)
    faces = ids.reshape(-1, 3).tolist()
    angles = phase + np.arange(sides) * math.tau / sides
    circle = r * np.column_stack((np.cos(angles), np.sin(angles)))
    coords = np.vstack([p[old, :2] - [x, y], circle])
    disk = len(faces)
    faces.append(list(range(len(old), len(coords))))
    xy, _, cells, orig, _, owners = delaunay_2d_cdt(coords.tolist(), [], faces, 0, 1e-7)
    xyz = np.column_stack((np.array(xy) + [x, y], np.zeros(len(xy))))
    remap = np.full(len(xy), -1, int)
    for j, source in enumerate(orig):
        if source and source[0] < len(old):
            remap[j] = old[source[0]]
    kept = []
    for cell, owner in zip(cells, owners):
        if not owner or disk in owner:
            continue
        assert len(owner) == 1
        i = owner[0]
        n, a = normals[i], p[src[i, 0]]
        for j in cell:
            xyz[j, 2] = a[2] - (xyz[j, :2] - a[:2]) @ n[:2] / n[2]
        kept.append(cell[::-1])
    kept = np.asarray(kept)
    new = np.unique(kept[remap[kept] < 0])
    remap[new] = len(p) + np.arange(len(new))
    uv = xyz[new, :2] - [x, y]
    progress = ((np.arctan2(uv[:, 1], uv[:, 0]) - phase) % math.tau) * sides / math.tau
    progress = np.where(abs(progress - np.rint(progress)) < 1e-5, np.rint(progress), progress)
    progress %= sides
    order = np.argsort(progress)
    rim = remap[new[order]]
    return np.vstack((p, xyz[new])), np.vstack((f[~mask], remap[kept])), rim, progress[order]


def bridge(lo, hi, a, b):
    """Stitch subdivided rim edges in angle order, facing the bore axis."""
    i, j, strip = 0, 0, []
    lo, hi = np.append(lo, lo[0]), np.append(hi, hi[0])
    a, b = np.append(a, SIDES), np.append(b, SIDES)
    while i+1 < len(a) or j+1 < len(b):
        pair = lo[i], hi[j]
        if j+1 == len(b) or (i+1 < len(a) and a[i+1] <= b[j+1]):
            i += 1
            strip.append((*pair, lo[i]))
        else:
            j += 1
            strip.append((*pair, hi[j]))
    return np.array(strip)


def bore(p, f, q, g):
    rims = []
    for port, phase in zip(PORTS, PHASES):
        p, f, lo, a = clip_skin(p, f, port, False, phase)
        q, g, hi, b = clip_skin(q, g, port, True, phase)
        rims.append((lo, hi, a, b))
    walls = [bridge(lo, hi + len(p), a, b) for lo, hi, a, b in rims]
    points, faces = S.compact(np.vstack([p, q]), np.vstack([f, len(p) + g[:, ::-1], *walls]))
    # Binary STL keeps the facet order. Save the ranges for disk verification.
    split = np.cumsum([len(f), len(g), *map(len, walls)])[:-1]
    # A newly cut vent rim can interrupt an old downhill edge. Give those
    # few vertices a route to the base too, even if the vent is obstructed.
    _, inside, *bores = np.split(faces, split)
    active = np.unique(inside)
    seeds = np.intersect1d(active, np.concatenate(bores[:-1]))
    heights = spill_heights(points, inside, seeds, .002)
    assert np.max(heights[active] - points[active, 2]) < .04
    points[active, 2] = heights[active]
    return points.astype(np.float32).astype(float), faces, split


def wall(p, f, solid):
    """Bound the minimum on entire triangles, including edges and interiors.

    Squared distance to the skin minus |x|^2 is a minimum of affine
    functions and hence concave. At any barycentric combination the squared
    distance is >= the weighted vertex values minus the weighted variance.
    That variance is at most longest_edge^2 / 3 for three points. Subdivide
    only facets which could still improve the minimum. Allow 0.0001 mm
    additional slack for the single precision BVH queries.
    """
    p, f = S.compact(p, f)
    near = solid.find_nearest

    def distances(x):
        return np.array([near(pt)[3] for pt in x.tolist()])

    tri = p[f]
    d = distances(p)
    c = distances(tri.mean(1))
    order = c.argsort()
    cumulative = S.areas(p, f)[order].cumsum()
    pct = c[order[np.searchsorted(cumulative, cumulative[-1]*np.array([.05, .5, .95]))]]
    best, at = min((d.min(), p[d.argmin()]), (c.min(), tri[c.argmin()].mean(0)), key=lambda pair: pair[0])
    count = len(p) + len(c)
    values = d[f]
    for _ in range(25):
        longest2 = ((tri - np.roll(tri, 1, axis=1))**2).sum(2).max(1)
        lower2 = np.maximum(0, values.min(1) - .0001)**2 - longest2/3
        keep = lower2 < (best - .0006)**2
        if not keep.any():
            break
        t, v = tri[keep], values[keep]
        mid = (t + np.roll(t, -1, axis=1)) * .5
        md = distances(mid.reshape(-1, 3)).reshape(-1, 3)
        count += md.size
        if md.min() < best:
            best = md.min()
            at = mid.reshape(-1, 3)[md.argmin()]
        children = [[0, 3, 5], [3, 1, 4], [5, 4, 2], [3, 4, 5]]
        tri = np.concatenate((t, mid), axis=1)[:, children].reshape(-1, 3, 3)
        values = np.concatenate((v, md), axis=1)[:, children].reshape(-1, 3)
    else:
        raise RuntimeError('Wall bounds did not converge')
    assert best - .0006 >= 2.
    return dict(minimum_bounds_mm=[best - .0006, best + .0001], nearest_point=at.tolist(),
                area_p05_p50_p95_mm=pct.tolist(), distance_queries=count)


def face_keys(p, f):
    # Vertices are sorted lexicographically by read_stl. Rotate each
    # triangle to start with its least vertex, preserving the winding.
    order = (f.argmin(1)[:, None] + np.arange(3)) % 3
    xyz = p[np.take_along_axis(f, order, axis=1)].astype('<f4')
    return np.ascontiguousarray(xyz).reshape(-1, 9).view('V36').ravel()


def hits_tool(tri, port, phase):
    """Exact convex polygon overlap test in the local XY projection."""
    x, y, z, dia = port
    if tri[:, 2].min() > z+.6 or tri[:, 2].max() < z-.6:
        return False
    angle = phase + np.arange(SIDES) * math.tau / SIDES
    ring = dia/2 * np.c_[np.cos(angle), np.sin(angle)] + [x, y]
    xy = tri[:, :2]
    for poly in (xy, ring):
        axes = (poly - np.roll(poly, 1, axis=0))[:, ::-1]*[1, -1]
        a, b = xy @ axes.T, ring @ axes.T
        if (a.max(0) < b.min(0)).any() or (b.max(0) < a.min(0)).any():
            return False
    return True


def preservation(p, f, u, outer):
    before, after = face_keys(p, f), face_keys(u, outer)
    removed = f[~np.isin(before, after)]
    added = outer[~np.isin(after, before)]
    hit = [any(hits_tool(t, h, r) for h, r in zip(PORTS, PHASES)) for t in p[removed]]
    assert all(hit), 'Changed an exterior triangle outside the drills'
    # For clipped triangles verify that EACH fragment still lies in
    # one of the original triangles. A convex triangle contains the
    # entire fragment if it contains all three corners.
    a, b, c = p[removed].transpose(1, 0, 2)
    local = np.stack([b-a, c-a], axis=2)
    inv = np.linalg.pinv(local)
    worst = 0.
    for tri in u[added]:
        uv = np.einsum('nij,nkj->nki', inv, tri-a[:, None])
        weights = np.concatenate([1-uv.sum(2, keepdims=True), uv], axis=2)
        weights = np.maximum(weights, 0)
        weights /= weights.sum(2, keepdims=True)
        candidate = weights @ p[removed]
        err = np.linalg.norm(candidate-tri, axis=2).max(1).min()
        worst = max(worst, err)
    assert worst < .0001
    return dict(original_facets=len(f), identical_facets=len(f)-len(removed),
                cut_facets=len(removed), changed_away_from_holes=0, deviation_away_mm=0.,
                clipped_fragment_error_bound_mm=worst)


def inspect_bore(p, tube, inner, outer, port, phase, mesh, original):
    """Measure each bore on the reloaded STL, including both irregular rims."""
    x, y, z, nominal = port
    ids = np.unique(tube)
    inside = np.intersect1d(ids, inner)
    outside = np.intersect1d(ids, outer)
    assert len(inside) >= SIDES and len(outside) >= SIDES
    assert np.array_equal(np.union1d(inside, outside), ids)
    # Both rings contain all 64 corners, so their extrema straddle
    # the axis symmetrically. Its Z is the original skin at this XY.
    xy = p[outside, :2]
    center = (xy.max(0) + xy.min(0)) / 2
    assert np.linalg.norm(center - [x, y]) < .00001
    # Interpolate both piecewise-linear Z profiles in the same polygon
    # coordinates. The extremes of their difference occur at breakpoints.
    ang = phase + math.tau * np.arange(SIDES) / SIDES
    corners = (nominal/2) * np.c_[np.cos(ang), np.sin(ang)]
    edge = np.roll(corners, -1, axis=0) - corners

    def profile(ring):
        xy = p[ring, :2] - [x, y]
        s = (np.arctan2(xy[:, 1], xy[:, 0]) - phase) * SIDES / math.tau
        k = np.floor(s).astype(int) % SIDES
        offset = xy - corners[k]
        frac = (offset * edge[k]).sum(1) / (edge[k]**2).sum(1)
        assert np.linalg.norm(offset - frac[:, None]*edge[k], axis=1).max() < .00001
        return k + frac, p[ring, 2]

    a, b = profile(outside), profile(inside)
    knots = np.r_[a[0], b[0]]
    depth = np.interp(knots, *b, period=SIDES) - np.interp(knots, *a, period=SIDES)
    original_z = original.ray_cast((*center, z-1), (0, 0, 1))[0].z
    limit = p[inside, 2].max() + .25
    low = p[outside, 2].min() - .25
    # Cross-section diameters from opposing wall hits at mid depth.
    axis = (x, y, z+1.25)
    rays = np.arange(SIDES*4) * math.tau/(SIDES*4) + phase
    directions = [(math.cos(t), math.sin(t), 0) for t in rays]
    radii = np.array([mesh.ray_cast(axis, d, 3)[3] for d in directions])
    diam = radii + np.roll(radii, len(radii)//2)
    assert abs(diam.max()-nominal) < .0001 and diam.min() > nominal-.006
    # Straight, unobstructed passage over the disk, up past the inside lip.
    probes = [(x, y, low)] + [(x+u*r, y+v*r, low) for u, v, _ in directions
                              for r in nominal*np.array([.15, .3, .45, .499])]
    assert all(mesh.ray_cast(pt, (0, 0, 1), limit-low)[0] is None for pt in probes)
    assert depth.min() > 2
    result = dict(position_mm=[*center, original_z], diameter_min_max_mm=[diam.min(), diam.max()],
                  depth_min_median_max_mm=np.percentile(depth, [0, 50, 100]).tolist(),
                  lowest_inner_lip_z_mm=p[inside, 2].min(), through_rays=len(probes))
    if z == 0:
        assert np.max(abs(p[outside, 2])) < 1e-6
    else:
        # Look for a clear line of sight out from the entire vent rim.
        views = [(math.cos(t), math.sin(t), h) for t in np.arange(72)*math.tau/72 for h in (0., .25)]
        seen = sum(any(mesh.ray_cast(pt, v)[0] is None for v in views)
                   for pt in p[outside]-[0, 0, .02])
        assert not seen
        result['visible_rim_points'] = seen
        result['min_clearance_below_mm'] = min(
            mesh.ray_cast(pt, (0, 0, -1))[3] or 300. for pt in probes) + .25
    return result


def gravity_test(p, inner, drains):
    """Independent reverse reachability check on the actual STL.

    Starting ONLY at the bottom mouths, follow level or ascending edges.
    This suffices for the continuous cavity. An interior point can fall
    vertically to a wall (or through a drain). Every point of a planar
    triangle can descend to its lowest vertex. If all vertices can escape
    without climbing, there is no geometric basin, even between grid nodes.
    """
    f = np.vstack([inner, *drains])
    edges = S.edges(f)[0]
    todo = np.unique(f[p[f, 2] == 0]).tolist()
    adj = [[] for _ in p]
    z = p[:, 2].tolist()
    for a, b in edges.tolist():
        if z[a] <= z[b]:
            adj[a].append(b)
        if z[b] <= z[a]:
            adj[b].append(a)
    reached = np.zeros(len(p), bool)
    reached[todo] = True
    while todo:
        for j in adj[todo.pop()]:
            if not reached[j]:
                reached[j] = True
                todo.append(j)
    ids = np.unique(inner)
    assert reached[f].all(), 'Upright trap'
    assert p[ids, 2].min() == min(p[np.intersect1d(ids, t), 2].min() for t in drains)
    return dict(lowest_z_mm=p[ids, 2].min(), vertices=len(ids),
                trapped_vertices=int((~reached[ids]).sum()), trapped_mm3=0.,
                test='Non-increasing edge paths from every cavity vertex to the Z=0 mouths. Vent excluded.')


def verify(p, f, split):
    u, v, normals = S.read_stl(OUT)
    outer, inner, *bores = np.split(v, split)
    m = S.checks(u, v)
    m['open_edges'] = int((S.edges(v)[1] == 1).sum())
    m['flipped_edges'] = m['contiguous']
    m['bad_stl_normals'] = int(((normals * S.unit(S.crosses(u, v))).sum(1) < .99999).sum())
    me = S.to_mesh('Check links', u, v)
    bm = bmesh.new()
    bm.from_mesh(me)
    m['nonmanifold_vertices'] = sum(not x.is_manifold for x in bm.verts)
    bm.free()
    bpy.data.meshes.remove(me)
    m['inner_components'] = len(S.shells(u, inner)[1])
    assert m['shells'] == m['inner_components'] == 1 and m['volume'] > 0
    assert not any(m[name] for name in ('nonmanifold', 'nonmanifold_vertices', 'flipped_edges',
                   'bad_stl_normals', 'intersecting', 'zero', 'short', 'sharp', 'debris', 'cavities'))
    assert np.array_equal(p.min(0), u.min(0)) and np.array_equal(p.max(0), u.max(0))
    log('STL topology', m)
    cm3 = m['volume'] / 1000
    weight = cm3 * 1.1
    saved = (S.volume(p, f)/1000 - cm3) * 1.1
    r = dict(blender=bpy.app.version_string, file=os.path.basename(OUT),
             size_mm=np.ptp(u, axis=0).tolist(), grid_mm=H, net_cm3=cm3,
             density_g_cm3=1.1, mass_g=weight, resin_RM=weight*.9, saved_g=saved,
             saved_RM=saved*.9, mesh=m)
    r['exterior'] = preservation(p, f, u, outer)
    log('Exterior', r['exterior'])
    r['upright'] = gravity_test(u, inner, bores[:-1])
    log('Drainage', r['upright'])
    r['wall'] = wall(u, inner, S.tree(u, outer))
    log('Cavity to exterior wall', r['wall'])
    mesh = S.tree(u, v)
    # Also probe for narrow webs between *opposing* inner walls.
    directions = -S.unit(S.crosses(u, inner))
    short = sum(mesh.ray_cast(Vector(a) + .001*Vector(n), n, 1.999)[0] is not None
                for a, n in zip(u[inner].mean(1).tolist(), directions.tolist()))
    assert short == 0
    r['wall'].update(inward_rays=len(inner), rays_below_2mm=short)
    solid = S.tree(p, f)
    r['bores'] = [inspect_bore(u, tube, inner, outer, port, phase, mesh, solid)
                  for tube, port, phase in zip(bores, PORTS, PHASES)]
    for h in r['bores']:
        log('Hole', h)
    log('Resin %.3f cm3, %.2f g, RM %.2f' % (cm3, weight, .9*weight))
    with open(os.path.join(SHOTS, 'checks.json'), 'w', encoding='utf-8') as out:
        json.dump(r, out, indent=2, allow_nan=False)
    return u, v


def material(name, color, emission=0.):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes['Principled BSDF']
    shader.inputs['Base Color'].default_value = (*color, 1)
    shader.inputs['Roughness'].default_value = .64
    shader.inputs['Emission Color'].default_value = (*color, 1)
    shader.inputs['Emission Strength'].default_value = emission
    return m


def section(obj, axis, plane, sign, materials):
    """Display-only cut. Restore the uncut STL before the next view."""
    loc = [0., 0., 55.]
    loc[axis] = plane + sign * 150
    bpy.ops.mesh.primitive_cube_add(size=300, location=loc)
    cutter = bpy.context.object
    for m in materials:
        cutter.data.materials.append(m)
    for face in cutter.data.polygons:
        face.material_index = 2
    cutter.hide_render = True
    mod = obj.modifiers.new('Section', 'BOOLEAN')
    mod.operation = 'DIFFERENCE'
    mod.solver = 'MANIFOLD'
    mod.object = cutter
    return cutter


def pictures(p, f, split, resolution=1200, samples=20):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 3
    sc.render.resolution_x = sc.render.resolution_y = resolution
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = 'AgX - High Contrast'

    world = bpy.data.worlds.new('Studio')
    world.use_nodes = True
    sc.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    sky = nodes['Background']
    sky.inputs['Color'].default_value = (.38, .46, .57, 1)
    sky.inputs['Strength'].default_value = .55
    mix = nodes.new('ShaderNodeMixShader')
    bg = nodes.new('ShaderNodeBackground')
    bg.inputs['Color'].default_value = (.045, .064, .093, 1)
    links.new(nodes.new('ShaderNodeLightPath').outputs['Is Camera Ray'], mix.inputs[0])
    links.new(sky.outputs[0], mix.inputs[1])
    links.new(bg.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], nodes['World Output'].inputs['Surface'])

    def add(name, data):
        o = bpy.data.objects.new(name, data)
        sc.collection.objects.link(o)
        return o

    materials = [material('Porcelain', (.64, .61, .56)),
                 material('Cavity', (.065, .28, .37), .13),
                 material('Section face', (.97, .405, .075), .33)]
    me = S.to_mesh('STL readback', p, f)
    for mat in materials:
        me.materials.append(mat)
    slots = np.zeros(len(f), np.int32)
    slots[split[0]:] = 1
    me.polygons.foreach_set('material_index', slots)
    S.smooth(me)
    obj = add('Chibi nun', me)
    cam = add('Orthographic', bpy.data.cameras.new('Camera'))
    cam.data.type = 'ORTHO'
    cam.data.clip_end = 1000
    sc.camera = cam
    lights = []
    for power, size, direction, tint in [
            (3.25, 5, (-1.35, 1, .65), (1., .945, .88)),
            (.54, 45, (1, -.35, .9), (.82, .91, 1.)),
            (2.2, 24, (.65, .85, -.9), (.68, .86, 1.))]:
        sun = add('Softbox', bpy.data.lights.new('Sun', 'SUN'))
        sun.data.energy = power
        sun.data.color = tint
        sun.data.angle = math.radians(size)
        lights.append((sun, Vector(direction)))
    for name, az, el, width, focus, cut in [
            ('Front', 0, 0, 124, (0, 0, 55), None),
            ('Back', 180, 0, 124, (0, 0, 55), None),
            ('Below', 0, -81, 120, (0, 2, 50), None),
            ('Vent', 132, -57, 29, PORTS[-1][:3], None),
            ('Section_X0', 90, 0, 124, (0, 2, 55), (0, 0., 1)),
            ('Section_Y10', 0, 0, 124, (0, 0, 55), (1, 10., -1)),
            ('Section_Drains', 0, 0, 39, (-21, 22.43, 16), (1, 22.43, -1))]:
        cutter = section(obj, *cut, materials) if cut else None
        a, e = map(math.radians, (az, el))
        d = Vector((math.sin(a)*math.cos(e), -math.cos(a)*math.cos(e), math.sin(e)))
        rotation = (-d).to_track_quat('-Z', 'Y')
        cam.data.ortho_scale = width
        cam.location = Vector(focus) + 400*d
        cam.rotation_euler = rotation.to_euler()
        for sun, offset in lights:
            sun.rotation_euler = (rotation @ offset).to_track_quat('Z', 'Y').to_euler()
        sc.render.filepath = os.path.join(SHOTS, name + '.png')
        bpy.ops.render.render(write_still=True)
        log('Rendered', name)
        if cutter:
            obj.modifiers.clear()
            bpy.data.objects.remove(cutter, do_unlink=True)


def main():
    os.makedirs(SHOTS, exist_ok=True)
    p, f, _ = S.read_stl(S.STL)
    q, g = finish_offset(*cavity(*deep_interior(p, f)))
    u, v, split = bore(p, f, q, g)
    S.write_stl(OUT, u, v)
    u, v = verify(p, f, split)
    pictures(u, v, split)
    log('Done')


if __name__ == '__main__':
    main()
