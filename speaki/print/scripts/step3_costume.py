"""Step 3: costume and relief. Opens step2_veil.blend, edits Col_Costume and the gold trim of Col_Veil, writes step3_costume.blend.
    blender --background --python print/scripts/step3_costume.py [-- fast]        fast skips the checks
All relief is built the same way: a flat prototype (position on the surface, height) is laid on the evaluated surface under it, so
its height is constant along the local normal. Lengths are millimetres; U() converts the generator's units."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy, bmesh, json, math, bisect
import numpy as np
from math import sin, cos, pi, sqrt, radians
from mathutils import Vector as V
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt
import common as C

H = .43             # relief height
ROOT = .5           # how deep relief goes under the surface
EDGE = .1           # radius of its edges
FAST = 'fast' in sys.argv
C.open_stage('step2_veil.blend')
G = C.GEN
ob = lambda n: bpy.data.objects[n]
ease = lambda x: (lambda t: t * t * (3 - 2 * t))(np.clip(x, 0, 1))
unit = lambda a: a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)
spow = lambda x, p: np.copysign(np.abs(x) ** p, x)
mix = lambda a, b, t: a + (b - a) * t
def U(p): p = np.asarray(p, float); return (p - (0, 66, 0)) * G          # generator units to world mm
def lookup(rows, t):
    """The generator's smooth interpolation of a table."""
    i = int(min(max(bisect.bisect_right([r[0] for r in rows], t) - 1, 0), len(rows) - 2))
    a, b, c, d = rows[max(0, i - 1)], rows[i], rows[i + 1], rows[min(len(rows) - 1, i + 2)]
    u = min(1, max(0, (t - b[0]) / (c[0] - b[0]))); s = (c[0] - b[0]) / (c[0] - a[0]); r = (c[0] - b[0]) / (d[0] - b[0]); q = u * u * (3 - 2 * u); v = u * (1 - u)
    return tuple(mix(j, k, q) + v * ((1 - u) * s * (k - h) - u * r * (l - j)) for h, j, k, l in zip(a[1:], b[1:], c[1:], d[1:]))

# --- Mesh helpers -----------------------------------------------------------------------------------------
def local(o):
    a = np.empty(len(o.data.vertices) * 3, np.float32); o.data.vertices.foreach_get('co', a); m = np.array(o.matrix_world); return a.reshape(-1, 3).astype(float) @ m[:3, :3].T + m[:3, 3]
def put(o, p):
    m = np.array(o.matrix_world.inverted()); p = p @ m[:3, :3].T + m[:3, 3]; o.data.vertices.foreach_set('co', p.astype(np.float32).ravel()); o.data.update()
def mat(n): return bpy.data.materials[n]
def build(name, verts, faces, material=None, slots=None, col='Col_Costume'):
    """Writes a closed mesh in world mm into the named object (created when new), without modifiers, normals outward."""
    o = bpy.data.objects.get(name); keep = o.data if o else None
    mats = list(keep.materials) if keep and not material else [mat(m) for m in ([material] if isinstance(material, str) else material)]
    if not o: o = bpy.data.objects.new(name, bpy.data.meshes.new(name)); bpy.data.collections[col].objects.link(o); keep = o.data
    verts = np.asarray(verts, float); c = (verts.min(0) + verts.max(0)) / 2
    me = bpy.data.meshes.new('new'); me.from_pydata((verts - c).tolist(), [], [list(map(int, f)) for f in faces])
    for m in mats: me.materials.append(m)
    if slots is not None: me.polygons.foreach_set('material_index', np.asarray(slots, np.int32))
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bm.calc_volume(signed=True) < 0: bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    bad = sum(not e.is_manifold for e in bm.edges); bm.to_mesh(me); bm.free()
    if bad: print('OPEN', name, bad)
    me.polygons.foreach_set('use_smooth', np.ones(len(me.polygons), bool)); me.update()
    o.modifiers.clear(); o.vertex_groups.clear(); o.data = me; o.location = c; bpy.data.meshes.remove(keep); me.name = name
    bpy.context.view_layer.update(); return o
def rings(rows, closed=False, caps=True):
    """Faces for a stack of equal rings of points."""
    n, m = len(rows[0]), len(rows); f = [((j * n + i), (j * n + (i + 1) % n), ((j + 1) % m * n + (i + 1) % n), ((j + 1) % m * n + i)) for j in range(m - (not closed)) for i in range(n)]
    if caps and not closed: f += [tuple(range(n))[::-1], tuple(range(n * (m - 1), n * m))]
    return np.concatenate(rows), f
