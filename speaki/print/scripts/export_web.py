"""Exports the coloured print version as models/speaki.glb for the web viewer, 100 mm tall and in metres.
    blender -b --python print/scripts/export_web.py      (from the speaki folder), then from the top folder: npm run pack -- speaki
Leaves models/speaki.blend alone: it is the input of step 1."""
import bpy, os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
from mathutils import Matrix
C.open_stage('step4_hair.blend')
for o in bpy.context.scene.objects: o.select_set(False)
dg = bpy.context.evaluated_depsgraph_get(); web = bpy.data.collections.new('Web'); bpy.context.scene.collection.children.link(web); n = 0
for _, o in list(C.meshes()):
    if o.name.startswith('Core |'): continue          # hidden filler for the resin print
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    me.transform(Matrix.Scale(1 / 1100, 4) @ o.matrix_world)
    w = bpy.data.objects.new(o.name + ' ', me); web.objects.link(w); w.select_set(True); n += len(me.vertices)
out = os.path.join(os.path.dirname(C.ROOT), 'models', 'speaki.glb')
bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', use_selection=True, export_apply=True, export_animations=False, export_skins=False,
    export_morph=False, export_lights=False, export_cameras=False, export_texcoords=False, export_materials='EXPORT', export_vertex_color='MATERIAL', export_yup=True)
print('WEB', len(web.objects), 'parts', n, 'vertices', round(os.path.getsize(out) / 1e6, 1), 'MB')
