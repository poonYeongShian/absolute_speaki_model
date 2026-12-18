"""common.py health with a working thickness(). common.thickness slices bm.faces with a step, which bmesh rejects, and
rays from the centre of a non-planar face can hit that same face and read 0. Same output format, same limit.
    blender -b <file.blend> --python print/scripts/step1_health.py -- [Collection ...]"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bmesh
from mathutils.bvhtree import BVHTree
import common as C

def thickness(bm, limit=1.2, count=60000):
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
C.thickness = thickness
C.health(*(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else ()))