class Host:
    """A surface to lay relief on: closest point or ray hit, with interpolated normals."""
    def __init__(s, verts=None, faces=None, obj=None):
        if obj:
            bm = C.evaluated(obj); bm.verts.index_update(); verts = [v.co[:] for v in bm.verts]; faces = [[v.index for v in f.verts] for f in bm.faces]; bm.free()
        s.v = np.asarray(verts, float); s.t = np.array([(f[0], f[i], f[i + 1]) for f in faces for i in range(1, len(f) - 1)])
        a, b, c = (s.v[s.t[:, k]] for k in range(3)); fn = np.cross(b - a, c - a); s.n = np.zeros_like(s.v)
        for k in range(3): np.add.at(s.n, s.t[:, k], fn)
        s.n = unit(s.n); s.tree = BVHTree.FromPolygons(s.v.tolist(), s.t.tolist())
    def smooth(s, p, f):
        a, b, c = s.v[s.t[f]]; e, g, h = b - a, c - a, p - a; d00, d01, d11, d20, d21 = e @ e, e @ g, g @ g, h @ e, h @ g; den = d00 * d11 - d01 * d01
        v, w = ((d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den) if den > 1e-14 else (0, 0)
        return unit((np.array([1 - v - w, v, w]) @ s.n[s.t[f]])[None])[0]
    def near(s, p): h = s.tree.find_nearest(V(p)); q = np.array(h[0]); return q, s.smooth(q, h[2])
    def drop(s, p, n, up=2.5):
        """The surface under p, seen along -n."""
        h = s.tree.ray_cast(V(p + n * up), V(-n), 2.6 * up)
        if h[0] is None or h[1].dot(V(n)) < .2: return s.near(p)
        q = np.array(h[0]); return q, s.smooth(q, h[2])

TOPS = {}           # name of a relief part: (its host, indices of the vertices on its top face, indices at its root)
def strip(name, host, path, half, height=H, root=ROOT, closed=False, across=5, material=None, col='Col_Costume', step=.35, tag=None, r=EDGE, rise=None, calm=6, blunt=False):
    """A band laid along a path on the host. half and height are numbers or functions of (arc, total length). blunt: half-round ends."""
    path = np.asarray(path, float); p = np.concatenate((path, path[:1])) if closed else path; arc = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1)))); L = arc[-1]
    if closed: s = np.linspace(0, L, int(L / step) + 1)[:-1]
    else:
        end = r * (1 - np.cos(np.radians([0, 30, 60, 90]))); end = half * (1 - np.cos(np.radians([7, 13, 20, 28, 37, 47, 58, 70, 80, 90]))) if blunt else np.append(end, r + .04); s = np.concatenate((end, np.linspace(end[-1], L - end[-1], int(L / step) + 2)[1:-1], L - end[::-1]))
    wide = half if callable(half) else (lambda a, b: half); high = height if callable(height) else (lambda a, b: height); at = lambda x: np.array([np.interp(x % L if closed else x, arc, p[:, k]) for k in range(3)])
    base = [host.near(at(x)) for x in s]; norm = np.array([b[1] for b in base]); rows = []; kind = []
    for _ in range(calm):          # one smooth normal per station carries the root, so that its sides cannot cross
        q = np.concatenate((norm[-1:], norm, norm[:1])) if closed else np.concatenate((norm[:1], norm, norm[-1:])); norm = unit(q[:-2] + 2 * q[1:-1] + q[2:])
    for x, (c, _n), n in zip(s, base, norm):
        t = unit((at(x + .25) - at(x - .25) if closed else at(min(x + .25, L)) - at(max(x - .25, 0)))[None])[0]; t = unit((t - n * (t @ n))[None])[0]; side = np.cross(n, t)
        e = r if closed else min(x, L - x); cut = r - sqrt(max(0, r * r - max(0, r - e) ** 2)) if e < r else 0
        w, h = wide(x, L), high(x, L); w, h = w - min(cut, .5 * w), h - min(cut, .5 * h); q = min(r, w * .6, h * .6); pad = min(.03, (w - q) * .3); deep = root(x, L) if callable(root) else root
        prof = [(-w, -deep, 0), (-w, -.06, 1), (-w, h - q - pad * .5, 1)] + [(-w + q * (1 - cos(a)), h - q + q * sin(a), 1) for a in np.radians([0, 30, 60, 90])] + [(x_, h, 2) for x_ in np.linspace(-w + q + pad, w - q - pad, across)]
        prof += [(-v, k, g) for v, k, g in prof[6::-1]]
        if blunt and min(x, L - x) < half - 1e-6:
            # Inside the half-round end the edge distance is radial: place the points by it and round the edge with it.
            e = min(x, L - x); reach = half - e; edge = np.append(r * (1 - np.cos(np.radians([0, 30, 60, 90]))), r + .03); edge = edge * min(1, .9 * e / edge[-1]); vs_ = [sqrt(max(0, (half - d) ** 2 - reach ** 2)) for d in edge]
            lift = lambda v: (lambda d: height - (r - sqrt(max(0, r * r - max(0, r - d) ** 2))))(half - math.hypot(reach, v)); g2 = lambda v: 2 if half - math.hypot(reach, v) >= r else 1
            prof = [(-vs_[0], -deep, 0), (-vs_[0], -.06, 1), (-vs_[0], min(lift(vs_[0]), height - r) - .015, 1)] + [(-v, lift(v), 1) for v in vs_[:4]] + [(v, lift(v), g2(v)) for v in np.linspace(-vs_[4], vs_[4], across)]
            prof += [(-v, k, g) for v, k, g in prof[6::-1]]
        row = []
        for v, k, g in prof:
            S, m = host.drop(c + side * v, n); row.append(S + m * (k + (rise(S) if rise and k > 0 else 0)) if g else S + n * k)
        rows.append(np.array(row)); kind += [g if e >= r or closed or blunt else min(g, 1) for _, _, g in prof]
    vs, f = rings(rows, closed); o = build(name, vs, f, material, col=col); kind = np.array(kind)
    TOPS[name] = (host, np.where(kind == 2)[0], np.where(kind == 0)[0], tag or name); return o

def cross_proto(w, h, b, height, root, r=EDGE, cell=.36):
    """A flat cross with a rounded top edge: vertices (x, z, height) and faces."""
    def cut(a, c): return np.linspace(a, c, max(2, int(round((c - a) / cell)) + 1))
    xs = np.concatenate((cut(-w / 2, -b / 2), cut(-b / 2, b / 2)[1:], cut(b / 2, w / 2)[1:])); zs = np.concatenate((cut(-h / 2, -b / 2), cut(-b / 2, b / 2)[1:], cut(b / 2, h / 2)[1:]))
    bm = bmesh.new(); ids = {}
    def vert(i, j, up):
        if (i, j, up) not in ids: ids[i, j, up] = bm.verts.new((xs[i], zs[j], height if up else -root))
        return ids[i, j, up]
    inside = lambda i, j: 0 <= i < len(xs) - 1 and 0 <= j < len(zs) - 1 and (abs((xs[i] + xs[i + 1]) / 2) < b / 2 or abs((zs[j] + zs[j + 1]) / 2) < b / 2)
    for i in range(len(xs) - 1):
        for j in range(len(zs) - 1):
            if not inside(i, j): continue
            q = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]; bm.faces.new([vert(*a, True) for a in q]); bm.faces.new([vert(*a, False) for a in q[::-1]])
            for (di, dj), (a, c) in zip(((0, -1), (1, 0), (0, 1), (-1, 0)), zip(q, q[1:] + q[:1])):
                if not inside(i + di, j + dj): bm.faces.new([vert(*c, True), vert(*a, True), vert(*a, False), vert(*c, False)])
    bm.normal_update(); top = lambda e: all(v.co.z > height - 1e-6 for v in e.verts)
    rim = [e for e in bm.edges if (top(e) and any(f.normal.z < .5 for f in e.link_faces)) or (abs(e.verts[0].co.z - e.verts[1].co.z) > .1 and e.calc_face_angle(0) > .5)]
    bmesh.ops.bevel(bm, geom=rim, offset=r, offset_type='OFFSET', segments=3, profile=.5, affect='EDGES', clamp_overlap=True)
    bm.verts.index_update(); out = np.array([v.co[:] for v in bm.verts]), [[v.index for v in f.verts] for f in bm.faces]; bm.free(); return out
def cross_frame(o, size, k):
    """Centre and axes of a cross of the generator, from its own vertices."""
    w, h, b = size; xx, zz = [-w / 2, -b / 2, b / 2, w / 2], [-h / 2, -b / 2, b / 2, h / 2]; ids = {}; q = []
    for a, r in [(0, 1), (1, 0), (1, 1), (1, 2), (2, 1)]:
        for i in range(k):
            for j in range(k):
                for dx, dz in [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]:
                    if (a * k + dx, r * k + dz) not in ids: ids[a * k + dx, r * k + dz] = len(q); q.append((1, mix(xx[a], xx[a + 1], dx / k) * G, mix(zz[r], zz[r + 1], dz / k) * G))
    p = local(o); assert len(p) == len(q), o.name; c, x, z = np.linalg.lstsq(np.array(q), p, rcond=None)[0]; return c, unit(x[None])[0], unit(z[None])[0]
def cross(o, host, size, k, grow=1.04, thick=1.14, tag=None, frame=None):
    c, x, z = frame or cross_frame(o, size, k); S, n = host.near(c); x = unit((x - n * (x @ n))[None])[0]; z_ = np.cross(n, x); z = z_ * np.sign(z_ @ z)
    v, f = cross_proto(size[0] * G * grow, size[1] * G * grow, size[2] * G * thick, H, ROOT); P = np.empty_like(v)
    for i, (a, b, h) in enumerate(v): s, m = host.drop(S + x * a + z * b, n); P[i] = s + m * h
    build(o.name, P, f); m = o.modifiers.new('Crisp shading', 'WEIGHTED_NORMAL'); m.keep_sharp = True
    TOPS[o.name] = (host, np.where(v[:, 2] > H - 1e-5)[0], np.where(v[:, 2] < -ROOT + 1e-5)[0], tag)
