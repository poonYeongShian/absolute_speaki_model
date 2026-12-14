# Speaki

![Speaki 3D viewer demo: drag to rotate, scroll to zoom, switch angle presets](docs/demo.gif)

*Speaki in the offline viewer: rotate, zoom and switch presets.*

Double-click [index.html](index.html) to view the 100 mm figure offline in a browser with WebGL 2. The model is embedded in the HTML, so you can share that file on its own.

Drag to rotate, scroll or pinch to zoom, and Shift-drag to pan. Choose a preset for a fixed angle or press **R** to reset.

- [Blender scene](models/speaki.blend) and [GLB model](models/speaki.glb)
- [Portrait](previews/speaki-portrait.png) and [four views](previews/speaki-views.png)
- [Blueprint](references/speaki-blueprint.jpeg)

The [Blender generator](scripts/generate_speaki.py) includes rebuild instructions. After regenerating the GLB, run `node scripts/pack_viewer.mjs` from this folder to refresh the viewer.
