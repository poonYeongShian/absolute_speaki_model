"""Step 4: hair and face. Opens step3_costume.blend, edits Col_Head_Hair only, writes step4_hair.blend.
    blender --background --python print/scripts/step4_hair.py [-- fast]        fast skips the checks
'Cheeks and chin' is never touched. Expression parts become closed inlays on the same outlines. The locks keep their
outer sheet, except where it is pressed into the headband and ruffles that cover it; the sheet that faces the head moves. Lengths are millimetres, G converts the generator's units."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy, bmesh, json, math, bisect
import numpy as np
from math import sin, cos, pi, sqrt, radians
from mathutils import Vector as V
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt
import common as C

FAST = 'fast' in sys.argv
COL = 'Col_Head_Hair'
C.open_stage('step3_costume.blend')
G = C.GEN
ob = lambda n: bpy.data.objects[n]
ease = lambda x: (lambda t: t * t * (3 - 2 * t))(np.clip(x, 0, 1))
unit = lambda a: a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)
mix = lambda a, b, t: a + (b - a) * t
def local(o):
    """Own vertices in world mm, without modifiers."""
    a = np.empty(len(o.data.vertices) * 3, np.float32); o.data.vertices.foreach_get('co', a); m = np.array(o.matrix_world); return a.reshape(-1, 3).astype(float) @ m[:3, :3].T + m[:3, 3]
def put(o, p):
    m = np.array(o.matrix_world.inverted()); p = p @ m[:3, :3].T + m[:3, 3]; o.data.vertices.foreach_set('co', p.astype(np.float32).ravel()); o.data.update()
def build(name, verts, faces, material, colours=None):
    """Writes a closed mesh in world mm into the named object (created when new), normals outward."""
    o = bpy.data.objects.get(name)
    if not o: o = bpy.data.objects.new(name, bpy.data.meshes.new(name)); bpy.data.collections[COL].objects.link(o)
    keep = o.data; mats = list(keep.materials) or [bpy.data.materials[material]]; verts = np.asarray(verts, float); c = (verts.min(0) + verts.max(0)) / 2
    me = bpy.data.meshes.new('new'); me.from_pydata((verts - c).tolist(), [], [list(map(int, f)) for f in faces])
    for m in mats: me.materials.append(m)
    if colours is not None:
        a = me.color_attributes.new(name='Tint', type='FLOAT_COLOR', domain='POINT'); a.data.foreach_set('color', np.c_[colours, np.ones(len(colours))].astype(np.float32).ravel()); me.color_attributes.active_color = a
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bm.calc_volume(signed=True) < 0: bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    bad = sum(not e.is_manifold for e in bm.edges); bm.to_mesh(me); bm.free()
    if bad: print('OPEN', name, bad)
    me.polygons.foreach_set('use_smooth', np.ones(len(me.polygons), bool)); me.update()
    o.modifiers.clear(); o.data = me; o.matrix_world.identity(); o.location = c; bpy.data.meshes.remove(keep); me.name = name; bpy.context.view_layer.update(); return o
def tree_of(*names):
    """One tree over several closed parts, for distances and rays."""
    vs, fs = [], []
    for n in names:
        bm = C.evaluated(ob(n)); bmesh.ops.triangulate(bm, faces=bm.faces[:]); bm.verts.index_update(); k = len(vs); vs += [v.co[:] for v in bm.verts]; fs += [[v.index + k for v in f.verts] for f in bm.faces]; bm.free()
    return BVHTree.FromPolygons(vs, fs)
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
SKIN = local(ob('Cheeks and chin')).copy()

# --- Face: each painted part becomes a closed inlay -------------------------------------------------------
TILT = .089
SECTIONS = [(210.0, 2, -65, -62, -60), (211, 46, -100, -60, -12), (216, 95, -131, -55, 25), (224, 132, -150, -51, 61), (235, 157, -164, -50, 91), (252, 178, -176, -48, 115), (274, 188, -181, -46, 128), (293, 188, -182, -43, 136),
    (314, 181, -178, -41, 145), (340, 170, -169, -19, 148), (380, 167, -167, -18, 153), (425, 163, -162, -36, 141), (467, 142, -142, -33, 125), (494, 108, -115, -29, 95), (516, 50, -75, -25, 37), (520, 4, -30, -25, -20)]
def lookup(rows, t):
    """The generator's smooth interpolation of a table."""
    i = int(min(max(bisect.bisect_right([r[0] for r in rows], t) - 1, 0), len(rows) - 2))
    a, b, c, d = rows[max(0, i - 1)], rows[i], rows[i + 1], rows[min(len(rows) - 1, i + 2)]
    u = min(1, max(0, (t - b[0]) / (c[0] - b[0]))); s = (c[0] - b[0]) / (c[0] - a[0]); r = (c[0] - b[0]) / (d[0] - b[0]); q = u * u * (3 - 2 * u); v = u * (1 - u)
    return tuple(mix(j, k, q) + v * ((1 - u) * s * (k - h) - u * r * (l - j)) for h, j, k, l in zip(a[1:], b[1:], c[1:], d[1:]))
def front(x, z):
    """The generator's face surface, in its units, before the tilt of the head."""
    e = lambda t: float(ease(t)); rx, yf, yc, yb = lookup(SECTIONS, z); y = yc + (yf - yc) * sqrt(max(0, 1 - (abs(x) / rx) ** (2.34 - .31 * e((z - 295) / 46))))
    y -= 9.0 * math.exp(-((abs(x) - 116) / 52) ** 2 - ((z - 283) / 37) ** 2); y += 5.7 * e((1.17 - ((x + 4) / 23) ** 2 - ((z - 263) / 36) ** 2) * 1.3)
    return y - 2.7 * math.exp(-((x - 3) / 18) ** 2 - ((z - 301) / 9) ** 2)
def head(x, y, z): return np.array((x * cos(TILT) - (z - 320) * sin(TILT) - 4, y - 66, 320 + x * sin(TILT) + (z - 320) * cos(TILT))) * G
def unhead(p):
    """World mm back to the plane of the face: x, z in generator units."""
    x, z = p[:, 0] / G + 4, p[:, 2] / G - 320; return np.stack((x * cos(TILT) + z * sin(TILT), 320 - x * sin(TILT) + z * cos(TILT)), 1)
def face_normal(x, z, e=.6):
    n = np.cross(head(x + e, front(x + e, z), z) - head(x - e, front(x - e, z), z), head(x, front(x, z + e), z + e) - head(x, front(x, z - e), z - e)); n /= np.linalg.norm(n); return n if n[1] < 0 else -n
linear = lambda c: np.array([(i / 255 / 12.92 if i <= .04045 * 255 else ((i / 255 + .055) / 1.055) ** 2.4) for i in bytes.fromhex(c)])
def pink(x, z): t = .14 * float(ease((z - 240) / 40)) + .86 * float(ease((z - 274 + .020 * (x - 1) ** 2) / 6.3)); return mix(linear('FF979C'), linear('A14751'), t)
# start of the name: rings in the old fan, height at the edge and extra height in the middle (both along the normal), depth under the skin.
LAYERS = {'Tear rim': (7, .145, .008, .70), 'Flush': (7, .15, .03, .66), 'Worried brow': (12, .19, .07, .70), 'Brow tail': (12, .15, .01, .70), 'Open smile': (22, .16, .012, .70),
    'Tear ': (7, .278, .008, .90), 'Strawberry': (42, .305, .04, .93), 'Eye |': (18, .415, .03, 1.12), 'Catchlight': (7, .575, .06, 1.36)}          # in the order they are stacked
STEP = .137         # least step between two layers, measured on the real surfaces
EDGE = .05          # radius of the top edge
INLAYS = {}         # name: (points of the top face, points at the root, outline on the top, growth over the old height)
def offset(line, d):
    """Moves a closed polygon inwards by d, with mitred corners of at most twice that length."""
    a = np.roll(line, 1, 0) - line; b = np.roll(line, -1, 0) - line; a, b = unit(a), unit(b); area = np.sum(line[:, 0] * np.roll(line[:, 1], -1) - np.roll(line[:, 0], -1) * line[:, 1]); s = 1 if area > 0 else -1
    n = unit(s * (np.stack((-b[:, 1], b[:, 0]), 1) - np.stack((-a[:, 1], a[:, 0]), 1))); half = np.maximum(.5, np.abs(np.sum(n * np.stack((-b[:, 1], b[:, 0]), 1), 1))); return line + n * (d / half)[:, None]
