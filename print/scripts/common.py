"""Shared tools for the print pipeline. 1 Blender unit = 1 mm from step 1 onwards.
In a stage script:
    import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import common as C
Command line:
    blender -b <file.blend> --python print/scripts/common.py -- render <outdir> [colour|clay] [View ...]
    blender -b <file.blend> --python print/scripts/common.py -- fingerprint <out.json>
    blender -b <file.blend> --python print/scripts/common.py -- guard <before.json> <AllowedCollection> [name prefix ...]
    blender -b <file.blend> --python print/scripts/common.py -- health [Collection ...]
"""
import bpy, bmesh, sys, os, json, math
import numpy as np
from mathutils import Vector as V
from mathutils.bvhtree import BVHTree
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECK = os.path.join(ROOT, 'checkpoints')
PARTS = ('Col_Veil', 'Col_Costume', 'Col_Head_Hair')
UNIT = .1 / 590        # metres per generator unit, 590 units = figure height
GEN = 110 / 590        # millimetres per generator unit in the print file

def open_stage(name): bpy.ops.wm.open_mainfile(filepath=os.path.join(CHECK, name))
def save_stage(name):
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(CHECK, name), compress=True)
def meshes(*cols):
    for c in cols or PARTS:
        if c in bpy.data.collections:
            for o in sorted(bpy.data.collections[c].all_objects, key=lambda o: o.name):
                if o.type == 'MESH': yield c, o
def evaluated(o):
    """World space bmesh of the object with its modifiers. Free it after use."""
    dg = bpy.context.evaluated_depsgraph_get(); e = o.evaluated_get(dg); me = e.to_mesh()
    bm = bmesh.new(); bm.from_mesh(me); bm.transform(o.matrix_world); e.to_mesh_clear()
    return bm
def coords(o):
    bm = evaluated(o); a = np.array([v.co[:] for v in bm.verts]); bm.free(); return a

def fingerprint():
    out = {}
    for c, o in meshes():
        a = coords(o)
        out[o.name] = dict(col=c, n=len(a), lo=a.min(0).round(4).tolist(), hi=a.max(0).round(4).tolist(), mean=np.abs(a).mean(0).round(5).tolist(), sq=(a * a).mean(0).round(4).tolist())
    return out
def guard(before, allowed, prefixes=()):
    """Lists objects changed outside the allowed collection. Names starting with a prefix are exempt."""
    now = fingerprint(); bad = []
    ok = lambda n, r: r['col'] == allowed or any(n.startswith(p) for p in prefixes)
    for n, r in before.items():
        if ok(n, r): continue
        w = now.get(n)
        if not w or w['n'] != r['n'] or w['col'] != r['col'] or max(abs(a - b) for k in ('lo', 'hi', 'mean') for a, b in zip(w[k], r[k])) > .002: bad.append(n)
    bad += [n for n, r in now.items() if n not in before and not ok(n, r)]
    print('GUARD', 'PASS' if not bad else 'FAIL ' + str(bad)); return bad

