"""Step 2: veil refinement and print-proofing. Opens step1_separated.blend, edits Col_Veil only, writes step2_veil.blend.
    blender --background --python print/scripts/step2_veil.py [-- fast]
The meshes already in the file are edited in place. The outer surface of the shell is kept and the inner
wall is pushed in wherever the crease had eaten the material; one smooth field flares shell and ruffles together; the trim is re-seated on the moved
surface; the thin lining is replaced with a solid filler."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy, bmesh, json
import numpy as np
from mathutils import Vector as V
from mathutils.bvhtree import BVHTree
import common as C

WALL = 2.1          # shell wall, mm
LIP_OUT = .85       # how far the rolled lip stands out
LIP_H = 4.3         # it ends just below the gold line
FAIR = 5.5          # reach of the fit that smooths the cloth behind the crease
BRIDGE, FADE, KEEP = (-5., 11.), 5.6, .15   # span across the crease at the rim, how far up it fades in, depth that stays
ARC_END = 1.5       # the clean arc of the front rim stops this far before the pinch
KINK = 5.0          # smoothing length of the rim line past the pinch
KICK, KICK_BACK, WAIST = 1.75, .8, 1.45
FOLD = 1.0
BAND_DROP, BAND_OUT = 3.3, .12
BAND_END = 81.5     # height at which the strap ends, hidden behind the leading ruffle
LEAD = (1.22, 1.16, 87.0)  # leading ruffle: growth along and across the rim, height of its tip
WING = dict(zip(('04', '05', '06', '07'), (5.7, 6.9, 7.1, 6.3)))    # width of the lobes at the front corner of the wing, seen from the front
HEM_DROP = 2.6      # the back hem comes down this much at the centre
WIDEN = .06         # ruffles grow along the hem so that they fuse
SLOPE = .35         # how fast the inner wall may move away from the crease
TUCK = .7           # how far the band end stays under the outer surface in the crease
SINK = .42          # depth of piping and crosses under the surface
RECESS, MID, EDGE = 5.5, .9, 3.0
C.open_stage('step1_separated.blend')
G = C.GEN
ob = lambda n: bpy.data.objects[n]
ease = lambda x: (lambda t: t * t * (3 - 2 * t))(np.clip(x, 0, 1))
unit = lambda a: a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)
def local(o):
    a = np.empty(len(o.data.vertices) * 3, np.float32); o.data.vertices.foreach_get('co', a)
    m = np.array(o.matrix_world); return a.reshape(-1, 3).astype(float) @ m[:3, :3].T + m[:3, 3]
def put(o, p):
    m = np.array(o.matrix_world.inverted()); p = p @ m[:3, :3].T + m[:3, 3]
    o.data.vertices.foreach_set('co', p.astype(np.float32).ravel()); o.data.update()
def vnormals(o):
    a = np.empty(len(o.data.vertices) * 3, np.float32); o.data.vertices.foreach_get('normal', a); return a.reshape(-1, 3).astype(float)
def tree_of(o):
    bm = C.evaluated(o); t = BVHTree.FromBMesh(bm); bm.free(); return t

# --- The flare: a displacement field in world millimetres -------------------------------------------------
def polar(p):
    cy = (6 + .15 * (578 - p[:, 2] / G) - 66) * G
    x, y = p[:, 0], p[:, 1] - cy
    return np.degrees(np.arctan2(np.abs(x), -y)), np.stack((x, y, 0 * x), 1) / np.maximum(np.hypot(x, y), 1e-9)[:, None]
def shape(p):
    az, out = polar(p); z = p[:, 2]
    side = ease((az - 62) / 24)
    kick = ease((71 - z) / 25); corner = np.exp(-((az - 128) / 26) ** 2)
    waist = np.exp(-((z - 77) / 12) ** 2) * (.55 + .45 * ease((az - 75) / 30))
    r = side * (KICK * kick - WAIST * waist)
    # Two soft folds that run down the side panel and lean towards the lower-back corner.
    lean = 1.9 * (74 - z); run = ease((84 - z) / 16) * ease((z - 45) / 10)
    for a0, amp, w in ((88, FOLD, 8), (112, .85 * FOLD, 9)):
        d = (az - a0 - lean) / w; r += side * run * amp * (np.exp(-d * d) - .55 * np.exp(-((d + 1.7) / 1.1) ** 2))
    move = out * r[:, None]
    move[:, 1] += side * KICK_BACK * kick * corner
    return move

# Correction towards the sheet, from print/scripts/outline.py: height, half-width and its change, back edge behind
# the axis and its change (mm).
OUTLINE = np.array([
    (110, 1, 0, 1, 0), (108.3, 13, -.35, 13, .7), (106, 22, -1.25, 21, 1.4), (103, 29.1, -3.1, 27, 1.1), (100, 33.1, -3.3, 30.5, 1.0), (96, 36.6, -3.3, 34, 1.0),
    (92, 39.3, -3.15, 37, .95), (88, 41, -2.75, 39, 1.05), (84, 42.1, -2.25, 40.5, 1.1), (80, 42.9, -1.75, 42, .95), (76, 43.7, -1.3, 43, .4), (72, 44.3, -.6, 44, -.2),
    (68, 45.5, .1, 45, -.95), (64, 46.4, .3, 46.5, -1.8), (60, 47.9, .3, 48, -2.25), (56, 49.3, .1, 49.5, -2.2), (52, 50.9, 0, 51, -1.6), (48, 52.8, -.6, 53, -.5),
    (45, 52.8, -.8, 55, -.4), (30, 52.8, -.8, 55, -.4)])
_q = np.linspace(0, np.sqrt(80), 900); _k = np.exp(-(np.arange(-60, 61) / 22) ** 2); _k /= _k.sum()
def curve(v):
    y = np.interp(110 - _q ** 2, OUTLINE[::-1, 0], v[::-1]); y = np.convolve(np.pad(y, 60, mode='edge'), _k, 'valid'); return y * ease(_q / .9)
SX, SY = curve(OUTLINE[:, 2] / OUTLINE[:, 1]), curve(OUTLINE[:, 4] / OUTLINE[:, 3])
_az = np.linspace(0, 180, 721); _drop = np.interp(_az, (0, 82, 98, 116, 140, 160, 180), (0, 0, .36, .58, .84, .97, 1)); _w = np.exp(-(np.arange(-60, 61) / 30) ** 2)
_drop = np.convolve(np.pad(_drop, 60, mode='reflect', reflect_type='even'), _w / _w.sum(), 'valid')
def field(p):
    q = p + shape(p); az, _ = polar(q); z = q[:, 2]
    z = z - HEM_DROP * np.interp(az, _az, _drop) * ease((76 - z) / 36); h = np.sqrt(np.clip(110 - z, 0, None))
    a0 = 60 - 26 * ease((z - 94) / 10); side = ease((az - a0) / (27 + 15 * ease((z - 94) / 10)))         # the brow and the crease stay put
    cy = (6 + .15 * (578 - z / G) - 66) * G; back = np.clip(q[:, 1] - cy, 0, None); reach = np.interp(z, OUTLINE[::-1, 0], OUTLINE[::-1, 3])
    q = q.copy(); q[:, 0] *= 1 + side * np.interp(h, _q, SX)
    f = np.clip(back / np.maximum(reach, 1), 0, 1.1); q[:, 2] = z; q[:, 1] += np.interp(h, _q, SY) * reach * f * f * (1.5 - .5 * f)
    return q - p

# --- Shell ------------------------------------------------------------------------------------------------
shell = ob('Veil | outer shell'); N = 330; H = N // 2 + 1
B = local(shell); gauge = np.zeros(len(B)); gi = shell.vertex_groups['Wall gauge'].index
for v in shell.data.vertices:
    for g in v.groups:
        if g.group == gi: gauge[v.index] = g.weight
old_wall = shell.modifiers['PVC wall'].thickness
def hermite(x, y, at):
    m = np.gradient(y, x, axis=0); i = np.clip(np.searchsorted(x, at) - 1, 0, len(x) - 2); h = (x[i + 1] - x[i])[:, None]; t = ((at - x[i]) / h[:, 0])[:, None]
    return (1 + 2 * t) * (1 - t) ** 2 * y[i] + t * (1 - t) ** 2 * h * m[i] + t * t * (3 - 2 * t) * y[i + 1] + t * t * (t - 1) * h * m[i + 1]
def refine(drop=9, rows=17, last=1.35):
    """The last rows above the rim are respaced more tightly, so that the lip can carry a round swell."""
    g = np.concatenate((B[1:], gauge[1:, None]), 1).reshape(-1, N, 4); m = len(g); out = np.empty((m - 1 - drop + rows + 1, N, 4)); out[:m - 1 - drop] = g[:m - 1 - drop]
    for j in range(N):
        c = g[m - 3 - drop:, j]; x = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(c[:, :3], axis=0), axis=1))))
        out[m - 1 - drop:, j] = hermite(x, c, np.concatenate((np.linspace(x[2], x[-1] - last, rows), [x[-1]])))
    return out
grid = refine(); M = len(grid); keep = shell.data; pole = keep.vertices[0].co.copy()
verts = np.concatenate((B[:1], grid[:, :, :3].reshape(-1, 3))); gauge = np.concatenate((gauge[:1], np.clip(grid[:, :, 3].ravel(), 0, 1)))
faces = [(0, i + 1, (i + 1) % N + 1) for i in range(N)] + [(1 + r * N + i, 1 + (r + 1) * N + i, 1 + (r + 1) * N + (i + 1) % N, 1 + r * N + (i + 1) % N) for r in range(M - 1) for i in range(N)]
inv = np.array(shell.matrix_world.inverted()); me = bpy.data.meshes.new('shell'); me.from_pydata((verts @ inv[:3, :3].T + inv[:3, 3]).tolist(), [], faces)
me.materials.append(keep.materials[0]); me.polygons.foreach_set('use_smooth', np.ones(len(me.polygons), bool)); me.update()
shell.data = me
name = keep.name; bpy.data.meshes.remove(keep); me.name = name
if 'Wall gauge' not in shell.vertex_groups: shell.vertex_groups.new(name='Wall gauge')
shell.modifiers['PVC wall'].vertex_group = 'Wall gauge'
B = local(shell); nB = vnormals(shell)
assert nB[0, 2] > .9
OLD = B + nB * (gauge * old_wall)[:, None]       # outer surface as it is in step 1
tris = np.array([t for f in faces for t in ((f[0], f[1], f[2]),) + (((f[0], f[2], f[3]),) if len(f) == 4 else ())])
def arcs(p):
    g = p[1:].reshape(M, N, 3); d = np.linalg.norm(np.diff(np.concatenate((np.repeat(p[:1], N, 0)[None], g)), axis=0), axis=2)
    return np.concatenate((np.cumsum(d[::-1], 0)[::-1][1:], np.zeros((1, N))))           # arc length from each vertex to the rim
def both(x): return np.concatenate((x, x[-2:0:-1]))
to_hem = arcs(OLD); rim = OLD[1:].reshape(M, N, 3)[-1, :H]; rim_arc = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(rim, axis=0), axis=1))))
pinch = rim_arc[int(np.argmin(gauge[1:].reshape(M, N)[-3, :H]))]; past = rim_arc - pinch
print('RIM pinch at arc %.1f of %.1f' % (pinch, rim_arc[-1]))
shaped = B + nB * (gauge * old_wall)[:, None]
# Take the kink out of the rim just past the pinch: replace the line there with a smooth one, fading out up the cloth.
def unkink(p):
    c = p[1:].reshape(M, N, 3)[-1, :H]; s_ = np.linspace(0, rim_arc[-1], 1200); u = np.stack([np.interp(s_, rim_arc, c[:, k]) for k in range(3)], 1); step = s_[1]
    r = int(3 * KINK / step); w = np.exp(-(np.arange(-r, r + 1) * step / KINK) ** 2); w /= w.sum()
    for _ in range(2):                                # second pass restores the broad curve that plain smoothing would flatten
        e = np.pad(u, ((r, r), (0, 0)), mode='reflect', reflect_type='odd'); f = np.stack([np.convolve(e[:, k], w, 'valid') for k in range(3)], 1); u = f
    v = np.stack([np.interp(rim_arc, s_, u[:, k]) for k in range(3)], 1) - c; v *= (ease((past - 1.5) / 5) * ease((34 - past) / 12))[:, None]
    v = np.concatenate((v, v[-2:0:-1] * (-1, 1, 1))); return (v[None] * ease((11 - to_hem) / 11)[..., None]).reshape(-1, 3)
def fair(p):
    """Local quadratic fit over the patch behind the pinch, moving each vertex along its normal only. It takes out
    the step where the roll beside the crease used to end. The crease itself is neither moved nor sampled."""
    put(shell, p); q = p[1:].reshape(M, N, 3)[:, :H]; nq = vnormals(shell)[1:].reshape(M, N, 3)[:, :H]
    area = np.linalg.norm(np.cross(np.gradient(q, axis=0), np.gradient(q, axis=1)), axis=2); hem = to_hem[:, :H]; pa = np.broadcast_to(past, (M, H))
    w = ease((pa - 1.2) / 5) * ease((30 - pa) / 12) * ease((19 - hem) / 9); src = (pa > .8) & (pa < 46) & (hem < 34); S_, A_ = q[src], area[src]; move = np.zeros((M, H, 3))
    for r, c in np.argwhere(w > 1e-3):
        n_ = nq[r, c]; t1 = unit(np.cross(n_, (.3, .2, .9))[None])[0]; t2 = np.cross(n_, t1); d = S_ - q[r, c]; dd = (d * d).sum(1); k = dd < (2.4 * FAIR) ** 2
        u, v, h, g_ = d[k] @ t1, d[k] @ t2, d[k] @ n_, A_[k] * np.exp(-dd[k] / FAIR ** 2)
        X = np.stack((np.ones_like(u), u, v, u * u, u * v, v * v), 1); Y = X * g_[:, None]
        move[r, c] = n_ * np.linalg.solve(Y.T @ X + 1e-9 * np.eye(6), Y.T @ h)[0] * w[r, c]
    return np.concatenate((np.zeros((1, 3)), np.concatenate((move, move[:, -2:0:-1] * (-1, 1, 1)), 1).reshape(-1, 3)))
fix = np.concatenate((np.zeros((1, 3)), unkink(shaped))); print('RIM line moved by up to %.2f mm' % np.linalg.norm(fix, axis=1).max())
rimfix = fix.copy()
for _ in range(2): fix = fix + fair(shaped + fix)
print('CLOTH faired, moved by up to %.2f mm' % np.linalg.norm(fix, axis=1).max())
shaped = shaped + fix; NEW = shaped + field(shaped); NEW[0] = OLD[0]
def arc_front(p):
    """The rim over the headband as one clean arc: odd in x, even in y and z, blending into the pinch."""
    c = p[1:].reshape(M, N, 3)[-1, :H]; e = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1)))); u = e / pinch; k = u < 1 - ARC_END / pinch; g = np.gradient(e)[k] ** .5
    v = np.zeros_like(c)
    for a, powers in ((0, (1, 3, 5)), (1, (0, 2, 4)), (2, (0, 2, 4))):
        X = np.stack([u ** q_ for q_ in powers], 1); v[:, a] = X @ np.linalg.lstsq(X[k] * g[:, None], c[k, a] * g, rcond=None)[0] - c[:, a]
    v *= ease((pinch - ARC_END - e) / 9)[:, None]; print('FRONT RIM moved by up to %.2f mm' % np.linalg.norm(v, axis=1).max())
    return np.concatenate((np.zeros((1, 3)), (np.concatenate((v, v[-2:0:-1] * (-1, 1, 1)))[None] * ease((16 - to_hem) / 16)[..., None]).reshape(-1, 3)))
front_fix = arc_front(NEW); NEW = NEW + front_fix
def bridge(p):
    """Where the crease reaches the rim, span it with a smooth curve from cloth to cloth, so that the groove runs out
    into a continuous rim instead of cutting a wedge out of it. Full strength at the rim, none FADE above it."""
    g = p[1:].reshape(M, N, 3).copy(); h = g[:, :H]; a, b = (int(np.argmin(np.abs(past - x))) for x in BRIDGE)
    for r in range(M):
        k = float(ease((FADE - to_hem[r, a:b].mean()) / (.8 * FADE)))
        if k < 1e-4: continue
        c = h[r]; L = np.linalg.norm(c[b] - c[a]); u = (past[a:b + 1] - past[a]) / (past[b] - past[a]); u = u[:, None]
        ta, tb = unit((c[a] - c[a - 4])[None]) * L, unit((c[b + 4] - c[b])[None]) * L
        span = (2 * u**3 - 3 * u**2 + 1) * c[a] + (u**3 - 2 * u**2 + u) * ta + (3 * u**2 - 2 * u**3) * c[b] + (u**3 - u**2) * tb
        h[r, a:b + 1] += (span - c[a:b + 1]) * k * (1 - KEEP)
    g[:, H:] = g[:, H - 2:0:-1] * (-1, 1, 1); return np.concatenate((p[:1], g.reshape(-1, 3)))
NEW = bridge(NEW)
put(shell, NEW); n1 = vnormals(shell); to_hem = arcs(NEW)
lipside = both(ease((past - 3) / 22))                 # the lip swells in gradually past the crease
roll = np.clip(1 - ((to_hem - 1.75) / np.where(to_hem < 1.75, 2.6, LIP_H - 1.75)) ** 2, 0, 1) ** 1.5 * lipside
NEW[1:] += n1[1:] * (LIP_OUT * roll).reshape(-1, 1); NEW[0] = OLD[0]
put(shell, NEW); nN = vnormals(shell)
swell = np.where(to_hem < LIP_H, np.cos(np.pi / 2 * np.clip(to_hem / LIP_H, 0, 1)) ** 2, 0) * lipside
# Inner wall: the old smooth one, moved with the flare and pushed in until the wall is WALL thick. The push is a
# slope-limited envelope along each row, so the inner wall stays smooth where the outer one has a sharp crease.
T = np.concatenate(([WALL], (WALL + LIP_OUT * roll + .12 * swell).ravel()))
base = B + rimfix; base = base + field(base) + front_fix; put(shell, base); n = vnormals(shell); t0 = ((NEW - base) * n).sum(1)
q = base[1:].reshape(M, N, 3); need = (T - t0)[1:].reshape(M, N); push = np.empty_like(need)
for r in range(M):
    seg = np.linalg.norm(q[r] - np.roll(q[r], -1, 0), axis=1); u = np.concatenate(([0.], np.cumsum(seg)[:-1])); L = seg.sum()
    d = np.abs(u[:, None] - u[None]); d = np.minimum(d, L - d); k = np.exp(-(d / 1.5) ** 2) * (seg + np.roll(seg, 1))[None]
    push[r] = (k * (need[r][None] - SLOPE * d).max(1)[None]).sum(1) / k.sum(1)
for _ in range(4): push[1:-1] += .25 * (push[:-2] + push[2:] - 2 * push[1:-1])
IN = base - n * np.concatenate(([push[0].mean()], push.ravel()))[:, None]
IN = bridge(IN)                                       # the inner edge of the rim runs through just as smoothly
put(shell, IN); nI = vnormals(shell); put(shell, NEW); wall = T
print('GAUGE min %.2f max %.2f' % (wall.min(), wall.max()))
full = wall.max()
for i, g in enumerate(wall / full): shell.vertex_groups['Wall gauge'].add([i], float(g), 'REPLACE')
for m in [m for m in shell.modifiers if m.type == 'NODES']: shell.modifiers.remove(m)
sol, bev = shell.modifiers['PVC wall'], shell.modifiers['Rolled rim']
sol.thickness = full; sol.offset = -1; bev.segments = 6; bev.width_pct = 46
# Solidify places the inner wall along the normals, which cross under the roll. A live node step moves it to IN.
sol.shell_vertex_group = shell.vertex_groups.new(name='Inner wall').name
attr = shell.data.attributes.new('Inner wall shift', 'FLOAT_VECTOR', 'POINT')
attr.data.foreach_set('vector', (IN - (NEW - nN * wall[:, None])).astype(np.float32).ravel())
tree = bpy.data.node_groups.new('Seat inner wall', 'GeometryNodeTree')
tree.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry'); tree.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
new = tree.nodes.new; i_, o_, sp, sh, gr, cmp_ = (new(x) for x in ('NodeGroupInput', 'NodeGroupOutput', 'GeometryNodeSetPosition', 'GeometryNodeInputNamedAttribute', 'GeometryNodeInputNamedAttribute', 'FunctionNodeCompare'))
sh.data_type = 'FLOAT_VECTOR'; sh.inputs['Name'].default_value = 'Inner wall shift'; gr.data_type = 'FLOAT'; gr.inputs['Name'].default_value = 'Inner wall'
cmp_.data_type = 'FLOAT'; cmp_.operation = 'GREATER_THAN'; cmp_.inputs[1].default_value = .5
link = tree.links.new; link(i_.outputs[0], sp.inputs['Geometry']); link(gr.outputs['Attribute'], cmp_.inputs[0]); link(cmp_.outputs['Result'], sp.inputs['Selection'])
link(sh.outputs['Attribute'], sp.inputs['Offset']); link(sp.outputs[0], o_.inputs[0])
seat = shell.modifiers.new('Seat inner wall', 'NODES'); seat.node_group = tree; shell.modifiers.move(len(shell.modifiers) - 1, 1)
print('MODIFIERS', [m.name for m in shell.modifiers])

# --- Trim: hold every vertex at its old place on the surface ----------------------------------------------
def reseat(objects, old, new, tri):
    t = BVHTree.FromPolygons(old.tolist(), tri.tolist()); a, b, c = new[tri[:, 0]], new[tri[:, 1]], new[tri[:, 2]]
    for o in objects:
        p = local(o); q = p.copy()
        for i, x in enumerate(p):
            hit, n, f, _ = t.find_nearest(V(x)); A, Bb, Cc = old[tri[f]]
            e, g, h = Bb - A, Cc - A, np.array(hit) - A
            d00, d01, d11, d20, d21 = e @ e, e @ g, g @ g, h @ e, h @ g; den = d00 * d11 - d01 * d01
            v, u = ((d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den) if den > 1e-14 else (0, 0)
            m = unit(np.cross(b[f] - a[f], c[f] - a[f])[None])[0]
            q[i] = a[f] * (1 - u - v) + b[f] * v + c[f] * u + m * ((x - np.array(hit)) @ np.array(n))
        put(o, q); s = o.modifiers['Shell']
        s.thickness = float(np.median([(V(x) - t.find_nearest(V(x))[0]).length for x in p])) + SINK
veil = [o for _, o in C.meshes('Col_Veil')]
reseat([o for o in veil if o.name.startswith(('Veil | gold piping', 'Veil | embroidered'))], OLD, NEW, tris)

# The gold line kept the jog of the old cloth near its tips: smooth its path there and lay it back on the surface.
pipe = ob('Veil | gold piping'); p = local(pipe).reshape(3, -1, 3); skin = BVHTree.FromPolygons(NEW.tolist(), tris.tolist()); mid_ = p[1]
run = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(mid_, axis=0), axis=1)))); ends = np.minimum(run, run[-1] - run)
lift = np.median([skin.find_nearest(V(x))[3] for x in p.reshape(-1, 3)]); k = np.exp(-((run[:, None] - run[None]) / 4.5) ** 2); reach = ends[:, None] + .5
k *= np.abs(run[:, None] - run[None]) <= reach; k /= k.sum(1, keepdims=True)             # symmetric window, so the tips stay put
shift = (k @ mid_ - mid_) * ease((40 - ends) / 12)[:, None]
for r in range(3):
    for c in range(p.shape[1]):
        if ends[c] < 40: h = skin.find_nearest(V(p[r, c] + shift[c])); p[r, c] = np.array(h[0]) + np.array(h[1]) * lift
put(pipe, p.reshape(-1, 3))

# --- Ruffles move with the same field ---------------------------------------------------------------------
for side in 'LR':                                  # the sheet starts the ruffle one lobe lower
    o = ob('Veil | ruffle petal %s01' % side); me = o.data; bpy.data.objects.remove(o); bpy.data.meshes.remove(me)
veil = [o for _, o in C.meshes('Col_Veil')]; petals = [o for o in veil if 'ruffle petal' in o.name]
names = ['Veil | ruffle petal L%02d' % i for i in range(2, 14)] + ['Veil | ruffle petal back'] + ['Veil | ruffle petal R%02d' % i for i in range(13, 1, -1)]
for o in petals: p = local(o); put(o, p + field(p))
def frame(p):
    """Axes of a lobe: along the rim (upwards), across it (towards the belly) and outward."""
    r = p.reshape(17, 40, 3); a, b = r[6, 0], r[6, 20]
    if a[2] < b[2]: a, b = b, a
    t = unit((a - b)[None])[0]; n = r[-1].mean(0) - r[0].mean(0); n = unit((n - t * (n @ t))[None])[0]; w = np.cross(n, t); c = (a + b) / 2
    return c, t, w * np.sign((r[6, 10] - c) @ w), n, np.linalg.norm(a - b) / 2
for name in (names[0], names[-1]):
    c, t, w, n, size = frame(local(ob(name))); d = local(ob(name)) - c; x, y, h = d @ t / size, d @ w, d @ n; low = x.min()
    y = np.where(y < 0, y * .75, y * LEAD[1] * (1.06 - .4 * ease((x + .1) / 1.2)))      # straight on the rim, belly low, pointed top
    x = low + (x - low) * LEAD[0] + .1 * ease((x - .3) / .7)
    q = c + np.outer(x * size, t) + np.outer(y - .4, w) + np.outer(h, n); q += t * (LEAD[2] - q[:, 2].max()) / t[2] * ease((x - low) / (x.max() - low))[:, None]
    put(ob(name), q)
mid = np.array([local(ob(n)).mean(0) for n in names]); last = len(names) - 1
for i, name in enumerate(names):
    t = unit((mid[min(i + 1, last)] - mid[max(i - 1, 0)])[None])[0]; p = local(ob(name)) - mid[i]
    put(ob(name), mid[i] + p + (p @ t)[:, None] * t * WIDEN)

# Seen from the front the bellies of the wing lobes point at the viewer and look narrow. Widen them in x only, from their
# outer edge towards the hair, until they have the width asked for: the side view keeps its shape and nothing gets thinner.
def front_width(p, a, b): u = unit((b - a)[[0, 2]][None])[0]; return np.ptp(p[:, [0, 2]] @ np.array((-u[1], u[0])))
for side in 'LR':
    for k, target in WING.items():
        o = ob('Veil | ruffle petal ' + side + k); a, b = (local(ob('Veil | ruffle petal %s%02d' % (side, int(k) + d_))).mean(0) for d_ in (-1, 1))
        p = local(o); sx = np.sign(p[:, 0].mean()); edge_x = np.abs(p[:, 0]).max(); lo_, hi_ = 1., 2.2
        for _ in range(20):
            m_ = (lo_ + hi_) / 2; q = p.copy(); q[:, 0] = sx * (edge_x - (edge_x - np.abs(p[:, 0])) * m_); lo_, hi_ = (m_, hi_) if front_width(q, a, b) < target else (lo_, m_)
        put(o, q)

for o in petals: m = o.modifiers.new('Finish', 'SUBSURF'); m.levels = m.render_levels = 1

# --- Headband: taller, with a brow ridge over the bangs ---------------------------------------------------
band = ob('Wimple | porcelain band')
def band_mesh():
    bm = C.evaluated(band); bmesh.ops.triangulate(bm, faces=bm.faces[:]); bm.verts.ensure_lookup_table()
    r = np.array([v.co[:] for v in bm.verts]), np.array([[v.index for v in f.verts] for f in bm.faces]); bm.free(); return r
b0, btri = band_mesh()
P = local(band).reshape(93, 14, 3)
down = unit(P[:, 6] - P[:, 4]); along = unit(np.gradient(P[:, 5], axis=0)); out = unit(np.cross(along, down))
out *= np.sign((out * (P[:, 5] - P[:, 12])).sum(1))[:, None]
az = np.degrees(np.arctan2(np.abs(P[:, 5, 0]), -(P[:, 5, 1] + 10)))
front = ease((74 - az) / 22)[:, None]
low = np.array([0, 0, 0, 0, .25, .6, .85, 1, 1, 1, .85, .3, 0, 0])    # how far each profile point drops
ridge = np.array([0, 0, 0, .1, .4, .75, .95, 1, 1, .9, .7, .3, 0, 0])
P = P + front[:, None] * (down[:, None] * (low * BAND_DROP)[None, :, None] + out[:, None] * (ridge * BAND_OUT)[None, :, None])
# The strap used to run on behind the second lobe and showed between lobes. End it behind the leading one.
half_ = P[46:]; zc = half_.mean(1)[:, 2]; stop = float(np.interp(-BAND_END, -zc[20:], np.arange(20, 47))); a_ = np.arange(47.); b_ = np.where(a_ > 30, 30 + (a_ - 30) * (stop - 30) / 16, a_); lo_ = np.floor(b_).astype(int).clip(0, 45); fr = (b_ - lo_)[:, None, None]
half_ = half_[lo_] * (1 - fr) + half_[lo_ + 1] * fr; P[46:] = half_; P[:46] = half_[:0:-1] * (-1, 1, 1)
put(band, P.reshape(-1, 3)); b1, _ = band_mesh()
reseat([ob('Wimple | gold cross')], b0, b1, btri)

# The band has to stay under the cloth in the crease. Sample its finished surface densely, and sink whole sections
# of its hidden upper part, front and back together, until every sample under the cloth is TUCK below the outer surface.
hem_pts = NEW[1:].reshape(M, N, 3)[-1]
def samples():
    v, f = band_mesh(); a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]; w = np.array([(i, j, 4 - i - j) for i in range(5) for j in range(5 - i)]) / 4
    return np.concatenate([a * x + b * y + c * z for x, y, z in w])
def proud(p):
    """How far each point is above TUCK below the cloth (0 where it is deep enough or lies in front of the rim)."""
    out = np.zeros(len(p))
    for i, x in enumerate(p):
        if not (16 < abs(x[0]) < 42 and x[2] > 72): continue
        h, n_, _, d = skin.find_nearest(V(x)); rim_d = np.linalg.norm(hem_pts - np.array(h), axis=1).min()
        if d < 4 and rim_d > .35: out[i] = max(0, (V(x) - h).dot(n_) + TUCK * ease((rim_d - .35) / .8))
    return out
start_ = proud(samples()).max(); _v = np.array([-16, -15, -11, -4, 6, 16, 22, 27, 29.5, 29.5, 27, 22, 8, -13.])      # height of each profile point on the strap
for it in range(30):
    q = samples(); need = proud(q); hit = need > .01
    if not hit.any(): break
    P = local(band).reshape(93, 14, 3); d = np.linalg.norm(P[:, :, None] - q[hit][None, None], axis=3)
    sink = (need[hit][None, None] - .3 * np.clip(d - 1., 0, None)).max(2).clip(0); pair = np.array([13, 13, 12, 12, 12, 11, 11, 10, 9, 8, 7, 6, 3, 1])
    sink = np.maximum(sink, sink[:, pair]) * ease((18 - _v) / 12)[None]; put(band, (P - out[:, None] * np.minimum(sink, .4)[..., None]).reshape(-1, 3))
print('TUCK band: %.2f mm too high at first, %.2f after %d passes' % (start_, proud(samples()).max(), it))

# --- Filler: solid between the middle of the shell wall and the inside of the head ------------------------
def filler(name, count=96, deep=40, across=22):
    deep_n = nI[1:].reshape(M, N, 3)[-6, :H]; g = IN[1:].reshape(M, N, 3)[:, :H] + nI[1:].reshape(M, N, 3)[:, :H] * MID
    top = np.repeat((IN[0] + nI[0] * MID)[None, None], H, 1); g = np.concatenate((top, g))
    arc = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(g[-1], axis=0), axis=1))))
    s = np.linspace(0, arc[-1], count); deep_n = np.stack([np.interp(s, arc, deep_n[:, k]) for k in range(3)], 1)
    g = np.stack([[np.interp(s, arc, r[:, k]) for k in range(3)] for r in g]).transpose(0, 2, 1)
    a = polar(g[-1])[0]; inset = 1.9 + (RECESS - 1.9) * ease((a - 66) / 12)
    col = []
    for j in range(count):
        c = g[:, j]; l = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))))
        col.append(np.stack([np.interp(np.linspace(0, l[-1] - inset[j], deep + 1), l, c[:, k]) for k in range(3)], 1))
    g = np.array(col).transpose(1, 0, 2)
    for _ in range(3): g[1:-1, 1:-1] += .25 * (g[1:-1, :-2] + g[1:-1, 2:] - 2 * g[1:-1, 1:-1])
    g[:, [0, -1], 0] = 0
    for _ in range(12): deep_n[1:-1] += .25 * (deep_n[:-2] + deep_n[2:] - 2 * deep_n[1:-1])
    deep_n[[0, -1], 0] = 0; lip = [g[deep] - unit(deep_n) * d for d in np.linspace(0, EDGE, 5)]          # a square shoulder before the plate
    verts, index = [], {}
    def ledge(i, j, s):
        if i == 0: return dome(deep, j, s)
        s = 1 if j in (0, count - 1) else s
        return vid(('l', i, j, s), lip[i][j] * (s, 1, 1))
    def vid(key, p):
        if key not in index: index[key] = len(verts); verts.append(tuple(p))
        return index[key]
    def dome(r, j, s):
        if r == 0: return vid('pole', g[0, 0])
        s = 1 if j in (0, count - 1) else s
        return vid((r, j, s), g[r, j] * (s, 1, 1))
    def chord(j, k):
        if j in (0, count - 1): return ledge(4, j, 1)
        if k in (0, across): return ledge(4, j, 1 if k == 0 else -1)
        f = 1 - 2 * k / across; x = lip[4][j, 0]; bow = 8 * (1 - np.exp(-x * x / 400)) * (1 - f * f)
        return vid(('c', j, k), lip[4][j] * (f, 1, 1) + (0, -bow * ease((j / (count - 1) - .55) / .4), 0))
    faces = []
    def face(*f):
        f = [x for i, x in enumerate(f) if x != f[i - 1]]
        if len(set(f)) > 2: faces.append(f)
    for j in range(count - 1):
        for r in range(deep):
            for s in (1, -1): face(dome(r, j, s), dome(r + 1, j, s), dome(r + 1, j + 1, s), dome(r, j + 1, s))
        for i in range(4):
            for s in (1, -1): face(ledge(i, j, s), ledge(i + 1, j, s), ledge(i + 1, j + 1, s), ledge(i, j + 1, s))
        for k in range(across): face(chord(j, k), chord(j, k + 1), chord(j + 1, k + 1), chord(j + 1, k))
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces)
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bm.calc_volume(signed=True) < 0: bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    bm.to_mesh(me); bm.free(); return me
lining = ob('Veil | moulded lining')
me = filler('Veil | moulded lining'); me.materials.append(lining.data.materials[0])
dead = lining.data; lining.data = me; lining.matrix_world.identity(); bpy.data.meshes.remove(dead)
bpy.context.view_layer.update()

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
def overlap(a, b):
    """Deepest point of either part inside the other, mm."""
    best = 0
    for u, v in ((a, b), (b, a)):
        t = trees[v.name]; p = C.coords(u); p = p[::max(1, len(p) // 2500)]
        for x in p:
            h = t.find_nearest(V(x))
            if h[3] > best and inside(t, x): best = h[3]
    return best
def crossing(o):
    bm = C.evaluated(o); bm.verts.index_update(); t = BVHTree.FromBMesh(bm); bm.faces.ensure_lookup_table()
    vs = [{v.index for v in f.verts} for f in bm.faces]
    r = [bm.faces[a].calc_center_median()[:] for a, b in t.overlap(t) if a < b and not vs[a] & vs[b]]; bm.free(); return r
trees = {o.name: tree_of(o) for _, o in C.meshes()}
everything = [C.coords(o) for _, o in C.meshes()]
print('HEIGHT %.3f to %.3f' % (min(a[:, 2].min() for a in everything), max(a[:, 2].max() for a in everything)))
S = C.coords(shell)
for z in range(96, 43, -4):
    k = S[abs(S[:, 2] - z) < .8]; print('PROFILE z%3d half %.2f  back y %.2f' % (z, k[:, 0].max(), k[:, 1].max()))
print('HEM half-width %.2f, back y %.2f, lip edge at the back: z %.2f at x 0, %.2f at x 44' % (S[:, 0].max(), S[:, 1].max(), S[(abs(S[:, 0]) < .6) & (S[:, 1] > 0), 2].min(), S[(abs(S[:, 0] - 44) < .6) & (S[:, 1] > 15), 2].min()))
C.guard(json.load(open(os.path.join(C.CHECK, 'step1_fingerprint.json'))), 'Col_Veil')
for o in [shell, lining, band] + petals:
    x = crossing(o); print('SELF-INTERSECT %-28s %d %s' % (o.name, len(x), [[round(c, 1) for c in p] for p in x[:4]]))
    bm = C.evaluated(o); least, share, spots = C.thickness(bm, count=60000)
    t = BVHTree.FromBMesh(bm); ds = []
    for f in list(bm.faces)[::7]:
        h = t.ray_cast(f.calc_center_median() - f.normal * 2e-3, -f.normal, 60); ds.append(h[3] if h[0] else 0)
    print('WALL %-28s min %.2f  median %.2f  under 1.2: %.2f%% %s' % (o.name, least, np.median(ds), share * 100, spots[:2])); bm.free()
order = ['Veil | ruffle petal L%02d' % i for i in range(2, 14)] + ['Veil | ruffle petal back'] + ['Veil | ruffle petal R%02d' % i for i in range(13, 1, -1)]
nb = [overlap(ob(a), ob(b)) for a, b in zip(order, order[1:])]
print('FUSE petal-petal  min %.2f  max %.2f' % (min(nb), max(nb)))
for label, host in (('shell', shell), ('filler', lining)):
    d = [overlap(ob(n), host) for n in order]; print('FUSE petal-%s min %.2f max %.2f  %s' % (label, min(d), max(d), [round(x, 2) for x in d]))
print('FUSE filler-shell %.2f, filler-hair volume %.2f, filler-band %.2f, band-shell %.2f, band-bangs %.2f, band-petal L02/R02 %.2f/%.2f' % (
    overlap(lining, shell), overlap(lining, ob('Bob | inner volume')), overlap(lining, band), overlap(band, shell), overlap(band, ob('Fringe | molded bangs')), overlap(band, ob(order[0])), overlap(band, ob(order[-1]))))
t = trees[band.name]
for n in (order[0], order[-1]): print('GAP band to %s %.2f' % (n[-3:], min(t.find_nearest(V(x))[3] for x in C.coords(ob(n)))))
# Filler at its visible face, and voids that the union would seal in.
bm = C.evaluated(lining); bmesh.ops.triangulate(bm, faces=bm.faces[:]); t = BVHTree.FromBMesh(bm); ds = []
hairy = [trees[n] for n in trees if n.startswith(('Bob', 'Temple |', 'Cheeks', 'Train', 'Fringe'))]
for f in bm.faces:
    p = f.calc_center_median()
    if f.normal.z < -.2 and polar(np.array([p[:]]))[0][0] > 80 and not any(inside(h, p) for h in hairy + [trees[shell.name]]):
        h = t.ray_cast(p - f.normal * 2e-3, -f.normal, 99); ds.append(h[3] if h[0] else 0)
bm.free(); print('FILLER visible face: %d faces, thickness min %.1f, under 2 mm: %d' % (len(ds), min(ds) if ds else -1, sum(d < 2 for d in ds)))
def fused(o, hosts, limit=1.2):
    """Thin faces of a part, and the thickness of solid through them once the parts in hosts are fused to it."""
    bm = C.evaluated(o); bmesh.ops.triangulate(bm, faces=bm.faces[:]); t = BVHTree.FromBMesh(bm); ss = np.arange(-2.4, 2.41, .1); out = []; alone = []
    for f in bm.faces:
        p = f.calc_center_median(); h = t.ray_cast(p - f.normal * 2e-3, -f.normal, 60) if f.calc_area() > 1e-6 else [None]
        if h[0] is None or h[3] >= limit: continue
        m = [any(inside(trees[k], p - f.normal * float(h[3] / 2 + x)) for k in [o.name] + hosts) for x in ss]; a = b = len(ss) // 2
        while a > 0 and m[a - 1]: a -= 1
        while b < len(ss) - 1 and m[b + 1]: b += 1
        out.append((b - a + 1) * .1); alone.append(h[3])
    bm.free(); print('THIN %-24s %d faces under %.1f alone (min %.2f); fused: min %.2f, still under %.1f: %d' % (o.name, len(out), limit, min(alone or [9]), min(out or [9]), limit, sum(x < limit for x in out)))
near = [band.name, 'Bob | inner volume', 'Fringe | molded bangs', 'Temple | side lock L', 'Temple | side lock R']
fused(shell, near + [lining.name]); fused(lining, near + [shell.name])
H_ = .6; lo, hi = np.array((-54., -50., 34.)), np.array((54., 54., 112.)); dims = np.ceil((hi - lo) / H_).astype(int); solid = np.zeros(dims, bool)
for name, t in trees.items():
    c = C.coords(ob(name)); a0 = np.maximum(((c.min(0) - lo) / H_).astype(int) - 1, 0); a1 = np.minimum(((c.max(0) - lo) / H_).astype(int) + 2, dims)
    if (a1 <= a0).any(): continue
    for x in range(a0[0], a1[0]):
        for y in range(a0[1], a1[1]):
            o = V((lo[0] + (x + .503) * H_, lo[1] + (y + .507) * H_, -5)); zs = []
            while len(zs) < 60:
                h = t.ray_cast(o, V((0, 0, 1)))
                if h[0] is None: break
                zs.append(h[0].z); o = h[0] + V((0, 0, 2e-4))
            for b_, e_ in zip(zs[::2], zs[1::2]): solid[x, y, max(0, int(np.ceil((b_ - lo[2]) / H_ - .5))):max(0, int(np.floor((e_ - lo[2]) / H_ - .5)) + 1)] = True
air = np.zeros_like(solid); air[[0, -1]] = air[:, [0, -1]] = air[:, :, [0, -1]] = True; air &= ~solid
while True:
    g = air.copy()
    for ax in range(3):
        for sh_ in (1, -1):
            m = np.roll(air, sh_, ax); e = [slice(None)] * 3; e[ax] = 0 if sh_ == 1 else -1; m[tuple(e)] = False; g |= m
    g &= ~solid
    if (g == air).all(): break
    air = g
void = ~solid & ~air; left, found = void.copy(), []
while left.any():
    blob = np.zeros_like(left); blob[tuple(np.argwhere(left)[0])] = True
    while True:
        g = blob.copy()
        for ax in range(3): g |= np.roll(blob, 1, ax) | np.roll(blob, -1, ax)
        g &= left
        if (g == blob).all(): break
        blob = g
    left &= ~blob; found.append((blob.sum() * H_ ** 3, (np.argwhere(blob).mean(0) * H_ + lo).round(1).tolist()))
found.sort(reverse=True); print('SEALED VOIDS above z 34: %d, %.1f mm3 in all, largest %s' % (len(found), sum(x[0] for x in found), [(round(a, 1), b) for a, b in found[:6]]))
poke = []; skin = BVHTree.FromPolygons(NEW.tolist(), tris.tolist()); edge = NEW[1:].reshape(M, N, 3)[-1]; least = 9
for n in [k for k in trees if bpy.data.collections['Col_Head_Hair'].all_objects.get(k)]:
    for x in C.coords(ob(n)):
        hit, nn, _, dist = skin.find_nearest(V(x))
        if np.linalg.norm(edge - np.array(hit), axis=1).min() < 1.5: continue
        least = min(least, -(V(x) - hit).dot(nn))
        if (V(x) - hit).dot(nn) > 0: poke.append((round(dist, 2), n[:12], x.round(1).tolist()))
print('HAIR deepest approach to the outer face %.2f mm below it; vertices through it: %d %s' % (least, len(poke), sorted(poke, reverse=True)[:3]))
trim = [o for o in veil if 'cross' in o.name or 'piping' in o.name]
d = [overlap(o, band if o.name.startswith('Wimple') else shell) for o in trim]; print('FUSE trim min %.2f max %.2f' % (min(d), max(d)))
for x in (0, 6, 12, 18, 24):
    for s in ((x, -x) if x else (0,)):
        see = []
        for z in np.arange(107, 90, -.1):
            h = {k: trees[n].ray_cast(V((s, -90, z)), V((0, 1, 0)))[0] for k, n in (('shell', shell.name), ('band', band.name), ('hair', 'Fringe | molded bangs'))}
            h = {k: p.y for k, p in h.items() if p}
            if h: see.append((z, min(h, key=h.get), h))
        b = [r for r in see if r[1] == 'band']; after = [r[2].get('hair') for r in see if r[0] < b[-1][0] - .05][:3]
        print('BAND x%4d visible %.1f (z %.1f..%.1f) overhang %s' % (s, b[0][0] - b[-1][0], b[-1][0], b[0][0], ['%.2f' % (h - b[-1][2]['band']) for h in after if h]))

# Anything white in front of the cloth, seen from outside over the whole crease, and how deep the band lies under it.
g = NEW[1:].reshape(M, N, 3); ng = vnormals(shell)[1:].reshape(M, N, 3); zone = (np.abs(both(past)) < 14)[None] & (to_hem > .8) & (to_hem < 28); bt, st = trees[band.name], trees[shell.name]; seen = rays = 0; deep_ = []
views = [unit(np.array([v_])) [0] for v_ in ((-1, -.6, .5), (1, -.6, .5), (-.6, -1, .2), (.6, -1, .2), (-.5, -.4, 1), (.5, -.4, 1), (-1, 0, .3), (1, 0, .3))]
for x, n_ in zip(g[zone], ng[zone]):
    for d_ in [n_] + [v_ for v_ in views if v_ @ n_ > .25]:
        rays += 1; a_ = bt.ray_cast(V(x + d_ * 8), V(-d_), 8.6); b_ = st.ray_cast(V(x + d_ * 8), V(-d_), 8.6)
        if a_[0] and (not b_[0] or a_[3] < b_[3]) and np.linalg.norm(hem_pts - np.array(a_[0]), axis=1).min() > 1.2 and skin.find_nearest(a_[0])[3] < .6: seen += 1
    h = bt.ray_cast(V(x - n_ * 1e-3), V(-n_), 5); deep_.append((h[3] if h[0] else 9, np.linalg.norm(np.abs(x) - (29.4, 21.4, 95.9))))
deep_ = np.array(deep_); print('CREASE rays from outside %d, band seen through the cloth %d; band lies at least %.2f mm under the cloth (%.2f within 1.5 mm of the old specks)' % (rays, seen, deep_[:, 0].min(), deep_[deep_[:, 1] < 1.5, 0].min() if (deep_[:, 1] < 1.5).any() else -1))
wide = []
for k in ('04', '05', '06', '07', '08'):
    a_, b_, p = (C.coords(ob('Veil | ruffle petal L%02d' % (int(k) + o_)))[:, [0, 2]] for o_ in (-1, 1, 0)); u_ = unit((b_.mean(0) - a_.mean(0))[None])[0]; w_ = p @ np.array((-u_[1], u_[0])); wide.append(round(float(np.ptp(w_)), 2))
print('WING lobes 04-08, full width across the rim in the front view', wide)
every = np.concatenate([C.coords(o) for _, o in C.meshes('Col_Veil')]); k = np.abs(every[:, 2] - 45) < .35; print('WIDTH of the veil with ruffles at z 45: %.2f' % np.abs(every[k, 0]).max(), 'LEAD lobe tip z %.2f' % C.coords(ob(order[0]))[:, 2].max())

C.save_stage('step2_veil.blend')
json.dump(C.fingerprint(), open(os.path.join(C.CHECK, 'step2_fingerprint.json'), 'w'), indent=0)
print('SAVED')