def spread(p, line):
    """Distance from points to a closed polygon."""
    a, b = line, np.roll(line, -1, 0); d = b - a; t = np.clip(((p[:, None] - a) * d).sum(2) / np.maximum((d * d).sum(1), 1e-12), 0, 1); return np.linalg.norm(p[:, None] - a - d * t[..., None], axis=2).min(1)
def within(p, line):
    a, b = line, np.roll(line, -1, 0); x, y = p[:, :1], p[:, 1:]; c = (a[:, 1] > y) != (b[:, 1] > y); return (c & (x < (b[:, 0] - a[:, 0]) * (y - a[:, 1]) / np.where(c, b[:, 1] - a[:, 1], 1) + a[:, 0])).sum(1) % 2 == 1
def group(n): return 'mouth' if 'smile' in n else 'L' if n in ('Tear rim L', 'Tear L', 'Eye | left in portrait') or n.startswith('Catchlight L') else 'R' if n in ('Tear rim R', 'Tear R', 'Eye | right in portrait') or n.startswith('Catchlight R') else n
def seen(p, n):
    """The outline the old fan showed. Where the drawn line turns back on itself (the ticks of the mouth) the fan also covered the ground towards its centre."""
    line, c = unhead(p[-n:]), unhead(p[:1])[0]; q = line - c; a, b = q, np.roll(q, -1, 0); out = []
    for t in np.sort(np.arctan2(q[:, 1], q[:, 0])):
        for e in (-1e-5, 1e-5):
            d = np.array((cos(t + e), sin(t + e))); u, v = a[:, 0] * d[1] - a[:, 1] * d[0], b[:, 0] * d[1] - b[:, 1] * d[0]; hit = (u > 0) != (v > 0); k = u / np.where(hit, u - v, 1); m = a + (b - a) * k[:, None]; r_ = np.where(hit, m @ d, -1).max(); g = d * r_ + c
            if not out or np.linalg.norm(g - out[-1]) > .12: out.append(g)
    if np.linalg.norm(out[0] - out[-1]) < .12: out.pop()
    full = []          # long straight runs get points in between
    for g, h in zip(out, out[1:] + out[:1]): m = max(1, int(np.linalg.norm(h - g) / 2.4)); full += [g + (h - g) * i / m for i in range(m)]
    return np.array(full)
WALL, STACK = {}, {}          # per group: the direction of the side walls, and the surfaces laid so far
OUTLINE = {o.name: seen(local(o), (len(o.data.vertices) - 1) // next(v[0] for k, v in LAYERS.items() if o.name.startswith(k))) for o in bpy.data.collections[COL].objects if any(o.name.startswith(k) for k in LAYERS)}
for n, q in OUTLINE.items(): WALL.setdefault(group(n), []).append(unit(np.mean([face_normal(x, z) for x, z in q], axis=0)[None])[0])
WALL = {k: unit(np.mean(v, axis=0)[None])[0] for k, v in WALL.items()}
def inlay(o):
    rings_, H, crown, deep = next(v for k, v in LAYERS.items() if o.name.startswith(k)); old = local(o); g_ = group(o.name)
    if o.name in ('Catchlight L2', 'Catchlight R2'): H += STEP; deep += .15          # the small glint overlaps the large one
    n = (len(old) - 1) // rings_; assert n * rings_ + 1 == len(old), o.name; ring_n = n; n = len(OUTLINE[o.name])
    line = OUTLINE[o.name]; was_line = line; q = EDGE / G
    if o.name in ('Catchlight L2', 'Catchlight R2'):          # the two glints only grazed each other: the small one, white on white, reaches a little over the large one
        other = OUTLINE[o.name[:-1] + '1']; d = spread(line, other) * np.where(within(line, other), 1, -1) * G; line = line + (line - offset(line, 1.)) * (.26 / G * ease((d + .3) / .22))[:, None]; was_line = line
    if o.name.startswith('Eye'):          # under a glint that reaches its edge the eye steps back, so that the two walls do not run together
        for k, other in OUTLINE.items():
            if k.startswith('Catchlight') and group(k) == g_: d = np.where(within(line, other), spread(line, other), 0); line = line + (offset(line, 1.) - line) * (1.7 * ease(d / .35))[:, None]
    steps = [(0, 0, EDGE)] + [(1 - cos(a), 0, EDGE * (1 - sin(a))) for a in (pi / 4, pi / 2)]
    loops = [line] + [offset(line, q * s[0]) for s in steps[1:]]; gap = 2.2; lo, hi = line.min(0), line.max(0)
    g = np.stack(np.meshgrid(np.arange(lo[0], hi[0], gap), np.arange(lo[1], hi[1], gap * .866)), 2); g[1::2, :, 0] += gap / 2; g = g.reshape(-1, 2); g = g[within(g, line)]; g = g[spread(g, loops[-1]) > gap * .55] if len(g) else g
    pts = np.concatenate(loops + [g]); edges = [(k * n + i, k * n + (i + 1) % n) for k in range(len(loops)) for i in range(n)]
    v, e, f, vo, _, _ = delaunay_2d_cdt([V(p) for p in pts], edges, [], 1, 1e-7); v = np.array([p[:] for p in v])
    if len(v) != len(pts) or any(len(s) != 1 for s in vo): print('INLAY', o.name, 'merged points', len(pts), len(v))
    first = np.array([s[0] for s in vo]); ring = np.where(first < n * len(loops), first // n, len(loops)); drop = np.array([steps[min(k, len(loops) - 1)][2] for k in ring]); away = spread(v, line); away = away / away.max()
    base = np.array([head(x, front(x, z), z) for x, z in v]); nor = np.array([face_normal(x, z) for x, z in v]); D = WALL[g_]
    rise = (H + crown * (1 - (1 - away) ** 2) - drop) / np.abs(nor[:, 1])
    for i in range(len(v)):
        ys = [h[0].y for t in [FACE] + STACK.get(g_, []) for h in [t.ray_cast(V(base[i] - (0, 4, 0)), V((0, 1, 0)), 8)] if h[0] is not None]; rise[i] = max(rise[i], base[i, 1] - min(ys) + (STEP - drop[i]) / abs(nor[i, 1]))
    top = base + np.array((0, -1, 0)) * rise[:, None]; root = base - D * deep
    f = [list(t) for t in f]; m = len(v); count = {}
    for t in f:
        for a, b in zip(t, t[1:] + t[:1]): count[a, b] = 1
    rim = [(a, b) for a, b in count if (b, a) not in count]
    faces = f + [[i + m for i in t[::-1]] for t in f] + [(b, a, a + m, b + m) for a, b in rim]
    was = np.linalg.norm(old[1:] - [head(x, front(x, z), z) for x, z in unhead(old[1:])], axis=1) * np.abs([face_normal(x, z)[1] for x, z in unhead(old[1:])])
    tint = [pink(x, z) for x, z in v] * 2 if o.name.startswith('Strawberry') else None
    build(o.name, np.concatenate((top, root)), faces, None, tint); md = o.modifiers.new('Crisp shading', 'WEIGHTED_NORMAL'); md.keep_sharp = True; md.weight = 80
    high = (rise + drop / np.abs(nor[:, 1])) * np.abs(nor[:, 1]); INLAYS[o.name] = (np.where(drop < 1e-9)[0], np.arange(m, 2 * m), (was.min(), was.max(), high.min(), high.max()), np.abs(spread(line, was_line)).max() * G); STACK.setdefault(g_, []).append(tree_of(o.name))
FACE = tree_of('Cheeks and chin')
for n in sorted(OUTLINE, key=lambda n: ([n.startswith(k) for k in LAYERS].index(True), n[-1], n)): inlay(ob(n))
assert len(INLAYS) == 24
for k in LAYERS:
    r = [v[2] for n, v in INLAYS.items() if n.startswith(k)]; print('INLAY %-13s %d parts, height along the normal %.3f-%.3f before, %.3f-%.3f now, root %.2f under the skin' % (k, len(r), min(x[0] for x in r), max(x[1] for x in r), min(x[2] for x in r), max(x[3] for x in r), LAYERS[k][3]))

# --- Locks: the outer sheet stays, the sheet behind it moves ----------------------------------------------
def relax(a, n, fixed=None):
    """Smooths a field over a grid of rows and columns."""
    for _ in range(n):
        q = np.pad(a, 1, mode='edge'); b = (q[:-2, 1:-1] + q[2:, 1:-1] + q[1:-1, :-2] + q[1:-1, 2:]) / 4; a = np.maximum(b, a) if fixed is None else np.where(fixed, a, b)
    return a
def normals(F):
    """Inward normal of a sheet, from a smoothed copy so that the grooves do not count."""
    S = F.copy()
    for _ in range(12): S[:, 1:-1] = (S[:, :-2] + 2 * S[:, 1:-1] + S[:, 2:]) / 4
    n = unit(np.cross(np.gradient(S, axis=0), np.gradient(S, axis=1))); return n
def ungroove(F, R, n, carve):
    """The groove of the outer sheet is also a ridge on the inner one, with a knife edge. Turn it into a shallow groove."""
    for s in range(1, n):
        c = 16 * s; a, b = c - 4, c + 4; x = np.array([.11, .066, .036, .016, 0, .016, .036, .066, .11]); u = np.array([-.11, -.066, -.036, -.016, 0, .016, .036, .066, .11]) / .22 + .5
        line = R[:, a:a + 1] * (1 - u)[None, :, None] + R[:, b:b + 1] * u[None, :, None]; into = unit(F[:, a:b + 1] - line); R[:, a:b + 1, :2] = (line + into * (carve[:, None] * np.exp(-(x / .04) ** 2)[None])[..., None])[..., :2]          # heights stay: they shape the notch between two tips
def even(F, n):
    """A copy of a sheet without its grooves, heights unchanged."""
    E = F.copy(); t = np.array([-.11, -.066, -.036, -.016, 0, .016, .036, .066, .11])[None, :, None] / .22 + .5
    for c in range(16, 16 * n, 16): E[:, c - 4:c + 5, :2] = (F[:, c - 4:c - 3] * (1 - t) + F[:, c + 4:c + 5] * t)[..., :2]
    return E
KNOT = [0, .016, .036, .066, .11, .18, .28, .39, .5]; KNOT += [1 - q for q in KNOT[-2:0:-1]]
def thicken(F, R, least):
    """Moves the inner sheet away from the outer one until the wall, without the rounding of its edges and square to itself, is `least` thick."""
    d = R - F; m = unit(d); n_ = (F.shape[1] - 1) // 16; u = np.array([j + t for j in range(n_) for t in KNOT] + [n_]); inset = .34 * np.maximum(0, 1 - np.minimum(u, n_ - u) / .28) ** 3
    b = np.zeros(F.shape[0]); b[:4] = .19, .104, .043, .01; full = np.linalg.norm(d, axis=2) / ((1 - 2 * b)[:, None] * (1 - 2 * inset)[None])
    square = np.clip(np.abs((m * normals(F)).sum(2)), .6, 1); square[:4] = square[4]; square[:, :4] = square[:, 4:5]; square[:, -4:] = square[:, -5:-4]; k = relax(np.maximum(1, least / (square * full)), 2); return F + d * k[..., None], m, k
def reach(P, M, tree, far, sink, where):
    """How far each point must travel along M to end `sink` inside the tree, when it faces it across less than `far`."""
    out = np.zeros(P.shape[:2])
    for i in range(P.shape[0]):
        for j in range(P.shape[1]):
            if not where[i, j]: continue
            p, m = P[i, j], M[i, j]
            if inside(tree, p): out[i, j] = max(0, sink - tree.find_nearest(V(p))[3]); continue
            h = tree.ray_cast(V(p), V(m), far)
            if h[0] is not None and h[1].dot(V(m)) < 0: out[i, j] = h[3] + sink
    return out

def shorten(line, cut, ends=(1, 1)):
    """The same row of points on a line that is `cut` shorter at its ends."""
    q = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1)))); L = q[-1]; t = cut * ends[0] + q * (L - cut * sum(ends)) / L; return np.stack([np.interp(t, q, line[:, c]) for c in range(3)], 1)
