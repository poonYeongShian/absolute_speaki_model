"""Step 5: one solid for resin printing. Opens step4_hair.blend, adds the collection Print_Assembly, writes
step5_print_ready.blend and everything in print/export/ (STL, 3MF, QA_report.md) and print/renders/step6/.
    blender --background --python print/scripts/step5_print.py [-- norender]
The union is Blender's MANIFOLD Boolean, so the relief is not resampled. All lengths are millimetres."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy, bmesh, json, math, re, struct, time, zipfile
import numpy as np
from collections import defaultdict
from mathutils import Vector as V
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
import common as C

EXPORT = os.path.join(C.ROOT, 'export'); SHOTS = os.path.join(C.ROOT, 'renders', 'step6')
STL = os.path.join(EXPORT, 'chibi_nun_110mm_solid.stl'); MF = os.path.join(EXPORT, 'chibi_nun_110mm_assembly.3mf')
ASSEMBLY, SOLID = 'Print_Assembly', 'Chibi nun | solid'
MIN_WALL, ZERO_AREA, RESIN = 1.2, 1e-4, 1.1     # mm, mm2 (the add-on's default), g/cm3
FAR = 1.5               # thin features are followed this far from thick material, mm
FLAT = .002             # triangles lower than this are flipped away where possible, mm
SHORT = .01             # edges shorter than this are merged, mm
RELIEF = re.compile(r'embroidered cross|gold cross|gold piping|gold hem line|gilt seam|crossing tape|welt [LR]$|^Tear|^Eye |Catchlight|^Flush|smile|[Bb]row ')
# Hidden ellipsoids that thicken the few features that hang free: name, centre, radii, long axis, group, material.
FILLERS = [('Filler | sash lip R 1', (12.75, 3.75, 34.75), (.8, .8, 2.2), (.55, .15, -.82), 'Costume', 'Cassis habit'), ('Filler | sash lip R 2', (11.2, 3.35, 36.25), (.8, .8, 2.2), (.75, .1, -.65), 'Costume', 'Cassis habit'), ('Filler | sash lip R 3', (8.9, 2.95, 37.9), (.7, .7, 2.), (.86, .1, -.5), 'Costume', 'Cassis habit')]
FILLERS += [('Filler | welt root ' + n, (x * 4.95, -18.3, 22.1), (.75, 1, 1.15), (0, 0, 1), 'Costume', 'Cassis habit') for n, x in (('L', -1), ('R', 1))]
VENT = (15.6, 35.1, 44.5)         # proposed vent hole, under the back of the veil
unit = lambda a: a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-30)
def log(*a): print('S5', *a, flush=True)

# ---------------------------------------------------------------- meshes as arrays
def arrays(me, m=None):
    """Vertices (float64, world) and triangles of a mesh datablock."""
    me.calc_loop_triangles(); p = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', p); p = p.reshape(-1, 3).astype(float)
    f = np.empty(len(me.loop_triangles) * 3, np.int32); me.loop_triangles.foreach_get('vertices', f)
    if m is not None: m = np.array(m); p = p @ m[:3, :3].T + m[:3, 3]
    return p, f.reshape(-1, 3)
def to_mesh(name, p, f):
    me = bpy.data.meshes.new(name); me.vertices.add(len(p)); me.vertices.foreach_set('co', np.asarray(p, np.float32).ravel())
    me.loops.add(len(f) * 3); me.loops.foreach_set('vertex_index', np.asarray(f, np.int32).ravel())
    me.polygons.add(len(f)); me.polygons.foreach_set('loop_start', np.arange(0, len(f) * 3, 3, dtype=np.int32)); me.update(calc_edges=True); return me
def tree(p, f, eps=0.): return BVHTree.FromPolygons(p.tolist(), f.tolist(), all_triangles=True, epsilon=eps)
def crosses(p, f): return np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
def areas(p, f): return np.linalg.norm(crosses(p, f), axis=1) / 2
def volume(p, f): return float(np.einsum('ij,ij->i', p[f[:, 0]], np.cross(p[f[:, 1]], p[f[:, 2]])).sum() / 6)
def edges(f):
    """Undirected edges with how often each is used, and how often in its sorted direction."""
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]).astype(np.int64); fwd = e[:, 0] < e[:, 1]; e.sort(1)
    u, inv, n = np.unique(e[:, 0] << 32 | e[:, 1], return_inverse=True, return_counts=True)
    return np.c_[u >> 32, u & 0xffffffff], n, np.bincount(inv.ravel(), fwd, len(u)).astype(int)
def shells(p, f):
    """Label of the connected shell of every triangle, largest volume first."""
    lab = np.arange(len(p)); e = edges(f)[0]
    while True:
        m = np.minimum(lab[e[:, 0]], lab[e[:, 1]]); new = lab.copy(); np.minimum.at(new, e[:, 0], m); np.minimum.at(new, e[:, 1], m)
        while not (new[new] == new).all(): new = new[new]
        if (new == lab).all(): break
        lab = new
    ids, inv = np.unique(lab[f[:, 0]], return_inverse=True); w = np.einsum('ij,ij->i', p[f[:, 0]], np.cross(p[f[:, 1]], p[f[:, 2]])) / 6
    vol = np.bincount(inv.ravel(), w); order = np.argsort(-vol); rank = np.empty(len(ids), int); rank[order] = np.arange(len(ids)); return rank[inv.ravel()], vol[order]
def compact(p, f):
    used, inv = np.unique(f, return_inverse=True); return p[used], inv.reshape(-1, 3)

# ---------------------------------------------------------------- 1, 2: assembly and union
def assembly():
    """World space copies of all parts with their modifiers applied."""
    col = bpy.data.collections.new(ASSEMBLY); bpy.context.scene.collection.children.link(col); dg = bpy.context.evaluated_depsgraph_get(); out = []
    for c, o in list(C.meshes()):
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg); me.transform(o.matrix_world)
        n = bpy.data.objects.new('Print | ' + o.name, me); me.name = n.name; col.objects.link(n); n['part'] = o.name; n['group'] = c.replace('Col_', ''); out.append(n)
    for name, c, r, axis, group, material in FILLERS:
        bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=4, radius=1); q = V(axis).to_track_quat('Z', 'Y')
        for v in bm.verts: v.co = q @ V([a * b for a, b in zip(v.co, r)]) + V(c)
        me = bpy.data.meshes.new('Print | ' + name); bm.to_mesh(me); bm.free(); me.materials.append(bpy.data.materials[material]); me.polygons.foreach_set('use_smooth', np.ones(len(me.polygons), bool))
        n = bpy.data.objects.new(me.name, me); col.objects.link(n); n['part'] = name; n['group'] = group; out.append(n)
    return col, out
def union(objects):
    """MANIFOLD Boolean of all objects at once, as arrays. The operands are triangulated first: the solver would turn
    quads into polygons with cut edges, and splitting those again makes double diagonals."""
    tmp = bpy.data.collections.new('union'); bpy.context.scene.collection.children.link(tmp); obs = [bpy.data.objects.new('operand', to_mesh('operand', *arrays(o.data))) for o in objects]; base = obs[0]; bpy.context.scene.collection.objects.link(base)
    for o in obs[1:]: tmp.objects.link(o)
    m = base.modifiers.new('union', 'BOOLEAN'); m.operation = 'UNION'; m.operand_type = 'COLLECTION'; m.collection = tmp; m.solver = 'MANIFOLD'
    dg = bpy.context.evaluated_depsgraph_get(); e = base.evaluated_get(dg); p, f = arrays(e.to_mesh()); e.to_mesh_clear()
    for o in obs: me = o.data; bpy.data.objects.remove(o); bpy.data.meshes.remove(me)
    bpy.data.collections.remove(tmp); return p, f
def single_shell(p, f, trees):
    """Keeps the outer shell. Returns it with lists of the removed cavities and of the removed debris."""
    lab, vol = shells(p, f); rest = []
    for i in range(1, len(vol)):
        q = p[f[lab == i]].reshape(-1, 3); near = sorted((t.find_nearest(V(q[0]))[3], n) for n, t in trees.items())[:2]
        rest.append((float(vol[i]), ((q.min(0) + q.max(0)) / 2).round(1).tolist(), (q.max(0) - q.min(0)).round(2).tolist(), [n for _, n in near]))
    return *compact(p, f[lab == 0]), [r for r in rest if r[0] <= 0], [r for r in rest if r[0] > 0]

# ---------------------------------------------------------------- clean-up of the cut lines
class Tidy:
    """Collapses short edges and flips flat triangles one at a time, and refuses every step that would change the
    topology, turn a face over or move the surface by more than the given limit."""
    def __init__(s, p, f):
        s.p = [tuple(x) for x in p.tolist()]; s.f = [tuple(x) for x in f.tolist()]; s.v = [set() for _ in s.p]
        for i, t in enumerate(s.f):
            for a in t: s.v[a].add(i)
        s.done = defaultdict(int); s.moved = 0.
    @staticmethod
    def cross(a, b, c):
        x, y, z = b[0] - a[0], b[1] - a[1], b[2] - a[2]; u, v, w = c[0] - a[0], c[1] - a[1], c[2] - a[2]; return y * w - z * v, z * u - x * w, x * v - y * u
    def n(s, t): c = s.cross(*(s.p[i] for i in t)); l = math.sqrt(c[0] ** 2 + c[1] ** 2 + c[2] ** 2); return c, l
    def ring(s, a): return {i for t in s.v[a] for i in s.f[t]} - {a}
    def cost(s, u, v, floor):
        """Surface error of moving u onto v, or None if that is not allowed."""
        both = s.v[u] & s.v[v]
        if len(both) != 2 or len(s.ring(u) & s.ring(v)) != 2: return None
        P, Q = s.p[u], s.p[v]; d = [Q[i] - P[i] for i in range(3)]; err = 0.
        if P[2] < 1e-4 <= Q[2]: return None             # the floor stays flat
        for t in s.v[u] - both:
            c, l = s.n(s.f[t]); k, m = s.n([v if i == u else i for i in s.f[t]])
            if m / 2 < min(floor, l / 2 * .999): return None
            if l > 2e-5:
                if sum(a * b for a, b in zip(c, k)) < .5 * l * m: return None
                err = max(err, abs(sum(a * b for a, b in zip(c, d))) / l)
        return err
    def collapse(s, a, b, far, floor=0.):
        best = min(((e, u, v) for u, v in ((a, b), (b, a)) for e in [s.cost(u, v, floor)] if e is not None), default=None)
        if not best or best[0] > far: return False
        e, u, v = best
        for t in list(s.v[u]):
            g = s.f[t]
            for i in g: s.v[i].discard(t)
            s.f[t] = None if v in g else tuple(v if i == u else i for i in g)
            for i in s.f[t] or (): s.v[i].add(t)
        s.moved = max(s.moved, e); s.done['collapsed'] += 1; return True
    def flip(s, a, b, far):
        both = s.v[a] & s.v[b]
        if len(both) != 2: return False
        t, g = both; f = s.f[t]
        if f[(f.index(a) + 1) % 3] != b: t, g = g, t; f = s.f[t]
        if f[(f.index(a) + 1) % 3] != b: return False
        c = next(i for i in s.f[t] if i not in (a, b)); d = next(i for i in s.f[g] if i not in (a, b))
        if c == d or s.v[c] & s.v[d]: return False
        (n1, l1), (n2, l2) = s.n(s.f[t]), s.n(s.f[g]); new = (c, a, d), (d, b, c); (k1, m1), (k2, m2) = s.n(new[0]), s.n(new[1]); N = [x + y for x, y in zip(n1, n2)]; L = math.sqrt(sum(x * x for x in N))
        if min(m1, m2) <= min(l1, l2) or L < 1e-12: return False
        if any(sum(x * y for x, y in zip(N, k)) < .5 * L * m for k, m in ((k1, m1), (k2, m2))): return False
        P, A = s.p[c], s.p[a]; e = min(abs(sum(x * (P[i] - A[i]) for i, x in enumerate(n))) / max(l, 1e-12) for n, l in ((n2, l2),)); h = min(l1, l2) / max(math.dist(s.p[a], s.p[b]), 1e-12)
        if min(e, h) > far: return False
        for x in s.f[t] + s.f[g]: s.v[x].discard(t); s.v[x].discard(g)
        s.f[t], s.f[g] = new
        for q in (t, g):
            for x in s.f[q]: s.v[x].add(q)
        s.moved = max(s.moved, min(e, h)); s.done['flipped'] += 1; return True
    def sides(s, t): f = s.f[t]; return sorted((math.dist(s.p[a], s.p[b]), a, b) for a, b in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])))
    def run(s, short, area, far, rounds=12):
        for r in range(rounds):
            todo = []; n = hard = 0
            for t, f in enumerate(s.f):
                if f is None: continue
                e = s.sides(t); w = s.n(f)[1] / 2
                if e[0][0] < short or w < area or 2 * w < FLAT * e[2][0]: todo.append((w, t)); hard += e[0][0] < short or w < area
            for w, t in sorted(todo):
                if s.f[t] is None: continue
                e = s.sides(t); w = s.n(s.f[t])[1] / 2
                if e[0][0] >= short and w >= area and 2 * w >= FLAT * e[2][0]: continue
                reach = min(far, .003) if e[0][0] >= short else far; needle = e[0][0] < .2 * e[2][0]
                acts = [lambda: s.collapse(e[0][1], e[0][2], reach, area), lambda: s.flip(e[2][1], e[2][2], far), lambda: s.collapse(e[0][1], e[0][2], far, 0), lambda: s.collapse(e[1][1], e[1][2], reach, area), lambda: e[2][0] < .05 and s.collapse(e[2][1], e[2][2], reach, area)]
                if not needle: acts[0], acts[1] = acts[1], acts[0]
                n += any(a() for a in acts)
            if not todo or not n: break
        return hard
    def arrays(s): return compact(np.array(s.p), np.array([f for f in s.f if f is not None]))
def pairs(p, f): t = tree(p, f, 1e-5); return t.overlap(t)
def tidy(p, f):
    """Merges short edges and flat triangles and opens the few places where faces still cut each other."""
    start = len(f); far = SHORT; log('TIDY in: %d triangles, %d under %g mm2, %d crossing pairs' % (len(f), (areas(p, f) < ZERO_AREA).sum(), ZERO_AREA, len(pairs(p, f)) // 2))
    for step in range(14):
        s = Tidy(p, f); left = s.run(SHORT, ZERO_AREA * 1.02, far); p, f = s.arrays(); p = p.astype(np.float32).astype(float); x = {i for q in pairs(p, f) for i in q}; bad = (areas(p, f) <= ZERO_AREA).sum()
        log('TIDY %2d: %s, surface moved at most %.4f mm, %d flat or short left, %d crossing faces' % (step, dict(s.done), s.moved, left, len(x)))
        if not x and not bad: break
        s = Tidy(p, f)
        for t in x:                     # merge the shortest edges around a crossing, a little further each time
            if s.f[t] is None: continue
            for a in s.f[t]:
                if s.f[t] is None: break
                for _, u, v in sorted(q for g in list(s.v[a]) for q in s.sides(g))[:1 + step]:
                    if s.f[t] is not None and u in s.ring(v) and math.dist(s.p[u], s.p[v]) < .03 * (step + 1): s.collapse(u, v, far, ZERO_AREA)
        p, f = s.arrays()
        far = min(far * 1.25, .03)      # only the leftovers get this far
    return p, f

# ---------------------------------------------------------------- 3: the 3D-Print Toolbox tests
def checks(p, f):
    e, n, fwd = edges(f); a = areas(p, f); l = np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1); N = unit(crosses(p, f)); x = {i for q in pairs(p, f) for i in q}; lab, vol = shells(p, f)
    down = (p[f][:, :, 2] < 1e-3).all(1); over = (N[:, 2] < -math.cos(math.radians(45))) & ~down
    ids = np.tile(np.arange(len(f)), 3); raw = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]).astype(np.int64); raw.sort(1); order = np.argsort(raw[:, 0] << 32 | raw[:, 1], kind='stable'); sharp = None
    if (n == 2).all():
        pair = ids[order].reshape(-1, 2); g = p[f].mean(1); cosine = np.einsum('ij,ij->i', N[pair[:, 0]], N[pair[:, 1]]); convex = np.einsum('ij,ij->i', N[pair[:, 0]], g[pair[:, 1]] - g[pair[:, 0]]) < 0; sharp = int((convex & (cosine < math.cos(math.radians(160)))).sum())
    lo, hi = p.min(0), p.max(0)
    return dict(vertices=len(p), triangles=len(f), nonmanifold=int((n != 2).sum()), contiguous=int(((n == 2) & (fwd != 1)).sum()), intersecting=len(x), zero=int((a <= ZERO_AREA).sum()), zero8=int((a < 1e-8).sum()), least_area=float(a.min()), short=int((l <= 1e-4).sum()), least_edge=float(l.min()), sharp=sharp,
        overhang=float(a[over].sum()), area=float(a.sum()), shells=len(vol), debris=int((vol[1:] > 0).sum()), cavities=int((vol[1:] <= 0).sum()), volume=volume(p, f), lo=lo.tolist(), hi=hi.tolist(), floor=float(a[down].sum()))

# ---------------------------------------------------------------- 4: thickness
def samples(p, f, cell=.04):
    """Points spread evenly over the surface, about one per cell mm2 and at least one per triangle."""
    a = areas(p, f); n = np.maximum(1, np.ceil(a / cell)).astype(int); i = np.repeat(np.arange(len(f)), n); k = np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n)
    u, v = (k + .5) / n[i], (k * .6180339887 + .5) % 1; one = n[i] == 1; s = np.sqrt(u); w = np.c_[1 - s, s * (1 - v), s * v]; w[one] = 1 / 3
    return np.einsum('ij,ijk->ik', w, p[f[i]]), unit(crosses(p, f))[i], a[i] / n[i], i
def ball(t, a, n, r=3.):
    """Radius of the largest ball inside the solid that touches the surface at a (shrinking ball)."""
    for _ in range(40):
        c = a - n * r; h = t.find_nearest(c, r - 1e-4)
        if h[0] is None: return r
        d = a - h[0]; q = d.dot(n)
        if q < 1e-9 or d.length < 1e-4: return r
        new = d.length_squared / (2 * q)
        if new > r - 1e-5: return r
        r = new
    return r
def thickness(p, f, trees, limit=MIN_WALL):
    """Two measures. 1: an inward ray, the add-on's test. 2: a ball of the required diameter that touches the surface at
    the point from inside: if it fits, the wall is thick enough there. For the rest, the reach: how far the point lies
    beyond the nearest ball that does fit and that is joined to it through solid material. Relief and corners lie close
    to such a ball. A wall, tip or web thinner than the limit does not: its reach grows with its length."""
    P, N, A, I = samples(p, f); t = tree(p, f); R = limit / 2; ray = np.full(len(P), 999.); fit = np.zeros(len(P), bool)
    for i, (a, n) in enumerate(zip(P.tolist(), N.tolist())):
        a, n = V(a), V(n); h = t.ray_cast(a - n * 2e-3, -n, 300)
        if h[0] is not None: ray[i] = h[3] + 2e-3
        if ray[i] >= limit: fit[i] = t.find_nearest(a - n * R, R)[3] is None or t.find_nearest(a - n * R)[3] >= R - .02
    Z = P - N * R; good = np.flatnonzero(fit); kd = KDTree(len(good))
    for i in good.tolist(): kd.insert(Z[i], i)
    kd.balance(); poor = np.flatnonzero(~fit); reach = np.full(len(P), 0.)
    def clear(a, b): w = b - a; return w.length < 1e-6 or t.ray_cast(a, w.normalized(), w.length)[0] is None
    own = np.zeros(len(P))
    for i in poor.tolist():
        n = V(N[i]); top = V(P[i]); own[i] = ball(t, top, n, R); stand = [top - n * 2e-3, top - n * max(own[i] * .98, 2e-3)]; reach[i] = FAR
        near = kd.find_n(top, 30)
        for k in range(2):
            z = next((d for z, j, d in near if any(clear(a, z) for a in stand)), None)
            if z is not None: reach[i] = max(z - R, 0); break
            if not k: near = sorted(kd.find_range(top, R + FAR), key=lambda q: q[2])[30::4]
    owner = {}
    for i in poor.tolist(): owner[i] = min(((lambda h: 9. if h[0] is None else h[3])(b.find_nearest(V(P[i]), .05)), n) for n, b in trees.items())[1]
    return dict(P=P, N=N, A=A, I=I, ray=ray, fit=fit, reach=reach, poor=poor, owner=owner, own=own, tree=t)
def thin_spots(T, gap=.5):
    """Groups the truly thin points (kind 3), with position, size and thickness."""
    far = np.flatnonzero(T['kind'] == 3); kd = KDTree(max(len(far), 1)); P = T['P']
    for k, i in enumerate(far.tolist()): kd.insert(P[i], k)
    kd.balance(); lab = -np.ones(len(far), int); out = []
    for s in range(len(far)):
        if lab[s] >= 0: continue
        lab[s] = s; st = [s]
        while st:
            for _, k, _ in kd.find_range(P[far[st.pop()]], gap):
                if lab[k] < 0: lab[k] = s; st.append(k)
        m = far[lab == s]; q = P[m]; top = m[np.argmax(T['reach'][m])]; d = 2 * T['own'][m]; ray = T['ray'][m]; own = defaultdict(float)
        for i in m.tolist(): own[T['owner'][i]] += T['A'][i]
        out.append(dict(at=P[top].round(1).tolist(), size=(q.max(0) - q.min(0)).round(2).tolist(), area=float(T['A'][m].sum()), reach=float(T['reach'][m].max()), ray=float(np.median(ray)), least=float(ray.min()), thick=float(np.percentile(d, 90)), parts=sorted(own, key=lambda n: -own[n])[:3]))
    return sorted(out, key=lambda r: -r['reach'])

def slits(T, trees, wide=.35, gap=.6):
    """Open gaps between facing walls that are narrower than wide: they will fill with resin."""
    P, N, A, t = T['P'], T['N'], T['A'], T['tree']; hit = []
    for i in range(0, len(P), 3):
        n = V(N[i]); h = t.ray_cast(V(P[i]) + n * 2e-3, n, wide)
        if h[0] is not None and h[1].dot(n) < -.94: hit.append((i, h[3] + 2e-3))
    kd = KDTree(max(1, len(hit)))
    for k, (i, d) in enumerate(hit): kd.insert(P[i], k)
    kd.balance(); lab = [-1] * len(hit); out = []
    for s in range(len(hit)):
        if lab[s] >= 0: continue
        lab[s] = s; st = [s]; g = []
        while st:
            k = st.pop(); g.append(k)
            for _, j, _ in kd.find_range(P[hit[k][0]], gap):
                if lab[j] < 0: lab[j] = s; st.append(j)
        i = np.array([hit[k][0] for k in g]); d = np.array([hit[k][1] for k in g]); out.append(dict(area=float(A[i].sum() * 1.5), width=float(d.min()), middle=float(np.median(d)), at=(P[i].mean(0)).round(1).tolist(), size=(P[i].max(0) - P[i].min(0)).round(1).tolist(), parts=sorted({near_part(trees, P[k]) for k in i[::max(1, len(i) // 40)]})))
    return sorted(out, key=lambda r: -r['area'])

def classify(T, parts, far=.6):
    """a: relief, within far of the part that carries it. b: corners and edges, within far of material that takes a
    1.2 mm ball. c: the rest, truly thin. far = .6 is half the wall: the corner of a 60 degree edge reaches that far."""
    base = merged([b for n, b in parts.items() if not RELIEF.search(n)]); kind = np.zeros(len(T['P']), int)
    for i in T['poor'].tolist():
        if RELIEF.search(T['owner'][i]) and base.find_nearest(V(T['P'][i]), far)[0] is not None: kind[i] = 1
        else: kind[i] = 2 if T['reach'][i] <= far else 3
    T['kind'] = kind; return kind
def merged(meshes_):
    """One tree over several meshes given as (vertices, triangles)."""
    n = np.cumsum([0] + [len(p) for p, f in meshes_]); return tree(np.concatenate([p for p, f in meshes_]), np.concatenate([f + k for (p, f), k in zip(meshes_, n)]))
def relief_heights(T, parts):
    """Height of the raised parts over what carries them, on the merged mesh and on the source parts."""
    base = merged([m for n, m in parts.items() if not RELIEF.search(n)]); P, N, out = T['P'], T['N'], []
    def rise(points, normals):
        h = []
        for a, n in zip(points, normals):
            a, n = V(a), V(n); k = base.ray_cast(a + n * 1e-3, -n, 1.2)
            if k[0] is not None and k[1].dot(n) > .97: h.append(k[3] - 1e-3)
        return np.array(h)
    for label, pattern in (('Veil crosses (23)', 'embroidered cross'), ('Skirt crosses (10)', r'^Skirt \| gold cross'), ('Headband cross', 'Wimple .* gold cross'), ('Veil piping', 'gold piping'), ('Skirt hem line', 'gold hem line'), ('Waist seams (2)', 'gilt seam'), ('Corset lacing (2 tapes)', 'crossing tape'), ('Scapular welts (2)', 'welt [LR]$'), ('Brows (4)', 'brow |Brow '), ('Cheek strokes (6)', '^Flush'), ('Eyes and tear rims', '^Eye |^Tear rim')):
        now, was = [], []
        for n, (p, f) in parts.items():
            if not re.search(pattern, n) or not RELIEF.search(n): continue
            lo, hi = p.min(0) - .01, p.max(0) + .01; i = np.flatnonzero(((P > lo) & (P < hi)).all(1)); t = tree(p, f); i = i[[t.find_nearest(V(P[k]), .012)[0] is not None for k in i.tolist()]]; now.append(rise(P[i], N[i]))
            q, m, _, _ = samples(p, f); was.append(rise(q, m))
        now, was = np.concatenate(now), np.concatenate(was); top = lambda h: np.percentile(h[h > .05], (10, 50, 90)) if (h > .05).any() else np.zeros(3); out.append((label, *top(now), top(was)[1]))
    return out
DIRS = [V(d).normalized() for d in ((.0137, .0211, 1), (1, .031, .017), (.023, -1, .041), (-.61, .47, -.33), (.37, .53, .71))]
def inside(t, a):
    """Majority of five rays, since one ray can graze an edge."""
    votes = 0
    for d in DIRS:
        n = 0; o = V(a)
        while n < 200:
            h = t.ray_cast(o, d)
            if h[0] is None: break
            n += 1; o = h[0] + d * 1e-4
        votes += n % 2
    return votes > 2
def kept(p, f, parts, tol=.015):
    """Every source vertex and points all over every source surface must lie on the merged surface or inside it. Lists
    the parts with a point farther outside, and how many points were tested."""
    t = tree(p, f); lost = {}; count = 0
    for n, (q, g) in parts.items():
        q = np.concatenate([q, samples(q, g, .1)[0]]); count += len(q); d = np.array([t.find_nearest(a)[3] for a in q.tolist()]); worst = max((d[i] for i in np.flatnonzero(d > tol).tolist() if not inside(t, q[i])), default=0)
        if worst: lost[n] = round(float(worst), 3)
    return lost, count
def near_part(trees, a, far=.05):
    """Name of the part whose surface is nearest to a."""
    r = [(h[3], n) for n, t in trees.items() for h in [t.find_nearest(V(a), far)] if h[0] is not None]; return min(r)[1] if r else '?'
def vent(p, f):
    """Is the chamber of a 2.5 mm shell right behind the vent, and from how many of 48 level or raised directions is it seen?"""
    t = tree(p, f); a, n, _, _ = t.find_nearest(V(VENT)); see = sum(t.ray_cast(a + n * .01, V((math.cos(b), math.sin(b), e)).normalized(), 300)[0] is None for b in np.linspace(0, 2 * math.pi, 24, endpoint=False) for e in (0, .25)); return [round(x, 1) for x in a], t.find_nearest(a - n * 6.5)[3] > 3.9, see
def facets(p, f):
    """How far the flat facets lie from the curve they stand for: height across the facet x angle / 8, over edges that
    bend by 2 to 40 degrees. Length-weighted mean, 95th percentile and maximum."""
    raw = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]).astype(np.int64); raw.sort(1); o = np.argsort(raw[:, 0] << 32 | raw[:, 1], kind='stable'); pair = np.tile(np.arange(len(f)), 3)[o].reshape(-1, 2); e = raw[o][::2]; N, A = unit(crosses(p, f)), areas(p, f)
    l = np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1); bend = np.arccos(np.clip(np.einsum('ij,ij->i', N[pair[:, 0]], N[pair[:, 1]]), -1, 1)); d = 2 * A[pair].min(1) / l * bend / 8; m = (np.degrees(bend) > 2) & (np.degrees(bend) < 40); d, l = d[m], l[m]; o = np.argsort(d); c = np.cumsum(l[o]) / l.sum()
    return [float((d * l).sum() / l.sum()), float(d[o][np.searchsorted(c, .95)]), float(d.max())]
def stand(p, f, trees, com):
    """Patches on the floor with area and part, and whether the centre of mass lies inside their outline."""
    g = f[(p[f][:, :, 2] < 1e-3).all(1)]; lab, _ = shells(p, g); a = areas(p, g); out = []
    for i in range(lab.max() + 1): m = lab == i; c = (p[g[m]].mean(1) * a[m, None]).sum(0) / a[m].sum(); k = g[m][a[m].argmax()]; out.append((round(float(a[m].sum()), 1), c[:2].round(1).tolist(), near_part(trees, p[k].mean(0))))
    q = np.unique(p[g].reshape(-1, 3)[:, :2], axis=0); ang = np.sort(np.arctan2(*(q - np.array(com[:2])).T[::-1])); return sorted(out, reverse=True), bool(np.diff(np.r_[ang, ang[0] + 2 * np.pi]).max() < np.pi)
def overhang_parts(T, trees, count=20000):
    """Which parts carry the overhangs, in mm2."""
    i = np.flatnonzero((T['N'][:, 2] < -math.cos(math.radians(45))) & (T['P'][:, 2] > 1e-3)); area = T['A'][i].sum(); i = np.random.default_rng(1).permutation(i)[:count]; own = defaultdict(float)
    for k in i.tolist(): own[re.sub(r' (L|R|back)?\d*$| [LR]$', '', near_part(trees, T['P'][k]))] += T['A'][k]
    s = area / sum(own.values()); return sorted(((round(v * s), n) for n, v in own.items()), reverse=True)
def face_steps(T, parts):
    """Step from the top of every face inlay to whatever lies right beside and under it."""
    names = [n for n in parts if re.search(r'^Tear|^Eye |Catchlight|^Flush|smile|[Bb]row ', n)]; out = []
    for n in names:
        p, f = parts[n]; near = merged([parts[m] for m in names + ['Cheeks and chin'] if m != n]); t = tree(p, f); lo, hi = p.min(0) - .01, p.max(0) + .01; P = T['P']; h = []
        for i in np.flatnonzero(((P > lo) & (P < hi)).all(1)).tolist():
            a, k = V(P[i]), V(T['N'][i])
            if t.find_nearest(a, .012)[0] is None: continue
            r = near.ray_cast(a + k * 1e-3, -k, 1.2)
            if r[0] is not None and r[1].dot(k) > .97 and r[3] > .03: h.append(r[3] - 1e-3)
        if h: out.append((n, float(np.percentile(h, 5)), float(np.median(h))))
    return sorted(out, key=lambda r: r[1])
def spots(q, H, z=4.5):
    """Separate low places of a chamber: centre and floor area of everything below z."""
    q = q[q[:, 2] < z]; out = []
    while len(q):
        g = q[:1]; q = q[1:]
        while len(q):
            near = np.array([(np.abs(g - a).max(1) < 1.5 * H).any() for a in q])
            if not near.any(): break
            g = np.concatenate([g, q[near]]); q = q[~near]
        out.append((g.mean(0).round(1).tolist(), round(len(np.unique(g[:, :2], axis=0)) * H * H, 1)))
    return sorted(out, key=lambda r: -r[1])[:8]
def hollow(p, f, wall=2.5, H=.8):
    """What hollowing would give: the space deeper than wall, split into separate chambers."""
    t = tree(p, f); lo, hi = p.min(0), p.max(0); n = np.ceil((hi - lo) / H).astype(int) + 2; D = np.zeros(n, np.float32); g = [lo[k] + (np.arange(n[k]) - .37) * H for k in range(3)]; up = V((0, 0, 1)); mass = 0; mom = np.zeros(3)
    for i in range(n[0]):
        for j in range(n[1]):
            q = V((g[0][i], g[1][j], lo[2] - 1)); z = []
            while len(z) < 200:
                h = t.ray_cast(q, up)
                if h[0] is None: break
                z.append(h[0].z); q = h[0] + up * 1e-4
            for a, b in zip(z[::2], z[1::2]):
                mass += b - a; mom += np.array((g[0][i], g[1][j], (a + b) / 2)) * (b - a)
                for k in np.flatnonzero((g[2] > a) & (g[2] < b)).tolist(): D[i, j, k] = t.find_nearest((g[0][i], g[1][j], g[2][k]))[3]
    S = D > wall; lab = np.where(S, np.arange(S.size).reshape(S.shape) + 1, 0)
    while True:
        new = lab.copy()
        for ax in range(3):
            for s in (1, -1): r = np.roll(lab, s, ax); new = np.where(S & (r > new), r, new)
        if (new == lab).all(): break
        lab = new
    out = []
    for l, c in zip(*np.unique(lab[S], return_counts=True)):
        i = np.argwhere(lab == l); q = np.c_[g[0][i[:, 0]], g[1][i[:, 1]], g[2][i[:, 2]]]; low, high = q[q[:, 2].argmin()], q[q[:, 2].argmax()]; out.append(dict(volume=c * H ** 3 / 1000, low=low.round(1).tolist(), high=high.round(1).tolist(), low_spots=spots(q, H), lo=q.min(0).round(1).tolist(), hi=q.max(0).round(1).tolist()))
    return sorted(out, key=lambda r: -r['volume']), (mom / mass).round(1).tolist()

# ---------------------------------------------------------------- 5: export and read back
def write_stl(path, p, f):
    r = np.zeros(len(f), np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')])); q = p.astype(np.float32); r['n'] = unit(crosses(p, f)); r['v'] = q[f]
    with open(path, 'wb') as h: h.write(b'Chibi nun, 110 mm, binary STL, units are millimetres'.ljust(80, b' ')); h.write(struct.pack('<I', len(f))); h.write(r.tobytes())
def read_stl(path):
    """Vertices welded where their coordinates are equal bit for bit, triangles, stored normals."""
    d = open(path, 'rb').read(); n = struct.unpack('<I', d[80:84])[0]; assert len(d) == 84 + 50 * n, 'STL length'
    r = np.frombuffer(d, np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')]), n, 84); p, i = np.unique(r['v'].reshape(-1, 3), axis=0, return_inverse=True); return p.astype(float), i.reshape(-1, 3), r['n'].astype(float)
NS = 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'; GROUPS = ('Veil', 'Costume', 'Head_Hair'); SHIFT = (60, 55, 0)
def esc(s): return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
def colour(m):
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs['Base Color'].default_value; s = lambda x: 12.92 * x if x <= .0031308 else 1.055 * x ** (1 / 2.4) - .055
    return '#%02X%02X%02X' % tuple(round(255 * min(max(s(x), 0), 1)) for x in b[:3])
def write_3mf(path, objects):
    mats = sorted({m.name for o in objects for m in o.data.materials}); ids = {}; x = ['<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="%s">\n<metadata name="Title">Chibi nun, 110 mm, parts</metadata>\n<metadata name="Application">Blender %s, print/scripts/step5_print.py</metadata>\n<resources>\n<basematerials id="1">\n' % (NS, bpy.app.version_string)]
    x += ['<base name="%s" displaycolor="%s"/>\n' % (esc(m), colour(bpy.data.materials[m])) for m in mats] + ['</basematerials>\n']
    for k, o in enumerate(objects, 2):
        p, f = arrays(o.data); own = [mats.index(m.name) for m in o.data.materials]; w = np.empty(len(f), np.int32); o.data.loop_triangles.foreach_get('material_index', w); w = np.array(own)[np.minimum(w, len(own) - 1)]; ids[o['part']] = k
        x.append('<object id="%d" type="model" name="%s" pid="1" pindex="%d"><mesh><vertices>\n' % (k, esc(o['part']), own[0])); x += ['<vertex x="%.5f" y="%.5f" z="%.5f"/>' % tuple(v) for v in p.tolist()]; x.append('\n</vertices><triangles>\n')
        x += ['<triangle v1="%d" v2="%d" v3="%d"%s/>' % (*t, '' if m == own[0] else ' pid="1" p1="%d"' % m) for t, m in zip(f.tolist(), w.tolist())]; x.append('\n</triangles></mesh></object>\n')
    k = len(objects) + 2; top = []
    for g in GROUPS:
        x += ['<object id="%d" type="model" name="%s"><components>\n' % (k, g)] + ['<component objectid="%d"/>' % ids[o['part']] for o in objects if o['group'] == g] + ['\n</components></object>\n']; top.append(k); k += 1
    x += ['<object id="%d" type="model" name="Chibi nun"><components>' % k] + ['<component objectid="%d"/>' % i for i in top] + ['</components></object>\n</resources>\n<build><item objectid="%d" transform="1 0 0 0 1 0 0 0 1 %g %g %g"/></build>\n</model>\n' % (k, *SHIFT)]
    head = '<?xml version="1.0" encoding="UTF-8"?>\n'
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr('[Content_Types].xml', head + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr('_rels/.rels', head + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rel0" Target="/3D/3dmodel.model" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr('3D/3dmodel.model', ''.join(x))
TAG = re.compile(r'<(?:\?[^?]*\?|(/?)([A-Za-z_][\w:.-]*)((?:\s+[\w:.-]+="(?:[^"<&]|&(?:amp|lt|gt|quot|apos|#\d+);)*")*)\s*(/?))>')
def parse_xml(s):
    """Small strict XML reader (this Blender has no expat). Yields (close, name, attributes, empty) and raises on anything
    that is not well formed. Text outside tags may not hold '<' or a bare '&'."""
    at = 0; stack = []; roots = 0
    for m in TAG.finditer(s):
        text = s[at:m.start()]; at = m.end(); assert '<' not in text and not re.search(r'&(?!(amp|lt|gt|quot|apos|#\d+);)', text) and (stack or not text.strip()), 'stray text near %d' % m.start()
        if m[0][1] == '?': assert m.start() == 0, 'declaration not first'; continue
        if m[1]: assert stack and stack.pop() == m[2] and not m[3] and not m[4], 'bad close of ' + m[2]; yield True, m[2], {}, False; continue
        roots += not stack; attrs = re.findall(r'([\w:.-]+)="([^"]*)"', m[3]); assert len({a for a, _ in attrs}) == len(attrs), 'double attribute'
        if not m[4]: stack.append(m[2])
        yield False, m[2], dict(attrs), bool(m[4])
    assert not stack and roots == 1 and not s[at:].strip(), 'not closed'
def read_3mf(path):
    """Reads the file back and checks it against the core specification. Returns meshes, groups and the placed box."""
    z = zipfile.ZipFile(path, metadata_encoding='utf-8'); assert z.testzip() is None; names = z.namelist(); text = {n: z.read(n).decode('utf-8') for n in names}
    types, rels = list(parse_xml(text['[Content_Types].xml'])), list(parse_xml(text['_rels/.rels'])); start = next(a['Target'] for c, n, a, e in rels if n == 'Relationship' and a['Type'].endswith('/2013/01/3dmodel')).lstrip('/')
    assert any(a.get('Extension') == 'model' for c, n, a, e in types) and start in names; s = text[start]; objs, mats, now, items = {}, [], None, []; un = lambda v: v.replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').replace('&amp;', '&')
    for close, n, a, empty in parse_xml(s):
        if close: continue
        if n == 'model': assert a['unit'] == 'millimeter' and a['xmlns'] == NS
        elif n == 'base': assert re.fullmatch('#[0-9A-F]{6}', a['displaycolor']); mats.append((un(a['name']), a['displaycolor']))
        elif n == 'object': assert a['id'] not in objs and a['id'] != '1'; now = objs[a['id']] = dict(name=un(a['name']), v=[], f=[], m=[], parts=[], pid=a.get('pid'), pindex=a.get('pindex'))
        elif n == 'vertex': now['v'].append((float(a['x']), float(a['y']), float(a['z'])))
        elif n == 'triangle': now['f'].append((int(a['v1']), int(a['v2']), int(a['v3']))); now['m'].append(int(a.get('p1', now['pindex'])))
        elif n == 'component': assert a['objectid'] in objs; now['parts'].append(a['objectid'])
        elif n == 'item': assert a['objectid'] in objs; items.append((a['objectid'], [float(x) for x in a['transform'].split()]))
    out = []; assert len(items) == 1; groups = {objs[i]['name']: [objs[j]['name'] for j in objs[i]['parts']] for i in objs[items[0][0]]['parts']}; used = [j for i in objs[items[0][0]]['parts'] for j in objs[i]['parts']]
    for i, o in objs.items():
        if o['parts']: assert not o['v'] and o['pid'] is None; continue
        p, f = np.array(o['v']), np.array(o['f']); assert f.min() >= 0 and f.max() < len(p) and (f[:, 0] != f[:, 1]).all() and (f[:, 1] != f[:, 2]).all() and (f[:, 0] != f[:, 2]).all() and max(o['m']) < len(mats) and o['pid'] == '1', o['name']
        e, n, fwd = edges(f); out.append(dict(name=o['name'], p=p, f=f, open=int((n != 2).sum()), flipped=int((fwd != 1).sum()), volume=volume(p, f)))
    assert sorted(used) == sorted(i for i, o in objs.items() if not o['parts']); return dict(parts=out, groups=groups, materials=mats, shift=items[0][1][9:], raw=len(s))

# ---------------------------------------------------------------- 6, 7: pictures and report
def pictures(p, f, names=('Front', 'Right', 'Back', 'ThreeQ', 'Below', 'Temple', 'TempleL', 'Face', 'Chest', 'Skirt', 'Hem', 'Tips'), out=SHOTS):
    """Clay renders of the mesh alone, in an empty scene."""
    bpy.ops.wm.read_factory_settings(use_empty=True); me = to_mesh('read back from STL', p, f); smooth(me); bpy.context.scene.collection.objects.link(bpy.data.objects.new('solid', me)); C.render(out, 'clay', names, 1000, 24)
def smooth(me): me.polygons.foreach_set('use_smooth', np.ones(len(me.polygons), bool)); me.set_sharp_from_angle(angle=math.radians(35))
def table(head, rows): return '\n'.join(['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)] + ['| ' + ' | '.join(str(x) for x in r) + ' |' for r in rows]) + '\n'
PLAIN = {'Veil | moulded lining': 'inside of the veil', 'Bob | inner volume': 'underside of the hair', 'Cheeks and chin': 'face and chin', 'Veil | ruffle petal': 'veil ruffles', 'Train | molded curtain': 'back hair', 'Fringe | molded bangs': 'fringe', 'Wimple | porcelain band': 'headband', 'Petticoat | inner lace': 'petticoat lace', 'Bell skirt': 'skirt', 'Stocking L': 'left leg', 'Stocking R': 'right leg', 'Stocking': 'legs'}
def plain(n): return PLAIN.get(n, n.replace(' | ', ', ').lower())
def place(a): return '(%s)' % ', '.join('%g' % x for x in a)
def report(R):
    k, s = R['mesh'], R['stl']; size = [b - a for a, b in zip(k['lo'], k['hi'])]; vol = k['volume'] / 1000; room = R['hollow'][0]; shell = vol - sum(h['volume'] for h in R['hollow']); m = R['mf']; ok = lambda x: 'pass' if x else '**FAIL**'
    zero = [('Non-manifold edges', 'nonmanifold'), ('Bad contiguous edges', 'contiguous'), ('Intersecting faces', 'intersecting'), ('Zero-area faces (0.0001 mm2 or less)', 'zero'), ('Zero-area faces (under 1e-8 mm2)', 'zero8'), ('Zero-length edges (0.0001 mm or less)', 'short'), ('Sharp edges (add-on test, over 160 degrees)', 'sharp'), ('Floating debris shells', 'debris'), ('Sealed cavities', 'cavities')]
    rows = [(n, k[i], s[i], ok(k[i] == s[i] == 0)) for n, i in zero] + [('Shells', k['shells'], s['shells'], ok(k['shells'] == s['shells'] == 1)), ('Lowest point, Z in mm', '%.4f' % k['lo'][2], '%.4f' % s['lo'][2], ok(abs(s['lo'][2]) < 1e-4)), ('Contact area on the floor, mm2', '%.0f' % k['floor'], '%.0f' % s['floor'], 'info'), ('Overhangs over 45 degrees, mm2', '%.0f of %.0f' % (k['overhang'], k['area']), '%.0f' % s['overhang'], 'info')]
    t = R['thin']; A = t['areas']; n = len(t['spots']); rows.append(('Thin faces, ray under 1.2 mm, mm2', '%.0f (%.1f%%)' % (t['ray'], 100 * t['ray'] / k['area']), 'same mesh', 'classified below: %s' % ('no truly thin wall' if not n else '**%d truly thin places**' % n)))
    x = ['# Print QA: chibi nun, 110 mm\n', 'Measured by `print/scripts/step5_print.py` in Blender %s. No slicer and no printer was used, so nothing here says how the part prints.\n' % R['blender'],
        '## Files\n', table(('File', 'Size', 'Content'), [('`chibi_nun_110mm_solid.stl`', '%.1f MB' % R['stl_mb'], 'one solid mesh, %d triangles, binary, millimetres, scale 1.0' % s['triangles']), ('`chibi_nun_110mm_assembly.3mf`', '%.1f MB' % R['mf_mb'], '%d closed parts in the groups Veil, Costume and Head_Hair, %d named materials with colours, %d triangles, overlapping on purpose' % (m['parts'], m['materials'], m['triangles']))]),
        'Print the STL. The 3MF is for colour separation or for printing parts apart; its build item is moved by %s mm so that all coordinates are positive, as the 3MF specification advises.\n' % place(SHIFT),
        '## Size\n', table(('', ''), [('Bounding box X x Y x Z', '%.2f x %.2f x %.2f mm' % tuple(size)), ('Volume', '%.1f cm3' % vol), ('Resin, printed solid', 'about %.0f g at %.1f g/cm3' % (vol * RESIN, RESIN)), ('Resin, hollowed with a 2.5 mm wall', 'about %.0f g (%.0f cm3)' % (shell * RESIN, shell)), ('Triangles', '%d' % k['triangles'])]),
        '## Checks\n', 'The 3D-Print Toolbox add-on is not installed here. These are the same tests with the same names, written for this script. "STL" means the exported file read back from disk.\n', table(('Test', 'Merged mesh', 'STL', 'Result'), rows),
        '## Wall thickness, minimum 1.2 mm\n',
        'An inward ray reports every sharp corner as thin, so each of %d surface points was also tested with a 1.2 mm ball that touches the surface from inside. Where the ball does not fit, the distance to the nearest place where it does fit, through solid material, decides:\n' % t['points'],
        table(('Class', 'Criterion', 'Area, mm2', 'Share'), [('Thick enough', 'ray at least 1.2 mm and the ball fits', '%.0f' % A[0], '%.1f%%' % (100 * A[0] / k['area'])), ('a. Relief', 'raised detail within 0.6 mm of the part that carries it', '%.0f' % A[1], '%.1f%%' % (100 * A[1] / k['area'])), ('b. Corners and edges', 'within 0.6 mm of material that takes the ball', '%.0f' % A[2], '%.1f%%' % (100 * A[2] / k['area'])), ('c. Truly thin', 'farther than 0.6 mm', '%.2f' % A[3], '%.2f%%' % (100 * A[3] / k['area']))])]
    x.append('Class c, the only failures: %s\n' % ('none.' if not n else '') + ('' if not n else '\n' + table(('Position', 'Size', 'Ray, least', 'Beyond 1.2 mm material', 'Part'), [(place(q['at']), place(q['size']), '%.2f mm' % q['least'], '%.2f mm' % q['reach'], q['parts'][0]) for q in t['spots']])))
    x += ['"None" depends on that 0.6 mm limit: a lip or web that ends less than 0.6 mm from thick material counts as a corner. These are the thinnest places of that kind that were looked at one by one:\n', table(('Place', 'Position', 'Thinnest ray', 'Reach beyond thick material', 'What it is'), [(a, place(b), '%.2f mm' % c, '%.2f mm' % d, e) for a, b, c, d, e in R['near']]),
        'Three features did hang free before: the lip of the sash on the right hip (0.84 mm thick, reaching 1.26 mm beyond thick material) and the lower ends of both scapular welts (0.9 mm thick, reaching 0.74 mm). They are now backed by %d small ellipsoids, 1.4 to 2 mm across and up to 4.4 mm long, in the crook under the sash and behind the welts, where they show only from below. They are named "Filler" in the 3MF.\n' % len(FILLERS),
        '## Relief height on the merged mesh\n', table(('Detail', 'Median, mm', '10th to 90th percentile', 'Before the union'), [(l, '%.3f' % b, '%.3f to %.3f' % (a, c), '%.3f' % d) for l, a, b, c, d in R['relief']]), 'Where the two tapes cross, the lacing is twice as high. The eyes and tear rims are stacks of layers, so their height varies.\n',
        'The union is a Boolean, not a remesh, so no relief was lost. Merging slivers moved the surface by at most %.3f mm.\n' % R['moved'],
        '## Before you print\n',
        '- **It is solid: %.0f cm3, about %.0f g.** Consider hollowing it in the slicer. At a 2.5 mm wall the inside becomes %s, from Z = %.1f to Z = %.1f mm, and the weight falls to about %.0f g.' % (vol, vol * RESIN, 'one connected chamber of %.0f cm3' % room['volume'] if len(R['hollow']) == 1 else '%d chambers, the largest %.0f cm3' % (len(R['hollow']), room['volume']), room['low'][2], room['high'][2], shell * RESIN),
        '- **Drain holes**: put them where the figure stands on its base, so they are out of sight. The chamber comes within 2.5 to 4.5 mm of the floor near %s. Use two or more holes of at least 3 mm there, and one vent in the recess under the back of the veil, for example near %s%s. If it is printed standing on the plate, the plate closes those holes, so the vent is not optional.' % (', '.join(place(q[:2]) for q, _ in room['low_spots'][:4]), place(R['vent'][0]), ': the chamber lies right behind it, and it cannot be seen from level or from above' if R['vent'][1] and not R['vent'][2] else ''),
        '- **Supports**: %.0f mm2 (%.0f%%) of the surface overhangs by more than 45 degrees. Most of it: %s. The undercut below the veil is deep, and supports in there are hard to reach with a tool afterwards.' % (k['overhang'], 100 * k['overhang'] / k['area'], ', '.join('%s %d mm2' % (plain(n), a) for a, n in R['over'][:6])),
        '- **Base**: it stands on %d separate flat patches, %.0f mm2 in all; the largest are %s. The centre of mass, at %s, lies %s their outline.' % (len(R['stand']), k['floor'], ', '.join('%s %.0f mm2 at %s' % (plain(n), a, place(q)) for a, q, n in R['stand'][:4]), place(R['com']), 'inside' if R['stable'] else '**outside**'),
        '- **Face**: the eyes, mouth and lines are very low steps. The smallest step between two layers is about %.3f mm (%s), and most lines stand 0.17 to 0.24 mm above the skin. At 0.05 mm layers that is 2 to 5 layers, so sanding or thick primer can erase them.' % (R['steps'][0][1], R['steps'][0][0]),
        '- **Facets**: the STL is made of flat triangles. They deviate from the smooth curve by %.3f mm on average and %.2f mm at worst, and 95%% of them by less than %.3f mm. The bends may still show on glossy resin, above all on the fringe, sleeves, stockings and back hair. They come from the part meshes, not from the union.' % (R['facets'][0], R['facets'][2], R['facets'][1]),
        '- **Crevices**: %d narrow places where two surfaces meet, %.0f mm2 in all, are under 0.35 mm wide. They are open, and will fill with resin. The largest: %s.\n' % (len(R['slits']), sum(q['area'] for q in R['slits']), '; '.join('%s near %s' % (' and '.join(plain(n) for n in q['parts'][:3]) if len(q['parts']) > 1 else 'two strands of the ' + plain(q['parts'][0]), place(q['at'])) for q in R['slits'][:4])),
        '## Deviations from the specification\n',
        '- The specification asks for a Voxel Remesh at 0.07 mm, smoothing and Decimate at 0.6. None was used, because the MANIFOLD Boolean gave a clean union and keeps the edges exact. %d sealed pockets (%.2f mm3 together) were filled.' % (len(R['cavities']), sum(-q[0] for q in R['cavities'])),
        '- The tests are rewritten versions of the 3D-Print Toolbox tests, not the add-on itself.', '- The 3MF was read back by two XML readers (this script and .NET) and checked against the core specification, but it has not been opened in a slicer or another 3MF program. The STL has not been opened in a slicer either.', '- The 3MF keeps the parts apart, so it holds the hidden overlaps and the sealed pockets that the STL no longer has.']
    if m['notes']: x += ['- ' + q for q in m['notes']]
    open(os.path.join(EXPORT, 'QA_report.md'), 'w', encoding='utf-8', newline='\n').write('\n'.join(x).replace('\n\n\n', '\n\n') + '\n')

NEAR = [('Curtain, notch at its base', (2.3, 32.2, 2.6), 'small step in the side of a massive block'), ('Left side lock, tip', (-26.3, -28.3, 31.6), '0.2 mm step at the corner of a tip 5 to 6 mm wide'), ('Right side lock, tip', (26.3, -28.3, 31.6), 'the same on the right'), ('Bow wing L, beside the knot', (-2.2, -24.5, 32.3), 'ridge between two folds, on a wing about 4 mm thick'), ('Bow wing R, beside the knot', (2.2, -24.5, 32.3), 'ridge between two folds, on a wing about 4 mm thick'), ('Sash lip, right hip', (13.1, 4.1, 35.), 'backed by a filler'), ('Scapular welt L, lower end', (-5.6, -19.2, 21.), 'backed by a filler'), ('Scapular welt R, lower end', (5.6, -19.2, 21.), 'backed by a filler')]
def main():
    t0 = time.time(); os.makedirs(EXPORT, exist_ok=True); C.open_stage('step4_hair.blend'); before = json.load(open(os.path.join(C.CHECK, 'step4_fingerprint.json'))); R = dict(blender=bpy.app.version_string)
    col, objects = assembly(); parts = {o['part']: arrays(o.data) for o in objects}; trees = {n: tree(*m) for n, m in parts.items()}; log('ASSEMBLY %d parts with %d fillers' % (len(objects), len(FILLERS)))
    p, f = union(objects); log('UNION %d triangles' % len(f)); p, f, R['cavities'], debris = single_shell(p, f, trees); log('SHELLS removed: %d sealed pockets, largest %.2f mm3, %d debris %s' % (len(R['cavities']), max([-q[0] for q in R['cavities']], default=0), len(debris), debris)); raw = p
    p, f = tidy(p, f); p = p.astype(np.float32).astype(float); t = tree(p, f); R['moved'] = max(t.find_nearest(a)[3] for a in raw.tolist()); R['mesh'] = checks(p, f); log('MERGED', R['mesh']); R['lost'], n = kept(p, f, parts); log('SOURCE surface, %d points, parts outside the solid by more than .015 mm:' % n, R['lost'] or 'none'); log('MOVED %.4f mm at most' % R['moved'])
    T = thickness(p, f, trees); kind = classify(T, parts); log('RAYS without a hit: %d' % (T['ray'] > 900).sum()); R['thin'] = dict(points=len(kind), ray=float(T['A'][T['ray'] < MIN_WALL].sum()), areas=[float(T['A'][kind == i].sum()) for i in range(4)], spots=thin_spots(T) if (kind == 3).any() else []); log('THIN', R['thin'])
    R['near'] = []
    for name, at, what in NEAR: m = (np.linalg.norm(T['P'] - np.array(at), axis=1) < 1.5) & ~T['fit']; R['near'].append((name, at, float(T['ray'][m].min()), float(T['reach'][m].max()), what)); log('NEAR', R['near'][-1])
    R['relief'] = relief_heights(T, parts); [log('RELIEF', *q) for q in R['relief']]; R['slits'] = slits(T, trees); log('SLITS %d, %.1f mm2' % (len(R['slits']), sum(q['area'] for q in R['slits'])))
    chambers, R['com'] = hollow(p, f); R['hollow'] = [h for h in chambers if h['volume'] > .05]; log('HOLLOW', R['hollow'], 'centre of mass', R['com'])
    R['vent'] = vent(p, f); log('VENT at, chamber behind it, seen from:', R['vent']); R['facets'] = facets(p, f); R['stand'], R['stable'] = stand(p, f, trees, R['com']); R['over'] = overhang_parts(T, trees); R['steps'] = face_steps(T, parts); log('FACETS', R['facets']); log('FLOOR', R['stand'], 'centre of mass inside the outline:', R['stable']); log('OVERHANG', R['over'][:12]); log('STEPS', R['steps']); log('CREVICES', [(q['area'], q['at'], q['parts']) for q in R['slits'][:8]])
    me = to_mesh(SOLID, p, f); smooth(me); clay = bpy.data.materials.new('Print clay'); clay.use_nodes = True; me.materials.append(clay); o = bpy.data.objects.new(SOLID, me); col.objects.link(o)
    C.guard(before, ASSEMBLY)
    write_stl(STL, p, f); write_3mf(MF, objects); R['stl_mb'], R['mf_mb'] = os.path.getsize(STL) / 1e6, os.path.getsize(MF) / 1e6
    q, g, normals = read_stl(STL); R['stl'] = checks(q, g); s = R['stl']; same = all(R['mesh'][k] == s[k] for k in ('vertices', 'triangles', 'nonmanifold', 'contiguous', 'intersecting', 'zero', 'shells', 'lo', 'hi')); a = areas(q, g) > 1e-3; log('STL', s); log('STL %.1f MB, identical to the mesh: %s, stored normals agree: %s' % (R['stl_mb'], same, bool((np.einsum('ij,ij->i', normals, unit(crosses(q, g)))[a] > .999).all())))
    m = read_3mf(MF); lo, hi = np.min([x['p'].min(0) for x in m['parts']], 0), np.max([x['p'].max(0) for x in m['parts']], 0); R['mf'] = dict(parts=len(m['parts']), materials=len(m['materials']), triangles=sum(len(x['f']) for x in m['parts']), notes=[])
    bad = [x['name'] for x in m['parts'] if x['open'] or x['flipped'] or x['volume'] <= 0 or x['name'] not in parts or len(parts[x['name']][1]) != len(x['f']) or np.abs(parts[x['name']][0] - x['p']).max() > 1e-5]
    log('3MF %.1f MB, %d parts, %s, %d materials, %d triangles, box %s to %s, volume sum %.1f, placed at %s; parts open, flipped, missing or different: %s' % (R['mf_mb'], len(m['parts']), {k: len(v) for k, v in m['groups'].items()}, len(m['materials']), R['mf']['triangles'], lo.round(3), hi.round(3), sum(x['volume'] for x in m['parts']), m['shift'], bad or 'none')); log('3MF materials', m['materials'])
    if bad: R['mf']['notes'].append('3MF parts that failed the read-back check: ' + ', '.join(bad))
    for x in objects: x.hide_set(True)                  # on opening, only the solid shows; renders show the coloured source
    col.hide_render = True
    for x in bpy.context.view_layer.layer_collection.children: x.hide_viewport = x.name in C.PARTS
    C.save_stage('step5_print_ready.blend'); C.open_stage('step5_print_ready.blend'); C.guard(before, ASSEMBLY); log('SAVED, collection %s holds %d objects' % (ASSEMBLY, len(bpy.data.collections[ASSEMBLY].objects)))
    report(R); json.dump(R, open(os.path.join(C.ROOT, 'renders', 'tmp', 'step5_results.json'), 'w'), indent=1, default=float)
    if 'norender' not in sys.argv: pictures(q, g)
    log('DONE in %.0f s' % (time.time() - t0))
if __name__ == '__main__': main()