def numbered(prefix): return sorted((o for o in bpy.data.objects if o.name.startswith(prefix)), key=lambda o: o.name)

# --- Veil trim --------------------------------------------------------------------------------------------
shell = Host(obj=ob('Veil | outer shell')); band = Host(obj=ob('Wimple | porcelain band'))
cross(ob('Wimple | gold cross'), band, (29, 20, 8.7), 3, 1, 1, tag='headband cross')
OFF, TIP, TAPER, FULL, AWAY, FIRST = 5.3, 93.6, 11.5, .6, 3.5, 89.6          # line to rim, height of its tips, taper, half width, line to crosses, height of the first cross
rim = local(ob('Veil | outer shell'))[1:].reshape(-1, 330, 3)[-1]; rim = np.concatenate((rim, rim[:1])); rseg = rim[1:] - rim[:-1]
def from_rim(q):
    """Nearest point of the rim."""
    t = np.clip(((q - rim[:-1]) * rseg).sum(1) / np.maximum((rseg ** 2).sum(1), 1e-12), 0, 1); r = rim[:-1] + rseg * t[:, None]; return r[np.linalg.norm(r - q, axis=1).argmin()]
def along(p): return np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))))
def resample(p, step): a = along(p); u = np.linspace(0, a[-1], int(a[-1] / step) + 1); return np.stack([np.interp(u, a, p[:, k]) for k in range(3)], 1)
def soften(v, step, size):
    n = int(3 * size / step); w = np.exp(-(np.arange(-n, n + 1) * step / size) ** 2); w /= w.sum(); v = v.reshape(len(v), -1); e = np.pad(v, ((n, n), (0, 0)), mode='reflect', reflect_type='odd'); return np.stack([np.convolve(e[:, k], w, 'valid') for k in range(v.shape[1])], 1)