def side_lock(tag, s):
    o = ob('Temple | side lock ' + tag); p = local(o) * (s, 1, 1); F, R = p.reshape(2, 37, 33, 3); F, R = F.copy(), R.copy(); z = F[:, 16, 2]
    # The right lock sits .9 mm further in than the left one and only grazed the edge of the headband, which left a ragged line. Its top moves out to the same level.
    if s > 0: out = .85 * ease((z - 76) / 10)[:, None]; F[..., 0] += out; R[..., 0] += out
    raw = R.copy(); ungroove(F, R, 2, np.zeros(37)); was = R.copy()
    # The top of the lock thins out under the headband and the tips thin out downwards: give both a body.
    least = np.interp(z, (30, 36, 42, 74, 84, 95), (2.4, 2.4, 2.4, 2.4, 3.4, 3.6))
    k = ease((z - 85) / 2)[:, None, None]; t = np.linspace(0, 1, 9)[None, :, None]; F[:, 12:21] = mix(F[:, 12:21], F[:, 12:13] * (1 - t) + F[:, 20:21] * t, k)          # the groove ends under the headband
    R, m, push = thicken(F, R, least[:, None] + 1.0 * np.exp(-((np.arange(33) - 16) / 3) ** 2)[None] * ease((39 - z) / 4)[:, None])
    # The inner long edge folded back on itself into a hook. Fill the hook from behind: every point up to column j keeps its x and z, so the lock
    # looks the same from the front, and moves back in y onto a bead of radius r and a straight line from there to the body.
    r = np.interp(z, (30, 36, 74, 84), (.68, .74, .74, .86)); e, j = 3, 15; R[:, :j] = was[:, :j]; R[:, j:, 0] = mix(was[:, j:, 0], R[:, j:, 0], ease((np.arange(j, 33) - j + 1) / 6)); E = R[:, e]; d = R[:, e, :2] - R[:, 0, :2]; d = unit(d + .5 * unit(R[:, 0, :2] - F[:, 0, :2]))
    for _ in range(6): d[1:-1] = unit(d[:-2] + 2 * d[1:-1] + d[2:])
    c = E[:, :2] + np.stack((d[:, 1], -d[:, 0]), 1) * r[:, None]
    for k in range(37):
        J = R[k, j, :2]; v = J - c[k]; a = math.atan2(v[1], v[0]) + math.acos(min(1, r[k] / np.linalg.norm(v))); T = c[k] + r[k] * np.array((cos(a), sin(a)))          # where the line leaves the bead
        x = np.minimum(np.maximum.accumulate(R[k, e + 1:j, 0]), J[0] - .05 * np.arange(j - e - 1, 0, -1)); R[k, e + 1:j, 0] = x
        back = np.where(x < T[0], c[k, 1] + np.sqrt(np.maximum(0, r[k] ** 2 - (x - c[k, 0]) ** 2)), T[1] + (J[1] - T[1]) * (x - T[0]) / max(J[0] - T[0], .05)); fade = np.array([1, 1, 1, 1, 1, 1, .8, .5, .25, .08, 0]); R[k, e + 1:j, 1] += np.maximum(0, back - R[k, e + 1:j, 1]) * mix(fade, 1, float(ease((z[k] - 44) / 8)))          # at the tips the fill ends before the notch
    for _ in range(10):          # an even back, away from the tips
        keep = R.copy(); q = R[:, :, :2].copy(); q[:, 1:-1] = (q[:, :-2] + 2 * q[:, 1:-1] + q[:, 2:]) / 4; q[1:-1] = (q[:-2] + 2 * q[1:-1] + q[2:]) / 4; R[:, e + 5:31, 1] = q[:, e + 5:31, 1]; R[:, j:31, 0] = q[:, j:31, 0]; R[:9] = mix(R[:9], keep[:9], ease((44 - z[:9]) / 5)[:, None, None] * .75)
    # Beside the notch between the two tips the back follows the front sheet, which does not fold.
    E0 = even(F, 2)[:, :, :2]; q = unit(E0[:, 21] - E0[:, 11]); q = np.stack((-q[:, 1], q[:, 0]), 1); gap = np.linalg.norm(R[:, 16, :2] - E0[:, 16], axis=1)
    for _ in range(4): q[1:-1] = unit(q[:-2] + 2 * q[1:-1] + q[2:])
    base = (E0[:, 16] + q * gap[:, None])[:, None]; w = ease((7.5 - np.abs(np.arange(33) - 16)) / 4.5)[None, :, None] * ease((70 - z) / 12)[:, None, None]; R[:, :, :2] = mix(R[:, :, :2], base + .8 * (E0 - E0[:, 16:17]), w)
    # The tips of the front strand keep the taper they had from the side: no point goes further back than the old back edge. What they need in thickness they get in x, towards the body.
    i = np.arange(33); limit = np.interp(raw[..., 2], (29.7, 29.8, 31.2, 32.4, 34.1, 36, 38, 41, 44), (-30.8, -30.6, -28.2, -27.0, -25.7, -24.6, -23.9, -22.9, -22.2)); low = raw.copy(); low[..., 1] = np.where(i < 13, np.maximum(raw[..., 1], np.minimum(R[..., 1], limit)), raw[..., 1]); low[..., 0] -= .75 * ease((i - 4) / 4)
    R = mix(R, low, ease((52 - z) / 14)[:, None, None])
    # The top lies back over the head: there the wall runs along the true normal, so that its end is square.
    n3 = normals(F); n3 *= np.sign((n3 * (R - F)).sum())
    for _ in range(40): q = np.pad(n3, ((1, 1), (1, 1), (0, 0)), mode='edge'); n3 = unit(q[:-2, 1:-1] + q[2:, 1:-1] + q[1:-1, :-2] + q[1:-1, 2:])
    along = unit(F[36] - F[33])[None]; square = ease((np.arange(37) - 29) / 5)[:, None, None]; n3 = unit(n3 - along * (n3 * along).sum(2, keepdims=True) * square)
    across = unit(F[:, 29:30] - F[:, 24:25]); square = ease((np.arange(33) - 25) / 4)[None, :, None]; n3 = unit(n3 - across * (n3 * across).sum(2, keepdims=True) * square)
    u = np.array([a + t for a in range(2) for t in KNOT] + [2]); flat = 2.6 * (1 - .68 * np.maximum(0, 1 - np.minimum(u, 2 - u) / .28) ** 3); w = ease((z - 80) / 7)[:, None, None]; calm = F.copy(); t = np.linspace(0, 1, 11)[None, :, None]; calm[:, 11:22] = F[:, 11:12] * (1 - t) + F[:, 21:22] * t; R = mix(R, calm + n3 * flat[None, :, None], w)
    # Between cheek and hair the back of the lock ran beside the head. Sink it in where that cannot be seen.
    t = ease((np.arange(33) - 5) / 10)[:, None]; n = np.zeros_like(R) + unit(mix(np.array([[-.12, 1, 0]]), np.array([[-.86, .5, 0]]), t))[None]; deep = reach(R * (s, 1, 1), n * (s, 1, 1), HEAD, 5.0, 1.1, (np.arange(33)[None] >= e + 2) & (np.arange(33)[None] < 31) & (z[:, None] > 52) & (z[:, None] < 82)); deep = relax(deep, 2)
    for _ in range(6): q = np.pad(deep, 1, mode='edge'); deep = (q[:-2, 1:-1] + q[2:, 1:-1] + q[1:-1, :-2] + q[1:-1, 2:] + 2 * deep) / 6
    deep *= (ease((np.arange(33) - e) / 3.5) * ease((32 - np.arange(33)) / 3))[None]; R += n * deep[..., None]; print('LOCK', tag, 'wall up to %.2f times as thick, sunk up to %.2f' % (push.max(), deep.max()))
    # From z 90 on everything is out of sight. The lock ends there, square to its own direction.
    along = unit(F[35] - F[33]); along = unit(along * .4 + unit(along.mean(0)[None]) * .6); wall = unit(R[34] - F[34]); wall = unit(wall - along * (wall * along).sum(1, keepdims=True)); R[34] = F[34] + wall * np.linalg.norm(R[34] - F[34], axis=1)[:, None]
    for k, (up, size, cut) in enumerate(((.45, .05, .25), (.9, .2, .9))): d = R[34] - F[34]; F[35 + k], R[35 + k] = shorten(F[34] + d * size, cut, (3, 1)) + along * up, shorten(R[34] - d * size, cut, (3, 1)) + along * up
    put(o, np.concatenate((F.reshape(-1, 3), R.reshape(-1, 3))) * (s, 1, 1))