def thickness(bm, limit=1.2, count=60000):
    """Inward ray thickness at triangle centres. Returns (minimum, share of area under the limit, worst spots)."""
    t3 = bm.copy(); bmesh.ops.triangulate(t3, faces=t3.faces[:]); t = BVHTree.FromBMesh(t3)
    thin = []; area = low = 0; least = 9e9
    for f in list(t3.faces)[::max(1, len(t3.faces) // count)]:
        a = f.calc_area()
        if a < 1e-6: continue
        p = f.calc_center_median(); h = t.ray_cast(p - f.normal * 2e-3, -f.normal, 200); area += a
        if h[0] is None: continue
        d = h[3] + 2e-3; least = min(least, d)
        if d < limit: low += a; thin.append((round(d, 3), [round(x, 1) for x in p]))
    t3.free(); thin.sort(); return least, low / max(area, 1e-9), thin
def health(*cols):
    for c, o in meshes(*cols):
        bm = evaluated(o)
        open_ = sum(not e.is_manifold for e in bm.edges); flip = sum(e.is_manifold and not e.is_contiguous for e in bm.edges)
        zero = sum(f.calc_area() < 1e-8 for f in bm.faces); vol = bm.calc_volume(signed=True)
        m, share, spots = thickness(bm, count=6000)
        print('HEALTH %-14s %-34s v%6d open%4d flipped%3d zero%3d vol%10.1f thin %.2f mm (%.1f%% of area < 1.2) %s' % (c, o.name, len(bm.verts), open_, flip, zero, vol, m, share * 100, spots[0][1] if share else ''))
        bm.free()

# name: azimuth, pitch, width in mm, target in mm. Azimuth 0 looks at the face, -90 is the sheet's side view.
VIEWS = dict(Front=(0, 0, 128, (0, 0, 55)), Right=(-90, 0, 128, (0, 4, 55)), Left=(90, 0, 128, (0, 4, 55)), Back=(180, 0, 128, (0, 0, 55)), Top=(0, 89.99, 128, (0, 4, 55)),
    ThreeQ=(-38, 9, 138, (0, 2, 53)), ThreeQL=(40, 10, 138, (0, 2, 53)), Back34=(-140, 14, 138, (0, 2, 53)), Below=(-35, -25, 140, (0, 2, 50)),
    Temple=(-62, 14, 58, (-31, -14, 84)), TempleL=(62, 14, 58, (31, -14, 84)), Brow=(0, 4, 70, (0, -20, 94)), Hem=(-105, -6, 70, (-40, 22, 50)), Chest=(-8, 2, 44, (0, -20, 28)),
    Skirt=(-70, 4, 62, (-28, 18, 18)), Face=(0, 2, 74, (0, -20, 60)), FaceR=(-45, 4, 74, (-10, -20, 60)), Tips=(-20, -8, 80, (0, -15, 44)), Hair=(140, 6, 90, (15, 20, 25)))
def render(out, mode='colour', names=(), res=800, samples=14):
    """Orthographic Cycles renders. clay shows the relief without paint."""
    os.makedirs(out, exist_ok=True); sc = bpy.context.scene
    sc.render.engine = 'CYCLES'; sc.cycles.samples = samples; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 4
    sc.render.resolution_x = sc.render.resolution_y = res; sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'; sc.render.film_transparent = False
    sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - High Contrast' if mode == 'colour' else 'AgX - Very High Contrast'
    w = bpy.data.worlds.new('turnaround'); w.use_nodes = True; sc.world = w
    b = w.node_tree.nodes['Background']; b.inputs[0].default_value = (.8, .86, .9, 1); b.inputs[1].default_value = .75 if mode == 'colour' else .35
    tmp = []
    def add(name, data): o = bpy.data.objects.new(name, data); sc.collection.objects.link(o); tmp.append(o); return o
    if mode == 'clay':
        m = bpy.data.materials.new('clay'); m.use_nodes = True; p = m.node_tree.nodes['Principled BSDF']
        p.inputs['Base Color'].default_value = (.42, .42, .42, 1); p.inputs['Roughness'].default_value = .6; bpy.context.view_layer.material_override = m
    for n in names or ('Front', 'Right', 'Back', 'Top'):
        az, el, width, t = VIEWS[n]; a, e = math.radians(az), math.radians(el)
        d = V((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
        cd = bpy.data.cameras.new(n); cd.type = 'ORTHO'; cd.ortho_scale = width; cd.clip_start = 1; cd.clip_end = 2000
        cam = add(n, cd); cam.location = V(t) + d * 500; q = (-d).to_track_quat('-Z', 'Y'); cam.rotation_euler = q.to_euler()
        suns = []
        # The key rakes across the view, so relief always shows.
        for power, angle, off in ((2.6, 12, (-.75, .8, 1)), (.8, 60, (1, .1, .8))) if mode == 'colour' else ((3.2, 4, (-1.3, 1, .75)), (.5, 60, (1, -.2, .8))):
            l = bpy.data.lights.new('sun', 'SUN'); l.energy = power; l.angle = math.radians(angle); o = add('sun', l)
            o.rotation_euler = (q @ V(off)).to_track_quat('Z', 'Y').to_euler(); suns.append(o)
        sc.camera = cam; sc.render.filepath = os.path.join(os.path.abspath(out), n + '.png'); bpy.ops.render.render(write_still=True)
        for o in suns: bpy.data.objects.remove(o); tmp.remove(o)
        print('RENDERED', sc.render.filepath, flush=True)
    bpy.context.view_layer.material_override = None
    for o in tmp: bpy.data.objects.remove(o)

if __name__ == '__main__' and '--' in sys.argv:
    cmd, *a = sys.argv[sys.argv.index('--') + 1:]
    if cmd == 'render':
        mode = a[1] if len(a) > 1 and a[1] in ('colour', 'clay') else 'colour'; render(a[0], mode, [x for x in a[1:] if x in VIEWS])
    elif cmd == 'fingerprint': json.dump(fingerprint(), open(a[0], 'w'), indent=0); print('FINGERPRINT', a[0])
    elif cmd == 'guard': guard(json.load(open(a[0])), a[1], a[2:])
    elif cmd == 'health': health(*a)
