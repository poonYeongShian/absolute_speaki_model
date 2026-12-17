"""Compares the silhouette of renders with the sheet, in mm by height.
    blender -b --python print/scripts/outline.py -- <render dir>"""
import bpy, numpy as np, sys, os
def load(p):
    im = bpy.data.images.load(os.path.abspath(p)); w, h = im.size; a = np.array(im.pixels[:]).reshape(h, w, 4)[::-1, :, :3]; return a
def mask(a):
    # the background is a smooth light grey-blue: compare with the colour at the side of each row
    bg = (a[:, :6].mean(1) + a[:, -6:].mean(1))[:, None] / 2; m = np.abs(a - bg).max(2) > .09; return m
def rows(m, ground, top, zs):
    k = 110 / (ground - top); out = []
    for z in zs:
        y = int(round(ground - z / k)); s = np.where(m[y])[0]; out.append((s.min() * k, s.max() * k) if len(s) else (np.nan, np.nan))
    return np.array(out)
def span(m):
    r = np.where(m.sum(1) > 25)[0]; return r
R = 'print/refs/'; D = sys.argv[-1] + '/'; zs = [106, 103, 100, 96, 92, 88, 84, 80, 76, 72, 68, 64, 60, 56, 52, 48, 45]
for ref, view in (('ref_back', 'Back'), ('ref_front', 'Front'), ('ref_side', 'Right')):
    a = mask(load(R + ref + '.png')); a[:95 if ref != 'ref_back' else 0] &= False
    if ref == 'ref_back': a[:60, :260] = False
    else: a = a.copy(); lab = mask(load(R + ref + '.png')); a[:95] = lab[:95]; a[:40, :300] = False
    r = span(a); A = rows(a, r.max(), r.min(), zs); b = mask(load(D + view + '.png')); q = span(b); M = rows(b, q.max(), q.min(), zs)
    print('OUT', view, 'ref px', r.min(), r.max(), 'ours px', q.min(), q.max())
    if view == 'Right':
        # distance of the back edge behind the front-most point of the face at each height range
        fa, fb = np.nanmax(A[:, 1]), np.nanmax(M[:, 1]); print('OUT  Z   back edge behind face tip: ref  ours  diff')
        for z, x, y in zip(zs, fa - A[:, 0], fb - M[:, 0]): print('OUT %4d %7.1f %7.1f %+6.1f' % (z, x, y, y - x))
    else:
        print('OUT  Z   half width: ref  ours  diff')
        for z, x, y in zip(zs, (A[:, 1] - A[:, 0]) / 2, (M[:, 1] - M[:, 0]) / 2): print('OUT %4d %7.1f %7.1f %+6.1f' % (z, x, y, y - x))