HEAD = tree_of('Cheeks and chin', 'Bob | inner volume')
for tag, s in (('L', -1), ('R', 1)): side_lock(tag, s)

def curtain():
    o = ob('Train | molded curtain'); p = local(o); F, R = p.reshape(2, 31, 129, 3); F, R = F.copy(), R.copy()
    carve = np.full(31, .3); ungroove(F[:, :97], R[:, :97], 6, carve); ungroove(F[:, 80:], R[:, 80:], 3, carve * 0)
    L = R - F; n = normals(F); n *= np.sign((n * L).sum())
    for _ in range(30): q = np.pad(n, ((1, 1), (1, 1), (0, 0)), mode='edge'); n = unit(q[:-2, 1:-1] + q[2:, 1:-1] + q[1:-1, :-2] + q[1:-1, 2:])
    w = (ease((np.arange(129) - 100) / 14)[None] * ease((F[..., 2] - 22) / 8))[..., None]; R = F + mix(L, n * (L * n).sum(2, keepdims=True), w)
    R, m, push = thicken(F, R, 2.1 + 1.1 * ease((F[..., 2] - 24) / 8))
    E0 = even(F, 8); D = even(R - E0, 8)[10] * np.array([1, 1, 0]); b = np.zeros(31); b[:4] = .19, .104, .043, .01; w = ease((10 - np.arange(31)) / 4)[:, None, None]; R = mix(R, E0 + D[None] * (1 - 2 * b)[:, None, None], w)          # at the floor the back is a shifted copy of the front, so the notches cannot fold
    t = np.linspace(0, 1, 9)[None, :, None]; F[:5, 108:117] = mix(F[:5, 108:117], F[:5, 108:109] * (1 - t) + F[:5, 116:117] * t, .6 * ease((5 - np.arange(5)) / 3)[:, None, None])          # the last groove is shallower at the floor, where the wall is thinnest
    # The front corner of the inner sheet was sharper than a right angle.
    P0, P1, P2 = mix(F[:, 0], R[:, 0], .86), R[:, 0].copy(), R[:, 6].copy()
    for i in range(6): t = i / 6; R[:, i] = P0 * (1 - t) ** 2 + P1 * 2 * t * (1 - t) + P2 * t * t
    for k, cut in ((29, .35), (30, 1.1)): F[k], R[k] = shorten(F[k], cut, (1, 0)), shorten(R[k], cut, (1, 0))          # and its hidden top end
    # The last locks lie on the skirt with a hairline gap under them: let them rest in it.
    i = np.arange(129)[None] * np.ones((31, 1)); deep = reach(R, m, tree_of('Bell skirt', 'Bodice'), 1.3, .5, (i > 84) & (F[..., 2] > 14)); deep = relax(relax(deep, 2), 3, np.zeros_like(deep, bool)); R += m * deep[..., None]
    q = np.concatenate((F.reshape(-1, 3), R.reshape(-1, 3))); z = q[:, 2]; q[:, 2] = np.maximum(0, z - .22 * (1 - ease(z / 3))); q[q[:, 2] < .012, 2] = 0; put(o, q); print('CURTAIN wall up to %.2f times as thick, rests up to %.2f deeper on the skirt' % (push.max(), deep.max()))