def gold_path(step=.25):
    """A clean curve on the cloth at one distance from the rim. The small pinch of the rim at the crease is averaged out."""
    q = resample(local(ob('Veil | gold piping')).reshape(3, -1, 3)[1], step)
    for _ in range(5):
        r = np.array([from_rim(x) for x in q]); d = np.linalg.norm(q - r, axis=1); q = q + unit(q - r) * soften(OFF - d, step, 5)
        q = soften(q, step, 3.2); q = resample(np.array([shell.near(x)[0] for x in q]), step)
    mid = np.abs(q[:, 0] + 0 * q[:, 2])[len(q) // 3:2 * len(q) // 3].argmin() + len(q) // 3; a = next(i for i in range(mid, -1, -1) if q[i, 2] > TIP) + 1; b = next(i for i in range(mid, len(q)) if q[i, 2] > TIP); return q[a:b]
old = {o.name: cross_frame(o, (15, 18, 4.4), 2) for o in numbered('Veil | embroidered cross')}; before = local(ob('Veil | gold piping')).reshape(3, -1, 3)[1]
line = gold_path(); run = along(line)
def half(s, L): u = min(1, min(s, L - s) / TAPER); return .07 + (FULL - .07) * (1 - (1 - u) ** 1.55)
strip('Veil | gold piping', shell, line, half, lambda s, L: H * (.4 + .6 * float(ease(half(s, L) / .34))), root=.45, col='Col_Veil', tag='veil gold line')
def beside(s):
    """Surface point, direction of the line and direction away from the rim, at the crosses' distance from the line."""
    c = np.array([np.interp(s, run, line[:, k]) for k in range(3)]); t = unit((np.array([np.interp(s + 1.2, run, line[:, k]) - np.interp(s - 1.2, run, line[:, k]) for k in range(3)]))[None])[0]; _, n = shell.near(c); t = unit((t - n * (t @ n))[None])[0]
    w = np.cross(n, t); w *= np.sign(w @ (c - from_rim(c))); q = c + w * AWAY
    for _ in range(4): q, n = shell.near(q); q = q + unit((q - c)[None])[0] * (AWAY - np.linalg.norm(q - c))
    return shell.near(q)[0], t, w
first = min(np.arange(2, 30, .05), key=lambda s: abs(beside(s)[0][2] - FIRST)); last = run[-1] - min(np.arange(2, 30, .05), key=lambda s: abs(beside(run[-1] - s)[0][2] - FIRST))
ss = np.linspace(first, last, 500); own = along(np.array([beside(x)[0] for x in ss]))          # even steps along the crosses' own curve
for i, o in enumerate(numbered('Veil | embroidered cross')):
    c, t, w = beside(float(np.interp(own[-1] * (1 - i / 22 if line[0, 0] > 0 else i / 22), own, ss)))
    # Each cross keeps the small tilt against the line that it had.
    oc, ox, oz = old[o.name]; k = np.linalg.norm(before - oc, axis=1).argmin(); ot = unit((before[min(k + 4, len(before) - 1)] - before[max(k - 4, 0)])[None])[0]; n0 = shell.near(oc)[1]; ot = unit((ot - n0 * (ot @ n0))[None])[0]; ow = np.cross(n0, ot); ow *= np.sign(ow @ (oc - before[k]))
    tilt = np.array((ox @ ot, ox @ ow)); tilt /= np.linalg.norm(tilt); hi = np.array((oz @ ot, oz @ ow)); hi /= np.linalg.norm(hi)
    cross(o, shell, (15, 18, 4.4), 2, 1.0, tag='veil crosses', frame=(c, t * tilt[0] + w * tilt[1], t * hi[0] + w * hi[1]))

# --- Chest: scapular, neckline, welts, lacing -------------------------------------------------------------
def bib(x, z, b=1.3):
    t = max(0, (173 - z) / 68); return np.array((x, -50 - b + 10 * t * t + 15 * t ** 7 + .0032 * x * x, z))
gx, gz = np.linspace(-80, 80, 81), np.linspace(100, 232, 100)
sheet = Host([U(bib(x, z)) for z in gz for x in gx], [(r * 81 + c, r * 81 + c + 1, (r + 1) * 81 + c + 1, (r + 1) * 81 + c) for r in range(99) for c in range(80)])
if sheet.n[0] @ (0, 1, 0) > 0: sheet.n *= -1
def on_bib(x, z):
    """Surface point and outward normal, x and z in mm."""
    e = .4; s = lambda a, c: U(bib(a, c)); x, z = x / G, z / G; n = unit(np.cross(s(x + e, z) - s(x - e, z), s(x, z + e) - s(x, z - e))[None])[0]; return s(x, z), n * (-1 if n[1] > 0 else 1)
side = [(111, 28), (119, 30), (135, 34), (154, 43), (178, 51), (198, 56), (220, 63)]
neckline = [(-38, 238), (-28, 220), (-20, 203), (-9, 195), (0, 193), (12, 197), (26, 215), (36, 236)]
bodice = Host(obj=ob('Bodice'))
def scapular(R=.3, deep=2.2, rows=34, cols=36):
    end = R * np.array([0, .06, .2, .42, .7, 1.]); grid = []; drops = []
    for i in range(cols + 2 * 5 + 1):
        k = i - 5; col, dr = [], []; top = 220.
        for _ in range(40):           # the top of a column follows the neckline at its own x
            w = lookup(side, top)[0] * G; x = -w + end[i] if k < 0 else w - end[cols + 10 - i] if k > cols else mix(-w + R, w - R, k / cols)
            top = mix(top, min(220., lookup(neckline, x / G)[0]), .5)
        low, high = 111 * G, top * G
        for z, e2 in [(low + e, e) for e in end] + [(mix(low + R, high - R, j / rows), R) for j in range(1, rows)] + [(high - e, e) for e in end[::-1]]:
            w = lookup(side, z / G)[0] * G; e1 = end[i] if k < 0 else end[cols + 10 - i] if k > cols else R; x = -w + e1 if k < 0 else w - e1 if k > cols else mix(-w + R, w - R, k / cols)
            q = min(R, sqrt((R - e1) ** 2 + (R - e2) ** 2)); S, n = on_bib(x, z); col.append(S - n * (R - sqrt(R * R - q * q))); dr.append((S, n, z / G))
        grid.append(col); drops.append(dr)
    front = np.array(grid); nc, nr = front.shape[:2]; back = np.empty_like(front); depth = np.empty((nc, nr))
    for i in range(nc):
        for j in range(nr):
            S, n, z = drops[i][j]; k = float(ease((z - 150) / 30)); d = unit((-n * (1 - k) + np.array((0, 1., 0)) * k)[None])[0]; h = bodice.tree.ray_cast(V(S), V(d), 12); depth[i, j] = min(8.5, max(deep, (h[3] if h[0] else 0) + .7)); back[i, j] = d
    for _ in range(6): q = np.pad(depth, 1, mode='edge'); depth = np.maximum(depth, (q[:-2, 1:-1] + q[2:, 1:-1] + q[1:-1, :-2] + q[1:-1, 2:]) / 4)
    for i in range(nc):
        for j in range(nr): back[i, j] = drops[i][j][0] + back[i, j] * depth[i, j]
    return box(front, back), depth
def box(front, back):
    """Closed solid between two equal grids of points."""
    n, m = front.shape[:2]; a = lambda i, j: i * m + j; b = lambda i, j: n * m + i * m + j
    f = [q for i in range(n - 1) for j in range(m - 1) for q in ((a(i, j), a(i + 1, j), a(i + 1, j + 1), a(i, j + 1)), (b(i, j), b(i, j + 1), b(i + 1, j + 1), b(i + 1, j)))]
    edge = [(i, 0) for i in range(n)] + [(n - 1, j) for j in range(1, m)] + [(i, m - 1) for i in range(n - 2, -1, -1)] + [(0, j) for j in range(m - 2, 0, -1)]
    f += [(a(*p), b(*p), b(*q), a(*q)) for p, q in zip(edge, edge[1:] + edge[:1])]; return np.concatenate((front.reshape(-1, 3), back.reshape(-1, 3))), f
(sv, sf), depth = scapular(); build('Front | ivory scapular', sv, sf); print('SCAPULAR depth %.2f to %.2f' % (depth.min(), depth.max()))
# Skin in the neck opening: a solid plug, set .55 mm behind the cloth and running under its edge.
xs = np.linspace(-30, 29, 41); front = np.empty((41, 12, 3)); back = front.copy()
for i, x in enumerate(xs):
    for j in range(12): S, n = on_bib(x * G, mix(lookup(neckline, x)[0] - 4.5, 229, j / 11) * G); front[i, j] = S - n * .55; back[i, j] = S + np.array((0, 3.6, 0))
build('Collar | neckline', *box(front, back))
for s, n in ((-1, 'L'), (1, 'R')):
    path = [on_bib(s * (lookup(side, z)[0] * G - .1), z * G)[0] for z in np.linspace(113.6, 219, 60)]
    strip('Scapular | welt ' + n, sheet, path, .45, root=lambda a, L: 1.72 + .18 * float(ease((a - 2.5) / 3)), across=4, tag='scapular welts', calm=150)
lace_path = lambda s: np.array([on_bib(x * G, (127 + s * 10 * x / 22) * G)[0] for x in np.linspace(-22.5, 22.5, 400)])
under = lace_path(-1)          # the second tape climbs over the first one and keeps the same height above it
over = lambda S: H * float(ease((.575 + .6 - np.linalg.norm(under - S, axis=1).min()) / .58))
strip('Corset | crossing tape 1', sheet, under, .575, tag='lacing, tape 1', step=.2, blunt=True)
strip('Corset | crossing tape 2', sheet, lace_path(1), .575, rise=over, tag='lacing, tape 2', step=.12, across=9, blunt=True)

# --- Bow --------------------------------------------------------------------------------------------------
WING = [(3, 6.2, 168, -64, -45), (9, 8.6, 168, -67, -44), (16, 12.6, 168.2, -70, -43), (25, 17.4, 168.6, -72, -41), (34, 21, 169, -71.6, -38.5), (41.5, 22.8, 169, -69.4, -36.5), (49.5, 22.8, 169, -68, -36)]   # x, half height, centre z, front y, back y
def wing(s, n=72, cap=7.9):
    st = [(x, 1.) for x in np.linspace(3, 41.5, 34)] + [(41.5 + cap * sin(t), cos(t) ** .8) for t in np.radians(np.linspace(6, 86, 13))]; rows = []
    for x, k in st:
        w, zc, yf, yb = lookup(WING, x); out = float(ease((x - 27) / 17)); yc = -56. - 5 * out; row = []
        for a in np.arange(n) * 2 * pi / n:
            f, r = float(spow(sin(a), .86)), float(spow(cos(a), .86)); y = yc - (yc - yf) * r if r > 0 else yc - (yb - yc) * r
            # Folds fan out from the knot and die away before the end of the wing.
            fold = 4.2 * float(ease((x - 4.5) / 9)) * float(ease((34 - x) / 22)) * (math.exp(-((f - .36) / .17) ** 2) + .9 * math.exp(-((f + .30) / .16) ** 2)) * max(0, r) ** .6
            row.append((s * (x + 1.6 * (f * k) ** 2 * float(ease((x - 18) / 22)) - 10 * out * (max(0, -r) * k) ** 1.2), yc + (y - yc) * k + fold * k, zc + w * f * k))
        rows.append(U(row))
    return rings(rows)
for s, n in ((-1, 'L'), (1, 'R')): build('Ribbon | folded wing ' + n, *wing(s))
def oval(c, r, power, n=48, m=30, place=U):
    return rings([place([(c[0] + r[0] * spow(cos(b), power) * spow(cos(a), power), c[1] + r[1] * spow(cos(b), power) * spow(sin(a), power), c[2] + r[2] * spow(sin(b), power)) for a in np.arange(n) * 2 * pi / n]) for b in np.radians(np.linspace(-87, 87, m))])
build('Ribbon | knot', *oval((0, -61.5, 168), (10.6, 15.5, 12.6), .82))

# --- Cuffs: clear of the sleeve, which came through them --------------------------------------------------
for s, n in ((-1, 'L'), (1, 'R')):
    rows = [U([(s * (81 + r * cos(a)), -13 + (z - 30) * .17 + r * sin(a), z - .15 * r * sin(a)) for a in np.arange(64) * 2 * pi / 64]) for z, r in [(40, 26), (41.6, 31.6), (41.2, 33.1), (40.1, 34.2), (38.4, 34.8), (36, 34.9), (30, 34.3), (25, 33.8), (22.6, 33.4), (20.9, 32.5), (19.9, 31), (19.6, 29), (19.6, 24)]]
    build('Cuff ' + n, *rings(rows))

# --- Waist: sash and its two gold seams -------------------------------------------------------------------
def belt(a, u, v):
    w, d = 90 - .38 * u + v, 56 + v; return (-19 - .36 * u + w * spow(cos(a), .91), 100 + u - 12 * sin(a), 159 - .25 * u + d * spow(sin(a), .88))
turn = np.arange(120) * 2 * pi / 120
build('Sash', *rings([U([belt(a, u, v) for a in turn]) for u, v in [(-7.5, -9), (-7.9, -1.5), (-7.8, .4), (-7.3, 1.8), (-6.4, 2.9), (-5.2, 3.4), (-4.4, 3.5), (0, 3.5), (5, 3.5), (10, 3.5), (14.6, 3.5), (15.4, 3.4), (16.5, 2.9), (17.4, 1.8), (17.9, .4), (18, -1.5), (17.6, -9)]]))
sash = Host(obj=ob('Sash'))
for i, u in ((1, -1.8), (2, 11.8)): strip('Waist | gilt seam %d' % i, sash, [U(belt(a, u, 3.5)) for a in np.arange(240) * 2 * pi / 240], .53, closed=True, tag='waist seams')

# --- Skirt, hem line, petticoats --------------------------------------------------------------------------
SKIRT = [(63, -105, 178, 116, 88), (69, -104, 178, 121, 91), (76, -103, 177, 122, 91), (97, -99, 176, 121, 89), (134, -91, 173, 116, 84), (164, -84, 169, 110, 78), (188, -77, 165, 98, 70), (207, -71, 161, 84, 60), (222, -65, 155, 50, 44), (231, -60, 151, 17, 23)]
def skirtpoint(a, z, lift=0, down=0):
    x, y, rx, ry = lookup(SKIRT, z); f = cos(7 * a + .35) * 1.6 + lift; return (x + (rx + f) * cos(a), y + (ry + f) * sin(a), z + 18 * sin(a + .3) - 8 * cos(a - .8) + 5 - down)
rows = [(66, -34), (65, -16)] + [(65 + 7.5 * (1 - sin(t)), -7.5 * (1 - cos(t))) for t in np.radians([90, 75, 60, 45, 30, 15, 0])] + [(z, 0) for z in range(75, 232, 4)]
build('Bell skirt', *rings([U([skirtpoint(a, z, r) for a in np.arange(168) * 2 * pi / 168]) for z, r in rows]))
skirt = Host(obj=ob('Bell skirt'))
for o in numbered('Skirt | gold cross'): cross(o, skirt, (19, 21, 5.1), 3, 1.0, 1.1, tag='skirt crosses')
def above_hem(a, far=2.95):
    """Point of the cloth at a fixed distance from the bottom of the hem, measured along the cloth."""
    q = U([skirtpoint(a, z, r) for z, r in rows[1:] if z < 92]); l = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1)))); l -= l[1]; return np.array([np.interp(far, l, q[:, k]) for k in range(3)])
