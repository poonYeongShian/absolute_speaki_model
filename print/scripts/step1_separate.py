"""Step 1: units and structure. Opens models/speaki.blend (never saved over), writes print/checkpoints/step1_separated.blend.
    blender --background --python print/scripts/step1_separate.py
No geometry is changed: every evaluated vertex must equal the original times one uniform factor."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy, bmesh, re, math, hashlib
import numpy as np
from mathutils import Matrix
import common as C

SOURCE = os.path.join(os.path.dirname(C.ROOT), 'models', 'speaki.blend')
OUT = 'step1_separated.blend'
HEIGHT = 110.0
LIMIT = .005
STUDIO = 'Studio | hidden in viewport'
SORT = {'04': 'Col_Veil', '05': 'Col_Costume', '06': 'Col_Costume', '07': 'Col_Costume', '08': 'Col_Costume',
        '01': 'Col_Head_Hair', '02': 'Col_Head_Hair', '03': 'Col_Head_Hair'}
# Repeated parts that are not left/right pairs. Crosses run from the front, over the viewer's left, round the back.
AROUND = ('Veil | embroidered cross', 'Skirt | gold cross')
NUMBERED = ('Corset | crossing tape', 'Waist | gilt seam', 'Brooch | tooth')

sha = lambda: hashlib.sha256(open(SOURCE, 'rb').read()).hexdigest()
source_sha = sha()
bpy.ops.wm.open_mainfile(filepath=SOURCE)
scene = bpy.context.scene

def snapshot(o):
    """World space evaluated vertices (float64) and face corner indices."""
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get()); me = e.to_mesh()
    a = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', a)
    f = np.empty(len(me.loops), np.int32); me.loops.foreach_get('vertex_index', f); e.to_mesh_clear()
    m = np.array(o.matrix_world, dtype=float)
    return a.reshape(-1, 3).astype(float) @ m[:3, :3].T + m[:3, 3], f
def edges(bm): return sum(e.is_boundary for e in bm.edges), sum(not e.is_manifold and not e.is_boundary for e in bm.edges)

# The generator names its collections '04   Veil and wimple'.
home = {}
for c in bpy.data.collections:
    if c.name[:2] in SORT and c.name != STUDIO:
        for o in c.objects: home[o] = c.name
figure = [o for o in home if o.type == 'MESH']
stray = [o.name for o in bpy.data.objects if o.type == 'MESH' and o not in home and STUDIO not in [c.name for c in o.users_collection]]
assert not stray, stray

# ---- before: evaluated shape and the factor that makes it 110 mm
before = {o: snapshot(o) for o in figure}
low = min(a[:, 2].min() for a, _ in before.values()); high = max(a[:, 2].max() for a, _ in before.values())
K = HEIGHT / (high - low)
print('SOURCE height %.6f m, lowest %.6f m, factor %.6f mm per m' % (high - low, low, K))

# ---- names
base = lambda n: re.sub(r'\.\d{3}$', '', n)
mid = {o: (a.min(0) + a.max(0)) / 2 for o, (a, _) in before.items()}
groups = {}
for o in sorted(figure, key=lambda o: o.name): groups.setdefault(base(o.name), []).append(o)
names = {}
for n, g in groups.items():
    if len(g) == 1: names[g[0]] = g[0].name; continue
    if n in AROUND:
        c = np.mean([mid[o] for o in g], axis=0) if n.startswith('Skirt') else np.zeros(3)
        turn = lambda o: math.atan2(c[0] - mid[o][0], c[1] - mid[o][1]) % (2 * math.pi)
        for i, o in enumerate(sorted(g, key=turn)): names[o] = '%s %02d' % (n, i + 1)
    elif n in NUMBERED:
        for i, o in enumerate(g): names[o] = '%s %d' % (n, i + 1)
    else:
        # Both legs and the skull lie at x < 0, so split at the middle of the group, not at x = 0.
        assert len(g) % 2 == 0, n
        order = sorted(g, key=lambda o: mid[o][0]); half = len(g) // 2
        for side, s in (('L', order[:half]), ('R', order[half:])):
            s.sort(key=lambda o: o.name)
            for i, o in enumerate(s): names[o] = '%s %s%s' % (n, side, i + 1 if half > 1 else '')
assert len(set(names.values())) == len(figure)

# ---- audit of the source, volumes given at print scale
def describe(m):
    if m.type == 'SOLIDIFY': return 'Solidify(%.4f mm%s)' % (m.thickness * 1000, ', group ' + m.vertex_group if m.vertex_group else '')
    if m.type == 'BEVEL': return 'Bevel(%s)' % ('%g%%' % m.width_pct if m.offset_type == 'PERCENT' else '%.4f mm' % (m.width * 1000))
    if m.type == 'SUBSURF': return 'Subsurf(%d)' % m.levels
    return m.type
with open(os.path.join(C.CHECK, 'step1_audit.txt'), 'w', encoding='utf-8') as out:
    say = lambda *a: print(*a, file=out)
    say('AUDIT of models/speaki.blend, sha256', source_sha)
    say('Source units: metres, figure %.4f mm tall. Print factor %.6f (110 mm).' % ((high - low) * 1000, K))
    say('verts = base mesh / with modifiers. open = boundary edges with modifiers (base mesh in brackets), multi = edges with more than 2 faces.')
    say('Modifier lengths are source values. Volume is mm3 at 110 mm; "-" when the evaluated mesh is not closed, so it has none.\n')
    row = '%-28s %-34s %-34s %-7s %15s %12s %5s %10s  %s'
    say(row % ('collection', 'object', 'name in step 1', 'type', 'verts', 'open', 'multi', 'volume', 'modifiers'))
    for o in sorted(bpy.data.objects, key=lambda o: (o.users_collection[0].name, o.name)):
        col = o.users_collection[0].name; new = names.get(o, '(deleted)')
        if o.type != 'MESH': say(row % (col, o.name, new, o.type, '-', '-', '-', '-', '')); continue
        raw = bmesh.new(); raw.from_mesh(o.data); bm = C.evaluated(o)
        b, n = edges(bm); r = edges(raw)[0]
        say(row % (col, o.name, new, o.type, '%d / %d' % (len(raw.verts), len(bm.verts)), '%d (%d)' % (b, r), n,
            '-' if b or n else '%.2f' % (bm.calc_volume(signed=True) * K ** 3), ', '.join(describe(m) for m in o.modifiers)))
        raw.free(); bm.free()

# ---- units
scene.unit_settings.system = 'METRIC'; scene.unit_settings.scale_length = .001; scene.unit_settings.length_unit = 'MILLIMETERS'
world = {o: o.matrix_world.copy() for o in figure}
for o in figure:
    if o.data.users > 1: o.data = o.data.copy()          # every part, crosses included, owns its mesh
    M = world[o]; assert M.determinant() > 0, o.name
    o.parent = None; o.matrix_parent_inverse = Matrix()
    o.data.transform(Matrix.Scale(K, 4) @ M.to_3x3().to_4x4()); o.data.update()
    o.matrix_basis = Matrix.Translation((M.translation[0] * K, M.translation[1] * K, (M.translation[2] - low) * K))
    # Modifier lengths are absolute. Percentages, levels, offsets and the Wall gauge weights are ratios and stay.
    for m in o.modifiers:
        if m.type == 'SOLIDIFY': m.thickness *= K
        elif m.type == 'BEVEL':
            if m.offset_type in ('OFFSET', 'WIDTH', 'DEPTH'): m.width *= K
            else: assert m.offset_type == 'PERCENT', (o.name, m.offset_type)
        else: assert m.type == 'SUBSURF', (o.name, m.type)

# Bevel has absolute tolerances inside Blender, so at metre scale it rounded some tight corners differently and no width
# gives that shape back in millimetres. Where it matters, run the live Bevel at its source size between two live scalings.
def scaling(name, factor):
    g = bpy.data.node_groups.new(name, 'GeometryNodeTree'); g.is_modifier = True
    for way in ('INPUT', 'OUTPUT'): g.interface.new_socket('Geometry', in_out=way, socket_type='NodeSocketGeometry')
    a, t, b = (g.nodes.new(k) for k in ('NodeGroupInput', 'GeometryNodeTransform', 'NodeGroupOutput'))
    t.inputs['Scale'].default_value = (factor,) * 3; t.location.x = 200; b.location.x = 400
    g.links.new(a.outputs[0], t.inputs['Geometry']); g.links.new(t.outputs[0], b.inputs[0]); return g
bpy.context.view_layer.update()
shrink = grow = None
for o in figure:
    a, f = before[o]; b, g = snapshot(o); target = (a - [0, 0, low]) * K
    d = np.linalg.norm(target - b, axis=1).max() if len(a) == len(b) else math.inf
    if d <= LIMIT: continue
    bevels = [m for m in o.modifiers if m.type == 'BEVEL']; assert len(bevels) == 1 and bevels[0] == o.modifiers[-1], o.name
    if not shrink: shrink, grow = scaling('Print | mm to source metres', 1 / K), scaling('Print | source metres to mm', K)
    m = bevels[0]
    if m.offset_type != 'PERCENT': m.width /= K
    i = o.modifiers.new('Bevel at source scale | in', 'NODES'); i.node_group = shrink; o.modifiers.move(len(o.modifiers) - 1, len(o.modifiers) - 2)
    i = o.modifiers.new('Bevel at source scale | out', 'NODES'); i.node_group = grow
    bpy.context.view_layer.update(); b, g = snapshot(o)
    print('WRAPPED BEVEL %-28s error %.6f -> %.6f mm' % (names[o], d, np.linalg.norm(target - b, axis=1).max()), [x.name for x in o.modifiers])

# ---- three collections, nothing else
for c in ('Col_Veil', 'Col_Costume', 'Col_Head_Hair'): scene.collection.children.link(bpy.data.collections.new(c))
for o in figure:
    target = bpy.data.collections[SORT[home[o][:2]]]
    for c in list(o.users_collection): c.objects.unlink(o)
    target.objects.link(o)
old = {o: o.name for o in figure}
for i, o in enumerate(figure): o.name = o.data.name = 'tmp%04d' % i
for o in figure: o.name = o.data.name = names[o]
for o in list(bpy.data.objects):
    if o not in names: bpy.data.objects.remove(o)
for c in list(bpy.data.collections):
    if c.name not in C.PARTS: bpy.data.collections.remove(c)
bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
for s in bpy.data.screens:
    for a in s.areas:
        for v in a.spaces:
            if v.type == 'VIEW_3D':
                v.clip_start = .1; v.clip_end = 5000; r = v.region_3d
                if r: r.view_distance = 260; r.view_location = (0, 0, HEIGHT / 2); r.view_perspective = 'PERSP'
bpy.context.view_layer.update()

# ---- verify on the saved file, object by object
expected = {names[o]: ((a - [0, 0, low]) * K, f) for o, (a, f) in before.items()}; source_name = {names[o]: n for o, n in old.items()}
for o, n in old.items():
    if n != names[o]: print('RENAMED %-34s -> %s' % (n, names[o]))
C.save_stage(OUT); C.open_stage(OUT); scene = bpy.context.scene
bad = []; worst = (0, ''); lo = []; hi = []
found = {o.name: o for _, o in C.meshes()}
if set(found) != set(expected): bad.append('object list differs: %s' % sorted(set(found) ^ set(expected)))
for n, (a, f) in expected.items():
    if n not in found: continue
    b, g = snapshot(found[n]); lo.append(b.min(0)); hi.append(b.max(0))
    if len(a) != len(b) or not np.array_equal(f, g): bad.append('%s: topology %d -> %d verts' % (n, len(a), len(b))); print('VERIFY %-34s FAIL topology' % n); continue
    d = np.linalg.norm(a - b, axis=1).max(); worst = max(worst, (d, n))
    if d > LIMIT: bad.append('%s: %.5f mm' % (n, d))
    print('VERIFY %-34s %6d verts  max error %.6f mm %s' % (n, len(b), d, 'PASS' if d <= LIMIT else 'FAIL'))
lo = np.min(lo, 0); hi = np.max(hi, 0); size = hi - lo
if abs(size[2] - HEIGHT) > LIMIT or abs(lo[2]) > LIMIT: bad.append('bounding box')
if [c.name for c in scene.collection.children] != ['Col_Veil', 'Col_Costume', 'Col_Head_Hair'] or len(bpy.data.collections) != 3 or scene.collection.objects: bad.append('collections')
for o in bpy.data.objects:
    if o.type != 'MESH' or o.parent or o.data.users != 1 or any(abs(x) > 1e-7 for x in o.rotation_euler) or any(abs(x - 1) > 1e-7 for x in o.scale): bad.append('transform or data of ' + o.name)
if sha() != source_sha: bad.append('SOURCE FILE CHANGED')
print('BBOX x %.3f..%.3f  y %.3f..%.3f  z %.3f..%.3f  size %.3f x %.3f x %.3f mm' % (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2], *size))
for c in C.PARTS: print('COUNT', c, len(bpy.data.collections[c].all_objects))
print('UNITS', scene.unit_settings.scale_length, scene.unit_settings.length_unit)
print('WORST %.6f mm in %s' % worst)
for _, o in C.meshes():
    if any(m.type == 'NODES' for m in o.modifiers): print('STACK', o.name, [(m.type, m.name) for m in o.modifiers])
print('STEP1', 'PASS' if not bad else 'FAIL ' + '; '.join(bad))