curtain()

# --- Cowlick: a round tip ---------------------------------------------------------------------------------
def cowlick(r=.66):
    o = ob('Little cowlick'); p = local(o).reshape(25, 24, 3); c = p.mean(1); a = c[18]; t = unit((c[24] + (.02, .02, .06) - a)[None])[0]; L = np.linalg.norm(c[24] + (.02, .02, .06) - a); d = p[18] - a; wide = np.linalg.norm(d, axis=1)
    p[:9] += np.array((-.35, .94, 0)) * .62 * ease((8 - np.arange(9)) / 5)[:, None, None]          # its root lay skin-deep on the fringe
    turn = [(L - r) * .3, (L - r) * .65, L - r] + [L - r + r * sin(x) for x in (.6, 1.1, 1.45)]; size = [mix(wide, r, .42), mix(wide, r, .78), wide * 0 + r] + [wide * 0 + r * cos(x) for x in (.6, 1.1, 1.45)]
    for k, (s, w) in enumerate(zip(turn, size)): e = float(ease((k + 1) / 3)); q = unit(d - t * (d @ t)[:, None] * e); p[19 + k] = a + t * s + q * w[:, None]
    put(o, p.reshape(-1, 3))
cowlick()

# --- Fringe: square back corners, and a floor in the narrow cuts ------------------------------------------
def fringe():
    o = ob('Fringe | molded bangs'); p = local(o) / G + (0, 66, 0); us = (0, .034, .13, .34, .62, .87, .966, 1); ts = (0, .052, .2, .42, .64, .84, 1, 1.1, 1.25, 1.43, 1.62, 1.81, 2); at = []; left = {}; right = {}; prev = None
    tips = [(-174, 377, -141, 375), (-137, 377, -101, 378), (-76, 383, -27, 388), (-16, 397, 22, 401), (49, 399, 90, 402), (93, 400, 120, 399), (125, 392, 162, 389)]; relief = [(1.3, 0, 0), (2, 0, -11), (2.8, 10, 0), (1.3, 0, -10), (2.4, 10, 0), (1.4, 0, 0), (1.8, 0, 0)]
    for j in range(7):
        now = []
        for k, t in enumerate(ts):
            for u in us:
                if not u and j and t >= 1: i = prev[k]
                else: i = len(at); at.append((j, k, t, u))
                if not u: left[j, k] = i
            now.append(i); right[j, k] = i
        prev = now
    n = len(at); e = lambda x: float(ease(x)); assert len(p) > 2 * n and abs(p[left[1, 0], 0] - (-137 + 1.35)) < .1, (len(p), n)
    back = p[n:2 * n].copy()
    for i, (j, k, t, u) in enumerate(at):
        x, y, z = p[i]; bulge, bl, br = relief[j]; corner = math.exp(-(min(u, 1 - u) / .043) ** 2); groove = (2.8 + 4.5 * e((t - .68) / .4)) * corner
        if j + round(u) in (2, 4): groove += 10 * math.exp(-((t - 1) / .34) ** 2) * corner ** .3
        y -= (1 - e((t - 1.03) / .78)) * (groove - bulge * 4 * u * (1 - u)) + 2.4 * (k == 0); a = x + 9; slope = .0043 * a + 1.52e-7 * a ** 3; s = np.array((-slope, 1)) / sqrt(1 + slope * slope) * 57; w = e((abs(a) - 70) / 80)
        y -= (2.5 * math.exp(-(min(u, 1 - u) / .1) ** 2) + 5 * math.exp(-(min(u, 1 - u) / .24) ** 2)) * min(1, .45 + k / 4) * (1 - e((t - 1.03) / .78)); back[i] = (x + mix(-.18 * a + mix(bl, br, u) * max(0, 1 - t), s[0], w), y + mix(57, s[1], w), z)
    p[n:2 * n] = back; put(o, (p - (0, 66, 0)) * G)
    # A wedge behind every cut that is narrower than .45 mm. Its face lies just under the edges of the cut, its sides are sunk into the bangs.
    W = lambda q: (q - (0, 66, 0)) * G
    for j in range(1, 7):
        t = np.array(ts[:7]); A = np.array([p[right[j - 1, k]] for k in range(7)]); B = np.array([p[left[j, k]] for k in range(7)]); Ab = np.array([back[right[j - 1, k]] for k in range(7)]); Bb = np.array([back[left[j, k]] for k in range(7)])
        tt = np.linspace(0, 1, 60); I = lambda Q: np.stack([np.interp(tt, t, Q[:, c]) for c in range(3)], 1); A, B, Ab, Bb = map(I, (A, B, Ab, Bb)); gap = np.linalg.norm(A - B, axis=1) * G; tip = max(A[0, 2], B[0, 2]); ok = (gap < .62) & (np.minimum(A[:, 2], B[:, 2]) * G > tip * G + .9)
        if not ok.any(): print('CUT', j, 'no floor'); continue
        start = np.where(ok)[0][0]; A, B, Ab, Bb = A[start:], B[start:], Ab[start:], Bb[start:]; M = (A + B) / 2; into = unit(unit(Ab - A).mean(0) + unit(Bb - B).mean(0)); into[2] = 0; into = unit(into[None])[0]; across = np.array((-into[1], into[0], 0))
        side = np.concatenate((A @ across, B @ across)); deep = max((A @ into).max(), (B @ into).max()) + .35 / G; x0, x1 = side.min() - .9 / G, side.max() + .9 / G; grid, rear = [], []
        turn = np.linspace(0, pi / 2, 7)[:-1]; R_ = 2.6 / G; low = M[0, 2] - .5 / G          # the lower end curves back into the cut until it is lost behind the hair
        for z, back_ in [(low + .9 * R_ * (1 - cos(a)), R_ * (1 - sin(a))) for a in turn] + [(q, 0) for q in np.linspace(low + R_ * .9, max(M[-1, 2] + 1.2 / G, low + R_ * .9 + 1.4 / G), 4)]:
            f = [across * x + into * (deep + back_) + (0, 0, z) for x in np.linspace(x0, x1, 4)]; grid.append([W(v) for v in f]); rear.append([W(v + into * (5.8 / G - back_)) for v in f])
        grid, rear = np.array(grid), np.array(rear); build('Core | fringe floor %d' % j, *slab_of(grid, rear), 'Vanilla'); print('CUT', j, 'floor from z %.1f to %.1f, cut %.2f wide at its lower end' % (grid[0, 1, 2], grid[-1, 1, 2], gap[start]))
def slab_of(front_, back_):
    """Closed solid between two equal grids of points."""
    n, m = front_.shape[:2]; a = lambda i, j: i * m + j; b = lambda i, j: n * m + i * m + j
    f = [q for i in range(n - 1) for j in range(m - 1) for q in ((a(i, j), a(i + 1, j), a(i + 1, j + 1), a(i, j + 1)), (b(i, j), b(i, j + 1), b(i + 1, j + 1), b(i + 1, j)))]
    edge = [(i, 0) for i in range(n)] + [(n - 1, j) for j in range(1, m)] + [(i, m - 1) for i in range(n - 2, -1, -1)] + [(0, j) for j in range(m - 2, 0, -1)]
    f += [(a(*p), b(*p), b(*q), a(*q)) for p, q in zip(edge, edge[1:] + edge[:1])]; return np.concatenate((front_.reshape(-1, 3), back_.reshape(-1, 3))), f
fringe()

# --- Surfaces that ran side by side ------------------------------------------------------------------------
def drift(o, want, rounds=5):
    """Moves vertices along their normals by `want`, spread softly over the neighbours."""
    p = local(o); a = np.empty(len(p) * 3, np.float32); o.data.vertices.foreach_get('normal', a); a = a.reshape(-1, 3); e = np.empty(len(o.data.edges) * 2, np.int32); o.data.edges.foreach_get('vertices', e); e = e.reshape(-1, 2); d = want.copy(); count = np.bincount(e.ravel(), minlength=len(p))
    for _ in range(rounds): q = np.bincount(e[:, 0], d[e[:, 1]], len(p)) + np.bincount(e[:, 1], d[e[:, 0]], len(p)); q = q / np.maximum(count, 1); d = np.where(np.abs(d) >= np.abs(q), d, q)
    put(o, p + a * d[:, None]); return np.abs(d).max()