strip('Skirt | gold hem line', skirt, [above_hem(a) for a in np.arange(360) * 2 * pi / 360], .45, closed=True, material='Gilt embroidery', tag='skirt hem line')
fine = np.arange(2001) * 2 * pi / 2000; around = np.array([U(skirtpoint(a, 65, -10)) for a in fine]); arc = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(around, axis=0), axis=1)))); arc /= arc[-1]
def lace(name, count, shift, centre, notch, lobe, full=12.6, thin=7.0, n=18):
    """A ring of puffed lobes hanging under the hem. The cloth thins to a groove between lobes."""
    rows = []
    for j in range(count * n):
        u = -cos(pi * (j % n) / n); a = float(np.interp(((j // n + (u + 1) / 2 + shift) / count) % 1, arc, fine)); c = sqrt(max(0, 1 - u * u)); T = (thin + (full - thin) * c ** .8) / 2; d = notch + (lobe - notch) * c ** .9; r = min(T, 5.2)
        prof = [(-11, -2.2), (-5, T * .55), (0, T * .9), (max(1.5, (d - r) * .45), T), (d - r, T * .99)] + [(d - r + r * sin(t), T * cos(t)) for t in np.radians([20, 40, 60, 78])] + [(d, 0)]
        rows.append(U([skirtpoint(a, 65, centre + y, x) for x, y in prof] + [skirtpoint(a, 65, centre - y, x) for x, y in prof[-2:0:-1]] + [skirtpoint(a, 65, centre - 3.4, -11)]))
    build(name, *rings(rows, True))
lace('Petticoat | outer lace', 22, 0, -8.8, 7.5, 16.5)
lace('Petticoat | inner lace', 22, .5, -15.8, 17, 26.5)
build('Petticoat | apricot edge', *rings([U([skirtpoint(a, 65, r, d) for a in np.arange(120) * 2 * pi / 120]) for d, r in [(-6, -27), (-5, -22), (0, -19), (9, -18.5), (13, -19.5), (14.5, -23), (14.8, -30)]]))

# --- Skull: sockets sunk into the bone, teeth with open grooves -------------------------------------------
N = unit(np.array([(-.75, -.62, .36)]))[0]; U0 = unit(np.array([(.62, -.75, 0.)]))[0]; Z0 = np.cross(N, U0); Ux, Uz = cos(.43) * U0 - sin(.43) * Z0, sin(.43) * U0 + cos(.43) * Z0
def space(p): p = np.asarray(p, float).reshape(-1, 3); return U(np.array((-175, 118, 157)) + (p[:, :1] * Ux + p[:, 2:] * Uz + p[:, 1:2] * N) * 1.06)
SK = 1.06 * G
def skull(deep=.75):
    """Front half triangulated in the azimuthal plane with the socket loops built in, back half as rings. Returns verts, faces, slots."""
    flat = lambda x, z: (lambda s, t: (math.asin(min(1, s)) * cos(t), math.asin(min(1, s)) * sin(t)))(math.hypot(x / 46, z / 45), math.atan2(z / 45, x / 46))
    def ball(u, v, sink=0):
        ph, t = math.hypot(u, v), math.atan2(v, u); p = np.array((46 * sin(ph) * cos(t), 29 * cos(ph), 45 * sin(ph) * sin(t))); n = unit((p / (46 ** 2, 29 ** 2, 45 ** 2))[None])[0]; return p - n * sink / SK
    verts, sink, faces, slots, holes = [], [], [], [], []; n = 72
    loops = [(.9, 0), (.45, 0), (.13, 0), (.09, .006), (.04, .035), (.008, .075), (0, .12), (-.05, deep - .16), (-.08, deep - .07), (-.15, deep - .015), (-.24, deep), (-.6, deep), (-1.1, deep), (-1.7, deep)]
    for s in (-1, 1):
        cx, cz, rot = 18.6 * s, 2 + 1.2 * s, .23 * s; first = len(verts)
        for e, k in loops:
            for t in np.arange(n) * 2 * pi / n:
                a, b = 13.3 + e / SK, 17 + e / SK; x, z = a * cos(t), b * sin(t); verts.append(flat(cx + x * cos(rot) - z * sin(rot), cz + z * cos(rot) + x * sin(rot))); sink.append(k)
        for j in range(len(loops) - 1):
            for i in range(n): faces.append((first + j * n + i, first + j * n + (i + 1) % n, first + (j + 1) * n + (i + 1) % n, first + (j + 1) * n + i)); slots.append(int(j >= 6))
        verts.append(flat(cx, cz)); sink.append(deep)
        for i in range(n): faces.append((first + (len(loops) - 1) * n + i, first + (len(loops) - 1) * n + (i + 1) % n, len(verts) - 1)); slots.append(1)
        holes.append((first, [verts[first + i] for i in range(n)]))
    m = 112; rim = len(verts); verts += [(pi / 2 * cos(t), pi / 2 * sin(t)) for t in np.arange(m) * 2 * pi / m]; sink += [0] * m; gap = .085; spots = []
    for i in range(1, int(pi / 2 / gap)):
        k = max(6, int(2 * pi * i)); spots += [((i + .0) * gap * cos(2 * pi * j / k + i), i * gap * sin(2 * pi * j / k + i)) for j in range(k)]
    loop = np.array([p for _, h in holes for p in h]); inner = lambda p, h: sum((a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0] for a, b in zip(h, h[1:] + h[:1])) % 2
    spots = [p for p in spots if math.hypot(*p) < pi / 2 - .6 * gap and np.hypot(*(loop - p).T).min() > .045 and not any(inner(p, h) for _, h in holes)]
    ids = [f + i for f, _ in holes for i in range(n)] + list(range(rim, rim + m)) + list(range(len(verts), len(verts) + len(spots))); verts += spots; sink += [0] * len(spots)
    edges = [(q * n + i, q * n + (i + 1) % n) for q in range(2) for i in range(n)] + [(2 * n + i, 2 * n + (i + 1) % m) for i in range(m)]
    r = delaunay_2d_cdt([V(verts[i]) for i in ids], edges, [], 0, 1e-7); new = [ids[o[0]] for o in r[3]]
    for f in r[2]:
        c = np.mean([r[0][i][:] for i in f], axis=0)
        if not any(inner(c, h) for _, h in holes): faces.append([new[i] for i in f]); slots.append(0)
    P = [ball(*v, k) for v, k in zip(verts, sink)]; last = list(range(rim, rim + m))
    for ph in np.linspace(pi / 2, pi, 22)[1:-1]:
        ring = list(range(len(P), len(P) + m)); P += [np.array((46 * sin(ph) * cos(t), 29 * cos(ph), 45 * sin(ph) * sin(t))) for t in np.arange(m) * 2 * pi / m]
        faces += [(last[i], last[(i + 1) % m], ring[(i + 1) % m], ring[i]) for i in range(m)]; slots += [0] * m; last = ring
    faces.append(last); slots.append(0); return space(P), faces, slots
v, f, s = skull(); build('Brooch | skull', v, f, ['Bone china', 'Plum lining'], s)
for n in ('L', 'R'): o = ob('Brooch | eye socket ' + n); me = o.data; bpy.data.objects.remove(o); bpy.data.meshes.remove(me)
for i, x in enumerate((-13, 0, 13)): build('Brooch | tooth %d' % (i + 1), *oval((x, 4, -38 + 1.7 * abs(x / 13)), (8, 14.6, 13.2), .72, place=space))

# --- Feet: every part of the shoe has its own step, and only one of them at a time rests on the floor ------
AXIS = [(271, -200.5), (281, -204), (291, -208), (301, -212), (311, -216), (323, -219), (341, -222)]
SHOE = {'Shoe | upper ': [(270.5, 29, 29), (271.2, 32.6, 32.5), (272.3, 34.6, 34.4), (274, 35.3, 35.1)] + [(t, 35.4, 35.2) for t in range(277, 312, 3)] + [(326, 35.2, 35), (331, 32, 32)],
    'Shoe | piping ': [(279, 32, 32), (280, 36, 36.2), (280.9, 37.2, 37.5), (282.3, 37.7, 38), (285.5, 37.8, 38.1), (288.7, 37.7, 38), (290.1, 37.2, 37.5), (291, 36, 36.2), (292, 32, 32)],
    'Heel | welt ': [(293.5, 32, 32), (294.3, 36.2, 35.8), (295.3, 37.8, 37.4), (297, 38.5, 38), (300, 38.6, 38.1), (302.4, 38.2, 37.8), (303.6, 37, 36.6), (304.2, 35, 35), (305.5, 31, 31)],
    'Heel | sole ': [(304.5, 31, 31), (306, 35, 35), (306.8, 37.2, 36.6), (308.2, 38.8, 37.8), (311, 39.3, 38.2), (320, 39.3, 38.2), (330, 39, 38), (336, 38.2, 37.4), (339.4, 37, 36.2), (341, 35.2, 34.4), (341.3, 33, 32)]}
APART = 1.7         # each shoe moves outward by 0.32 mm, which leaves a clean open gap between the two
for side_, (dx, dy) in (('L', (-APART, 0)), ('R', (84 + APART, -8))):
    for n, prof in SHOE.items():
        rows = []
        for t, w, d in prof:
            x = lookup(AXIS, t)[0]; row = []
            for a in np.arange(72) * 2 * pi / 72:
                k = float(spow(cos(a), .85)); e = float(spow(sin(a), .85)); row.append((x + w * k + dx, t + 5 * k + dy, max(0, 37.3 + (d - .74 * math.exp(-(k / .12) ** 2) * (e > 0)) * e)))
            rows.append(U(row))
        build(n + side_, *rings(rows))
    for t in '12': o = ob('Heel | tread %s%s' % (side_, t)); p = local(o).reshape(5, 25, 3); p[0, :, 1] -= 1.4; p[:, :, 0] += (APART if side_ == 'R' else -APART) * G; put(o, p.reshape(-1, 3))
    # The stocking narrows inside the shoe, and lies flat on the floor along the shin.
    o = ob('Stocking ' + side_); p = local(o).reshape(-1, 52, 3); t = p[:, :, 1].mean(1) / G + 66 - dy; c = p.mean(1, keepdims=True); k = 1 - .085 * ease((t - 255) / 15); k[[0, -1]] *= .8; p = c + (p - c) * k[:, None, None]
    z = p[:, :, 2]; p[:, :, 2] = np.maximum(0, z - .34 * (1 - ease(z / 4))); p[p[:, :, 2] < .012, 2] = 0; put(o, p.reshape(-1, 3))

# --- Parts that almost touched: press them together, so that they fuse instead of leaving a hairline slit ---
def press(parts, targets, reach, amount, clear=()):
    """Vertices of parts that face a target closer than reach move towards it, most where they are closest and not next to the parts in clear."""
    goal = [Host(obj=ob(n)) for n in targets]; keep = [Host(obj=ob(n)) for n in clear]; move = []
    for n in parts:
        o = ob(n); p = local(o); a = np.empty(len(p) * 3, np.float32); o.data.vertices.foreach_get('normal', a); a = a.reshape(-1, 3); m = np.zeros_like(p)
        for i, x in enumerate(p):
            h = min((t.tree.find_nearest(V(x), reach) for t in goal), key=lambda h: h[3] if h[0] else 9)
            if h[0] is None or h[1].dot(V(a[i])) > -.5 or x[2] < 1e-3: continue
            m[i] = a[i] * amount * float(ease(1.15 - h[3] / reach)) * float(ease(x[2] / 1.5)) * float(ease((min([t.tree.find_nearest(V(x))[3] for t in keep] or [9]) - .25) / .5))
        move.append((o, p + m, np.linalg.norm(m, axis=1).max()))
    return move
def fuse(parts, targets, reach, depth=.3, smooth=0):
    """Second pass for what is still closer than reach: goes that far and depth deeper, no further."""
    goal = [Host(obj=ob(n)) for n in targets]
    for n in parts:
        o = ob(n); p = local(o); a = np.empty(len(p) * 3, np.float32); o.data.vertices.foreach_get('normal', a); a = a.reshape(-1, 3); m = np.zeros(len(p))
        for i, x in enumerate(p):
            h = min((t.tree.find_nearest(V(x), reach) for t in goal), key=lambda h: h[3] if h[0] else 9)
            if h[0] is None or h[1].dot(V(a[i])) > -.5 or x[2] < 1e-3: continue
            d = h[3] * (1 if (V(x) - h[0]).dot(h[1]) > 0 else -1); m[i] = max(0, d + depth) * float(ease(1.5 - h[3] / reach)) * float(ease(x[2] / 1.5))
        e = np.array([x.vertices[:] for x in o.data.edges]); n_ = np.bincount(e.ravel(), minlength=len(p))
        for _ in range(smooth): q = np.zeros(len(p)); np.add.at(q, e[:, 0], m[e[:, 1]]); np.add.at(q, e[:, 1], m[e[:, 0]]); m = .5 * m + .5 * q / n_          # no spikes between the lobes
        m[p[:, 2] < 1e-3] = 0
        if m.max() > 0: put(o, p + a * m[:, None]); print('FUSED   %-24s up to %.2f mm' % (n, m.max()))
leg = lambda s: ['Stocking ' + s]          # the shoes stay apart: pressed together they made a ragged seam
for jobs in ([(leg('L'), leg('R'), 1.1, .6), (leg('R'), leg('L'), 1.1, .6)], [(['Bodice'], ['Bob | inner volume'], 1.0, .8, ('Waist | frilled lace', 'Sash')), (['Stocking L', 'Stocking R', 'Knee L', 'Knee R'], ['Petticoat | inner lace'], .7, .45), (['Waist | frilled lace'], ['Bell skirt'], .9, .7)]):
    for o, p, d in [x for j in jobs for x in press(*j)]:
        if d: put(o, p); print('PRESSED %-24s up to %.2f mm' % (o.name, d))

fuse(leg('L'), leg('R'), .5); fuse(['Stocking L', 'Stocking R', 'Knee L', 'Knee R'], ['Petticoat | inner lace'], .75, .35, 8)

# --- Checks -----------------------------------------------------------------------------------------------
DIRS = [V(d).normalized() for d in ((.0137, .0211, 1), (1, .031, .017), (.023, -1, .041))]
def inside(t, p):
    votes = 0
    for d in DIRS:
        n = 0; q = V(p)
        while n < 60:
            h = t.ray_cast(q, d)
            if h[0] is None: break
            n += 1; q = h[0] + d * 1e-4
        votes += n % 2
    return votes > 1
bpy.context.view_layer.update(); trees = {}; box_ = {}
for _, o in C.meshes(): bm = C.evaluated(o); trees[o.name] = BVHTree.FromBMesh(bm); a = np.array([v.co[:] for v in bm.verts]); box_[o.name] = a.min(0), a.max(0), a; bm.free()
def overlap(a, b):
    """Deepest point of either part inside the other, mm."""
    best = 0
    for u, v in ((a, b), (b, a)):
        p = box_[u][2]; lo, hi = box_[v][:2]; p = p[((p > lo) & (p < hi)).all(1)]; p = p[::max(1, len(p) // 2500)]
        for x in p:
            h = trees[v].find_nearest(V(x))
            if h[3] > best and inside(trees[v], x): best = h[3]
    return best
def relief():
    """Height of every top vertex above the real surface under it, and depth of the root."""
    out = {}
    for n, (host, top, root, tag) in TOPS.items():
        on = {'Veil': 'Veil | outer shell', 'Wimp': 'Wimple | porcelain band', 'Cors': 'Front | ivory scapular', 'Scap': 'Front | ivory scapular', 'Wais': 'Sash', 'Skir': 'Bell skirt'}[n[:4]]; p = box_[n][2]; hs = []
        for i in top:
            h = trees[on].find_nearest(V(p[i])); d = h[3]
            if n == 'Corset | crossing tape 2': d = min(d, trees['Corset | crossing tape 1'].find_nearest(V(p[i]))[3])
            if n.startswith('Scap') and h[1].dot(V(host.near(p[i])[1])) < .985: continue          # beside the cloth, not over it
            hs.append(d)
        rs = [max(trees[k].find_nearest(V(p[i]))[3] * (1 if inside(trees[k], p[i]) else -1) for k in ([on, 'Bodice'] if n.startswith('Scap') else [on])) for i in root[::7]]; out.setdefault(tag, [[], []]); out[tag][0] += hs; out[tag][1] += rs
    for tag, (h, r) in out.items(): print('RELIEF %-18s height min %.3f mean %.3f max %.3f   root depth min %.2f mean %.2f   (%d points)' % (tag, min(h), np.mean(h), max(h), min(r), np.mean(r), len(h)))
def near_parallel(far=.4, count=2500):
    """Pairs of exposed surfaces that run side by side closer than far. 'gap' faces the other part across air, 'skin' lies just over or under it."""
    rng = np.random.default_rng(1); found = {}; mine = [o.name for c, o in C.meshes() if c == 'Col_Costume' or o.name in TOPS]
    for a in mine:
        bm = C.evaluated(ob(a)); bmesh.ops.triangulate(bm, faces=bm.faces[:]); ar = np.array([f.calc_area() for f in bm.faces]); ct = np.array([f.calc_center_median()[:] for f in bm.faces]); nn = np.array([f.normal[:] for f in bm.faces]); bm.free()
        pick = rng.choice(len(ar), min(count, 4 * len(ar)), p=ar / ar.sum()); each = ar.sum() / len(pick); others = [b for b in trees if b != a and (box_[b][0] - far < box_[a][1]).all() and (box_[a][0] - far < box_[b][1]).all()]
        for i in pick:
            p, n = ct[i], nn[i]; hits = []
            for b in others:
                h = trees[b].find_nearest(V(p), far)
                if h[0] is None or h[3] < 1e-4: continue
                f = float(h[1].dot(V(n)))
                if abs(f) > .94: hits.append((b, h[3], f, h[0]))
            if not hits or any(inside(trees[b], p) for b in others if ((p > box_[b][0]) & (p < box_[b][1])).all() and b not in [x[0] for x in hits if x[2] > 0]): continue
            for b, d, f, q in hits:
                if f > 0 and not inside(trees[b], p) and (V(p) - q).dot(V(n)) < 0: continue
                k = ('gap' if f < 0 else 'skin', a, b); r = found.setdefault(k, [0, 9, []]); r[0] += each; r[1] = min(r[1], d); r[2].append(p)
    for (k, a, b), (area, d, ps) in sorted(found.items(), key=lambda x: -x[1][0]):
        if area > .6: print('NEAR %-4s %-26s %-26s %6.1f mm2, closest %.2f, around %s' % (k, a, b, area, d, np.median(ps, axis=0).round(1)))
def walls(limit=1.2):
    """Walls thinner than the limit with open air on both sides, and faces of a part that cut through each other. Relief is exempt."""
    for c, o in C.meshes():
        if c == 'Col_Head_Hair' or (c == 'Col_Veil' and o.name not in TOPS): continue
        bm = C.evaluated(o); bmesh.ops.triangulate(bm, faces=bm.faces[:]); bm.faces.ensure_lookup_table(); t = BVHTree.FromBMesh(bm); vs = [{v.index for v in f.verts} for f in bm.faces]
        cut = [a for a, b in t.overlap(t) if a < b and not vs[a] & vs[b]]; near = [b for b in trees if b != o.name and (box_[b][0] < box_[o.name][1]).all() and (box_[o.name][0] < box_[b][1]).all()]
        thin = 0; worst = (9, None)
        for f in bm.faces if o.name not in TOPS else []:
            if f.calc_area() < 1e-6: continue
            p = f.calc_center_median(); h = t.ray_cast(p - f.normal * 2e-3, -f.normal, limit)
            if h[0] is None or any(inside(trees[b], p + f.normal * .01) or inside(trees[b], h[0] + h[1] * .01) for b in near): continue
            thin += f.calc_area(); worst = min(worst, (h[3], tuple(round(x, 1) for x in p)))
        if cut or thin > .05: print('WALL %-26s exposed thin area %.2f mm2, thinnest %s   self-intersections %d %s' % (o.name, thin, worst, len(cut), [round(x, 1) for x in bm.faces[cut[0]].calc_center_median()] if cut else ''))
        bm.free()
relief()
L = run[-1]; turn_ = lambda p: np.degrees(np.arccos(np.clip((unit(p[8:-8:4] - p[:-16:4]) * unit(p[16::4] - p[8:-8:4])).sum(1), -1, 1))) / 2
print('LINE tips %s %s, length %.1f, distance to rim %.2f to %.2f, sharpest bend %.1f deg per mm (within 25 mm of the tips %.1f)' % (line[0].round(1), line[-1].round(1), L, *(lambda d: (min(d), max(d)))([np.linalg.norm(q - from_rim(q)) for q in line]), turn_(line).max(), max(turn_(line[:100]).max(), turn_(line[-100:]).max())))
print('LINE width by distance from the tip %s' % ', '.join('%g: %.2f' % (d, 2 * half(d, L)) for d in (.2, 1, 2, 4, 6, 8, 10, 12)))
mids = np.array([np.mean(box_[o.name][2], axis=0) for o in numbered('Veil | embroidered cross')]); gaps = np.linalg.norm(np.diff(mids, axis=0), axis=1)
print('CROSSES first %s last %s, steps %.2f to %.2f, centre to line %.2f to %.2f' % (mids[0].round(1), mids[-1].round(1), gaps.min(), gaps.max(), *(lambda d: (min(d), max(d)))([np.linalg.norm(line - m, axis=1).min() for m in mids])))
if not FAST:
    walls()
    near_parallel()
    lo = min(b[0][2] for b in box_.values()); hi = max(b[1][2] for b in box_.values()); print('HEIGHT %.3f to %.3f' % (lo, hi))
    for n in ('Hand L', 'Hand R', 'Stocking L', 'Stocking R', 'Shoe | upper L', 'Shoe | upper R', 'Heel | sole L', 'Heel | sole R', 'Knee L', 'Knee R'):
        bm = C.evaluated(ob(n)); print('FLOOR %-16s lowest %.3f  flat area on Z=0 %.1f mm2' % (n, min(v.co.z for v in bm.verts), sum(f.calc_area() for f in bm.faces if all(v.co.z < 1e-3 for v in f.verts)))); bm.free()
    def line(*a): print('FUSE ' + '   '.join('%s + %s %.2f%s' % (x, y, d, '' if d >= .3 else ' <<<') for x, y in a for d in [overlap(x, y)]))
    line(('Neck', 'Bodice'), ('Bodice', 'Bell skirt'), ('Sash', 'Bodice'), ('Sash', 'Bell skirt'), ('Waist | frilled lace', 'Bodice'))
    line(('Front | ivory scapular', 'Bodice'), ('Collar | neckline', 'Front | ivory scapular'), ('Collar | neckline', 'Neck'), ('Ribbon | knot', 'Front | ivory scapular'))
    for s in 'LR':
        line(('Sleeve ' + s, 'Bodice'), ('Cuff ' + s, 'Sleeve ' + s), ('Hand ' + s, 'Cuff ' + s), ('Hand ' + s, 'Sleeve ' + s), ('Ribbon | folded wing ' + s, 'Front | ivory scapular'), ('Ribbon | folded wing ' + s, 'Ribbon | knot'))
        line(('Stocking ' + s, 'Bell skirt'), ('Stocking ' + s, 'Petticoat | inner lace'), ('Stocking ' + s, 'Petticoat | apricot edge'), ('Knee ' + s, 'Stocking ' + s), ('Garter | picot ' + s, 'Knee ' + s), ('Garter | picot ' + s, 'Bell skirt'))
        line(('Shoe | upper ' + s, 'Stocking ' + s), ('Shoe | piping ' + s, 'Shoe | upper ' + s), ('Heel | welt ' + s, 'Shoe | upper ' + s), ('Heel | sole ' + s, 'Shoe | upper ' + s), ('Heel | tread %s1' % s, 'Heel | sole ' + s), ('Heel | tread %s2' % s, 'Heel | sole ' + s))
    line(('Petticoat | outer lace', 'Bell skirt'), ('Petticoat | inner lace', 'Petticoat | outer lace'), ('Petticoat | inner lace', 'Bell skirt'), ('Petticoat | apricot edge', 'Bell skirt'), ('Petticoat | apricot edge', 'Petticoat | inner lace'))
    line(('Brooch | skull', 'Bell skirt'), ('Brooch | tooth 1', 'Brooch | skull'), ('Brooch | tooth 2', 'Brooch | skull'), ('Brooch | tooth 3', 'Brooch | skull'), ('Brooch | tooth 1', 'Brooch | tooth 2'), ('Brooch | tooth 2', 'Brooch | tooth 3'))
    def apart(a, b): return min(trees[b].find_nearest(V(x))[3] for x in box_[a][2])
    crosses = [n for n in TOPS if 'embroidered' in n]; ones = [n for n in TOPS if n.startswith('Skirt | gold cross')]
    print('APART veil crosses to gold line %.2f, skirt crosses to hem line %.2f, skirt crosses to teeth %.2f, lacing to welts %.2f' % (min(apart(n, 'Veil | gold piping') for n in crosses), min(apart(n, 'Skirt | gold hem line') for n in ones),
        min(apart(n, 'Brooch | tooth %d' % i) for n in ones for i in (1, 2, 3)), min(apart('Corset | crossing tape %d' % i, 'Scapular | welt ' + k) for i in (1, 2) for k in 'LR')))
    print('-- with the head and hair (not edited)')
    others = [o.name for _, o in C.meshes('Col_Head_Hair')]
    for a in ('Neck', 'Bodice', 'Front | ivory scapular', 'Bell skirt', 'Sleeve L', 'Sleeve R'):
        r = [(n, overlap(a, n)) for n in others if (box_[a][0] < box_[n][1]).all() and (box_[n][0] < box_[a][1]).all()]; print('HEAD %-24s %s' % (a, ', '.join('%s %.2f' % x for x in r if x[1] > 0)))
    C.guard(json.load(open(os.path.join(C.CHECK, 'step2_fingerprint.json'))), 'Col_Costume', ('Veil | gold piping', 'Veil | embroidered cross', 'Wimple | gold cross'))
C.save_stage('step3_costume.blend')
json.dump(C.fingerprint(), open(os.path.join(C.CHECK, 'step3_fingerprint.json'), 'w'), indent=0)
print('SAVED')