def normals_of(o): a = np.empty(len(o.data.vertices) * 3, np.float32); o.data.vertices.foreach_get('normal', a); return a.reshape(-1, 3).astype(float)
def press(name, targets, reach_=.5, sink=.35, where=lambda p: True, outer=False):
    """Vertices that face a target across a hairline gap, or barely touch it, move into it. They lie behind that target, out of sight."""
    o = ob(name); p = local(o); n = normals_of(o); d = np.zeros(len(p)); goal = [(tree_of(t), *box(t)) for t in targets]
    for i, x in enumerate(p[:len(p) // 2] if outer else p):
        if not where(x): continue
        for t, lo, hi in goal:
            if ((x < lo - 1) | (x > hi + 1)).any(): continue
            h = t.find_nearest(V(x), reach_ + .5)
            if h[0] is None: continue
            k = h[1].dot(V(n[i]))
            if inside(t, x): d[i] = max(d[i], sink - h[3] if k < -.5 else 0)
            elif k < -.5: d[i] = max(d[i], (h[3] + sink) * float(ease((reach_ + .5 - h[3]) / .5)))
    print('PRESSED %-24s into %-34s up to %.2f mm, %d vertices' % (name, ', '.join(targets)[:34], drift(o, d), (d > 0).sum()))
def duck(name, covers, band=.5, where=lambda p: True):
    """Vertices that run just over or just under a cover of the same colour move `band` below it."""
    o = ob(name); p = local(o); n = normals_of(o); d = np.zeros(len(p)); goal = [(tree_of(t), *box(t)) for t in covers]
    for i, x in enumerate(p):
        if not where(x): continue
        for t, lo, hi in goal:
            if ((x < lo - 1) | (x > hi + 1)).any(): continue
            h = t.find_nearest(V(x), band + .5)
            if h[0] is None or h[1].dot(V(n[i])) < .8: continue
            high = h[3] if not inside(t, x) else -h[3]
            if high > -band: d[i] = min(d[i], -(high + band) * float(ease((band + .5 - high) / .5)))
    print('DUCKED  %-24s under %-33s up to %.2f mm, %d vertices' % (name, ', '.join(covers)[:33], drift(o, d, 2), (d < 0).sum()))
def box(n): p = np.array([v[:] for v in ob(n).bound_box]) @ np.array(ob(n).matrix_world)[:3, :3].T + np.array(ob(n).matrix_world)[:3, 3]; return p.min(0), p.max(0)
RUFFLES = {t: [n for n in ('Veil | ruffle petal %s%02d' % (t, i) for i in range(1, 6)) if n in bpy.data.objects] for t in 'LR'}          # the number of the first ruffle depends on step 2
for tag in 'LR': press('Temple | side lock ' + tag, ['Wimple | porcelain band'] + RUFFLES[tag], outer=True, where=lambda p: p[2] < 89.5)
press('Bob | inner volume', ['Wimple | porcelain band'])
press('Bob | inner volume', ['Temple | side lock R'], where=lambda p: p[0] > 28 and p[1] < -18 and 74 < p[2] < 90)
duck('Bob | inner volume', ['Train | molded curtain'], where=lambda p: p[0] > 20)
duck('Bob | inner volume', ['Temple | side lock L', 'Temple | side lock R'], band=.6, where=lambda p: p[2] > 70)
duck('Bob | inner volume', ['Cheeks and chin'], band=.55, where=lambda p: p[2] < 46)

# --- Finer meshes where flat facets showed ---------------------------------------------------------------
def between(a, b, c, d):
    """Midpoint of b and c on a smooth curve through a, b, c, d (centripetal, so uneven spacing cannot overshoot)."""
    h = lambda p, q: np.maximum(np.linalg.norm(q - p, axis=-1, keepdims=True), 1e-6) ** .5; x, y, z_ = h(a, b), h(b, c), h(c, d); u = (b - a) / x - (c - a) / (x + y) + (c - b) / y; v = (c - b) / y - (d - b) / (y + z_) + (d - c) / z_; return (b + c) / 2 + (u - v) * y / 8
def finer(P, loop=False):
    """Doubles the rows of a grid of points. The old points stay where they are."""
    Q = np.concatenate((P[-1:], P, P[:2])) if loop else np.concatenate((2 * P[:1] - P[1:2], P, 2 * P[-1:] - P[-2:-1])); M = between(Q[:-3], Q[1:-2], Q[2:-1], Q[3:]); n = len(P); out = np.empty((2 * n - (not loop),) + P.shape[1:]); out[::2] = P; out[1::2] = M; return out
def finer_lock(name):
    o = ob(name); sheets = [finer(finer(P).swapaxes(0, 1)).swapaxes(0, 1) for P in local(o).reshape(2, 37, 33, 3)]; F, R = sheets; m, n = F.shape[:2]; rim = [(0, i) for i in range(n)] + [(k, n - 1) for k in range(1, m)] + [(m - 1, i) for i in range(n - 2, -1, -1)] + [(k, 0) for k in range(m - 2, 0, -1)]
    a = tuple(np.array(rim).T); b = (np.clip(a[0], 1, m - 2), np.clip(a[1], 1, n - 2)); mid = between(F[b], F[a], R[a], R[b]); c = m * n; L = len(rim); idx = lambda q: q[0] * n + q[1]
    f = [(k * n + i, k * n + i + 1, (k + 1) * n + i + 1, (k + 1) * n + i) for k in range(m - 1) for i in range(n - 1)]; f += [tuple(x + c for x in q[::-1]) for q in f]
    for j in range(L): g = (j + 1) % L; p, q = idx(rim[j]), idx(rim[g]); f += [(q, p, 2 * c + j, 2 * c + g), (2 * c + g, 2 * c + j, p + c, q + c)]
    build(name, np.concatenate((F.reshape(-1, 3), R.reshape(-1, 3), mid)), f, None)
def finer_cowlick():
    p = finer(finer(local(ob('Little cowlick')).reshape(25, 24, 3)).swapaxes(0, 1), True).swapaxes(0, 1); m, n = p.shape[:2]
    f = [(k * n + i, k * n + (i + 1) % n, (k + 1) * n + (i + 1) % n, (k + 1) * n + i) for k in range(m - 1) for i in range(n)] + [tuple(range(n))[::-1], tuple(range(n * (m - 1), n * m))]; build('Little cowlick', p.reshape(-1, 3), f, None)
for t in 'LR': finer_lock('Temple | side lock ' + t)
finer_cowlick()

# --- Hidden filler ----------------------------------------------------------------------------------------
def pill(name, c, r, material, n=24, m=14):
    """An ellipsoid that lies wholly inside other parts."""
    a = np.linspace(0, 2 * pi, n, endpoint=False); rows = [np.array(c) + np.stack((np.cos(a) * cos(b), np.sin(a) * cos(b), 0 * a + sin(b)), 1) * r for b in np.linspace(-pi / 2, pi / 2, m + 1)[1:-1]]; k = len(rows)
    v = np.concatenate(rows + [[np.array(c) - (0, 0, r[2])], [np.array(c) + (0, 0, r[2])]]); f = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(k - 1) for i in range(n)]
    f += [(k * n, (i + 1) % n, i) for i in range(n)] + [(k * n + 1, (k - 1) * n + i, (k - 1) * n + (i + 1) % n) for i in range(n)]; build(name, v, f, material); CORES.append(name)
CORES = []
pill('Core | sleeve seat R', (13.5, -11.3, 41.6), (2.7, 2.5, 1.7), 'Butter silk')
pill('Core | temple fill L', (-30.0, -24.9, 84.5), (2.1, 2.2, 3.1), 'Butter silk')
pill('Core | temple fill R', (29.6, -25.8, 84.4), (2.3, 2.3, 3.3), 'Butter silk')

# --- Checks -----------------------------------------------------------------------------------------------
bpy.context.view_layer.update(); trees = {}; box_ = {}; MESH = {}; SHUT = {}
def load():
    for d in (trees, box_, MESH, SHUT): d.clear()
    for _, o in C.meshes():
        bm = C.evaluated(o); bmesh.ops.triangulate(bm, faces=bm.faces[:]); bm.verts.index_update(); a = np.array([v.co[:] for v in bm.verts]); trees[o.name] = BVHTree.FromBMesh(bm); box_[o.name] = a.min(0), a.max(0), a; MESH[o.name] = a, np.array([[v.index for v in f.verts] for f in bm.faces]); SHUT[o.name] = all(e.is_manifold for e in bm.edges); bm.free()
def overlap(a, b):
    """Deepest point of either part inside the other, mm."""
    best = 0
    for u, v in ((a, b), (b, a)):
        p = box_[u][2]; lo, hi = box_[v][:2]; p = p[((p > lo) & (p < hi)).all(1)]; p = p[::max(1, len(p) // 2500)]
        for x in p:
            h = trees[v].find_nearest(V(x))
            if h[3] > best and inside(trees[v], x): best = h[3]
    return best
HAIR = lambda: sorted(o.name for o in bpy.data.collections[COL].objects)
def near_parallel(far=.4, count=5000):
    """Pairs of exposed surfaces that run side by side closer than far. 'gap' faces the other part across air, 'skin' lies just over or under it."""
    found = {}; mine = set(HAIR())
    for a in HAIR():
        v, f = MESH[a]; p, q, r = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]; n = np.cross(q - p, r - p); area = np.linalg.norm(n, axis=1) / 2; n = unit(n); mid = (p + q + r) / 3; rng = np.random.default_rng(1); pick = rng.choice(len(f), min(count, len(f)), p=area / area.sum()); each = area.sum() / len(pick)
        others = [b for b in trees if b != a and (box_[b][0] - far < box_[a][1]).all() and (box_[a][0] - far < box_[b][1]).all()]
        for i in pick:
            P, N = mid[i], n[i]; hits = []
            for b in others:
                if ((P < box_[b][0] - far) | (P > box_[b][1] + far)).any(): continue
                h = trees[b].find_nearest(V(P), far)
                if h[0] is None or h[3] < 1e-4: continue
                k = float(h[1].dot(V(N)))
                if abs(k) > .94: hits.append((b, h[3], k, h[0]))
            if not hits or any(inside(trees[b], P) for b in others if ((P > box_[b][0]) & (P < box_[b][1])).all() and b not in [x[0] for x in hits if x[2] > 0]): continue
            for b, d, k, q_ in hits:
                if a in INLAYS and (b in INLAYS or b == 'Cheeks and chin') or b in INLAYS and a == 'Cheeks and chin': continue          # the relief has its own table
                if k > 0 and not inside(trees[b], P) and (V(P) - q_).dot(V(N)) < 0: continue
                e = found.setdefault(('gap' if k < 0 else 'skin', a, b), [0, 9, []]); e[0] += each; e[1] = min(e[1], d); e[2].append(P)
    for (k, a, b), (area, d, ps) in sorted(found.items(), key=lambda x: -x[1][0]):
        if area > .5: print('NEAR %-4s %-24s %-24s %5.1f mm2, closest %.2f, around %s spread %s' % (k, a, b, area, d, np.median(ps, axis=0).round(1), np.ptp(ps, axis=0).round(1)))
LO, HI = np.array([-56, -54, -1.6]) + .0137, np.array([56, 62, 112.])
def solid(v, f, H, N):
    """Grid cells with winding > 0, in the part's own window."""
    a = np.maximum(np.floor((v.min(0) - LO) / H).astype(int) - 1, 0); b = np.minimum(np.ceil((v.max(0) - LO) / H).astype(int) + 2, N); n = b - a; g = (v - LO) / H - a; W = np.zeros((n[0], n[1], n[2] + 1), np.int16)
    p = g[f]; x0, x1 = np.ceil(p[:, :, 0].min(1)).astype(int), np.floor(p[:, :, 0].max(1)).astype(int); y0, y1 = np.ceil(p[:, :, 1].min(1)).astype(int), np.floor(p[:, :, 1].max(1)).astype(int); k = np.maximum(0, x1 - x0 + 1) * np.maximum(0, y1 - y0 + 1)
    i = np.repeat(np.arange(len(f)), k); off = np.arange(k.sum()) - np.repeat(np.cumsum(k) - k, k); wy = np.maximum(1, y1 - y0 + 1)[i]; X, Y = x0[i] + off // wy, y0[i] + off % wy; A, B, D = p[i, 0], p[i, 1], p[i, 2]
    d = (B[:, 0] - A[:, 0]) * (D[:, 1] - A[:, 1]) - (D[:, 0] - A[:, 0]) * (B[:, 1] - A[:, 1]); ok = np.abs(d) > 1e-12; d = np.where(ok, d, 1); u = ((X - A[:, 0]) * (D[:, 1] - A[:, 1]) - (D[:, 0] - A[:, 0]) * (Y - A[:, 1])) / d; w = ((B[:, 0] - A[:, 0]) * (Y - A[:, 1]) - (X - A[:, 0]) * (B[:, 1] - A[:, 1])) / d
    ok &= (u >= 0) & (w >= 0) & (u + w <= 1); z = A[:, 2] + u * (B[:, 2] - A[:, 2]) + w * (D[:, 2] - A[:, 2]); np.add.at(W, (X[ok], Y[ok], np.clip(np.ceil(z[ok]).astype(int), 0, n[2])), np.where(d[ok] > 0, -1, 1)); return a, np.cumsum(W, 2)[:, :, :-1] > 0
def pockets(H=.4):
    """Air inside the union of all parts that a flood from outside cannot reach."""
    N = np.ceil((HI - LO) / H).astype(int); S = np.zeros(N, bool)
    for n, (v, f) in MESH.items():
        if SHUT[n]: a, w = solid(v, f, H, N); S[a[0]:a[0] + w.shape[0], a[1]:a[1] + w.shape[1], a[2]:a[2] + w.shape[2]] |= w
    d = np.diff(np.pad(~S, ((0, 0), (0, 0), (1, 1))).astype(np.int8), axis=2); st, en = np.argwhere(d == 1), np.argwhere(d == -1); ln = en[:, 2] - st[:, 2]; nx, ny = N[:2]; col = st[:, 0] * ny + st[:, 1]; first = np.searchsorted(col, np.arange(nx * ny + 1)); P = []
    for dx, dy in ((1, 0), (0, 1)):
        x, y = st[:, 0] + dx, st[:, 1] + dy; i = np.where((x < nx) & (y < ny))[0]; c = x[i] * ny + y[i]; m = first[c + 1] - first[c]; a = np.repeat(i, m); b = np.repeat(first[c], m) + np.arange(m.sum()) - np.repeat(np.cumsum(m) - m, m); t = (st[a, 2] < en[b, 2]) & (st[b, 2] < en[a, 2]); P.append(np.stack((a[t], b[t]), 1))
    P = np.concatenate(P); lab = np.arange(len(st))
    while True:          # runs of air that touch share the lowest label
        m = np.minimum(lab[P[:, 0]], lab[P[:, 1]]); new = lab.copy()
        for q in (lab[P[:, 0]], lab[P[:, 1]], P[:, 0], P[:, 1]): np.minimum.at(new, q, m)
        while not (new[new] == new).all(): new = new[new]
        if (new == lab).all(): break
        lab = new
    out = []
    for l in np.unique(lab[lab != lab[0]]):
        m = lab == l; k = ln[m]; c = np.array([(st[m, 0] * k).sum(), (st[m, 1] * k).sum(), ((st[m, 2] + k / 2) * k).sum()]) / k.sum() * H + LO; out.append((k.sum() * H ** 3, c))
    out.sort(key=lambda x: -x[0]); print('POCKETS at %.2f mm grid: %d over 1 mm3, %d smaller (%.1f mm3 together), solid %.0f mm3' % (H, sum(v > 1 for v, _ in out), sum(v <= 1 for v, _ in out), sum(v for v, _ in out if v <= 1), S.sum() * H ** 3))
    for v, c in out:
        if v > .6: print('   pocket %.2f mm3 at %s, beside %s' % (v, c.round(1), ', '.join('%s %.2f' % (n, d) for d, n in sorted((trees[n].find_nearest(V(c))[3], n) for n in trees if SHUT[n])[:4])))
def relief():
    """Height of every layer over what lies under it, along the normal, and depth of its root."""
    face = trees['Cheeks and chin']; Y = V((0, 1, 0)); start = lambda n, i: V(MESH_V[n][i])
    MESH_V = {n: local(ob(n)) for n in INLAYS}
    def step(up, low):
        t = face if low == 'Cheeks and chin' else trees[low]; out = []
        for i in INLAYS[up][0]:
            h = t.ray_cast(start(up, i), Y, 1.5)
            k = face.find_nearest(start(up, i))[1]
            if h[0] is not None and h[1].dot(k) > .97: out.append(h[3] * -k.y)
            elif h[0] is None and inside(t, start(up, i)): out.append(-t.find_nearest(start(up, i))[3])
        return out
    stacks = [('Tear rim L', 'Cheeks and chin'), ('Tear rim R', 'Cheeks and chin'), ('Tear L', 'Tear rim L'), ('Tear R', 'Tear rim R')] + [('Eye | %s in portrait' % a, b) for a, t in (('left', 'L'), ('right', 'R')) for b in ('Tear rim ' + t, 'Tear ' + t, 'Cheeks and chin')]
    stacks += [('Catchlight %s%d' % (t, i), b) for t, a in (('L', 'left'), ('R', 'right')) for i in (1, 2, 3) for b in ('Eye | %s in portrait' % a, 'Cheeks and chin')] + [('Open smile | edge', 'Cheeks and chin'), ('Strawberry smile', 'Open smile | edge')] + [(n, 'Cheeks and chin') for n in INLAYS if n[:4] in ('Flus', 'Worr', 'Brow')]
    low = 9
    for a, b in stacks:
        v = step(a, b)
        if v: low = min(low, min(v)); print('STEP %-24s over %-24s %.3f to %.3f%s' % (a, b, min(v), max(v), '' if min(v) >= .12 else '  <<<'))
    print('STEP smallest of all %.3f' % low)
    d = [min(face.find_nearest(start(n, i))[3] if inside(face, start(n, i)) else -1 for i in INLAYS[n][1][::5]) for n in INLAYS]; print('ROOT least depth under the skin %.2f to %.2f' % (min(d), max(d)))
    names = list(INLAYS); worst = []
    for x, a in enumerate(names):          # faces of two inlays, or of an inlay and the skin, that run together
        for b in names[x + 1:] + ['Cheeks and chin']:
            if (box_[a][0] - .06 > box_[b][1]).any() or (box_[b][0] - .06 > box_[a][1]).any(): continue
            v, f = MESH[a]; mid = v[f].mean(1); n = unit(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])); ar = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2; s = 0
            for p, k, w in zip(mid, n, ar):
                h = trees[b].find_nearest(V(p), .05)
                if h[0] is not None and abs(h[1].dot(V(k))) > .9: s += w
            if s > .002: worst.append((s, a, b))
    print('CLOSE inlay faces that run within .05 mm of another layer: %s' % (', '.join('%s / %s %.3f mm2' % (a, b, s) for s, a, b in sorted(worst, reverse=True)) or 'none'))
def walls(limit=1.2):
    for n in HAIR():
        v, f = MESH[n]; t = trees[n]; vs = [set(x) for x in f.tolist()]; cut = [a for a, b in t.overlap(t) if a < b and not vs[a] & vs[b]]; thin = out = 0; least = 9e9; at = None
        near = [b for b in trees if b != n and SHUT[b] and (box_[b][0] < box_[n][1]).all() and (box_[n][0] < box_[b][1]).all()]; p = v[f].mean(1); c = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]); ar = np.linalg.norm(c, axis=1) / 2; c = unit(c)
        for i in range(len(f)):
            if n in INLAYS or ar[i] < 1e-6: continue
            h = t.ray_cast(V(p[i] - c[i] * 2e-3), V(-c[i]), limit)
            if h[0] is None: continue
            thin += ar[i]
            if h[3] < least: least, at = h[3], p[i].round(1).tolist()
            if not any(inside(trees[b], p[i] + c[i] * .01) or inside(trees[b], h[0] + h[1] * .01) for b in near): out += ar[i]
        if cut or thin: print('WALL %-26s %.2f mm2 under %.1f, of which in the open %.2f, thinnest %.2f at %s, self-intersections %d' % (n, thin, limit, out, least, at, len(cut)))
    print('WALL every other hair part is at least %.1f mm thick everywhere and free of self-intersections' % limit)
def fuse(*pairs): print('FUSE ' + '   '.join('%s + %s %.2f%s' % (x, y, d, '' if d >= .3 else ' <<<') for x, y in pairs for d in [overlap(x, y)]))
if not FAST:
    load(); now = local(ob('Cheeks and chin')); print('SKIN %d vertices, largest move %.6f mm' % (len(now), np.linalg.norm(now - SKIN, axis=1).max()))
    relief(); walls(); near_parallel(); pockets(.4); pockets(.25)
    for c in CORES:
        others = [b for b in trees if b != c and SHUT[b]]; bare = sum(not any(inside(trees[b], p) for b in others if ((p > box_[b][0]) & (p < box_[b][1])).all()) for p in MESH[c][0]); print('CORE %-24s %d of %d vertices outside other parts' % (c, bare, len(MESH[c][0])))
    F, S, B, K = 'Cheeks and chin', 'Temple | side lock ', 'Bob | inner volume', 'Train | molded curtain'; H = 'Fringe | molded bangs'
    fuse((F, B), (F, H), (B, H), (B, K), (F, K), ('Little cowlick', H), ('Little cowlick', S + 'R'), ('Little cowlick', B))
    for s in 'LR': fuse((S + s, F), (S + s, B), (S + s, H), ('Ear ' + s, F), ('Ear ' + s, B), ('Ear inset ' + s, 'Ear ' + s), ('Ear inset ' + s, F), ('Ear inset ' + s, B), ('Core | temple fill ' + s, S + s), ('Core | temple fill ' + s, B), ('Core | temple fill ' + s, H))
    fuse(*[('Core | fringe floor %d' % j, b) for j in range(1, 7) for b in (H, F)])
    fuse(('Core | sleeve seat R', 'Sleeve R'), ('Core | sleeve seat R', F), ('Core | sleeve seat R', B))
    for a in ('Veil | moulded lining', 'Veil | outer shell', 'Wimple | porcelain band', 'Neck', 'Bodice', 'Front | ivory scapular', 'Sleeve L', 'Sleeve R', 'Bell skirt', 'Sash', 'Veil | ruffle petal L03', 'Veil | ruffle petal R03'):
        r = [(n, overlap(a, n)) for n in HAIR() if n not in INLAYS and (box_[a][0] < box_[n][1]).all() and (box_[n][0] < box_[a][1]).all()]; print('JOIN %-24s %s' % (a, ', '.join('%s %.2f' % x for x in r if x[1] > 0)))
    z = np.concatenate([box_[n][2][:, 2] for n in box_]); k = MESH[K]; flat = k[0][k[1]]; m = (flat[:, :, 2] < 1e-3).all(1); print('HEIGHT %.3f to %.3f, curtain lowest %.3f, flat on Z=0 %.1f mm2' % (z.min(), z.max(), k[0][:, 2].min(), np.linalg.norm(np.cross(flat[m, 1] - flat[m, 0], flat[m, 2] - flat[m, 0]), axis=1).sum() / 2))
    C.guard(json.load(open(os.path.join(C.CHECK, 'step3_fingerprint.json'))), COL)
C.save_stage('step4_hair.blend')
json.dump(C.fingerprint(), open(os.path.join(C.CHECK, 'step4_fingerprint.json'), 'w'), indent=0)
print('SAVED')
