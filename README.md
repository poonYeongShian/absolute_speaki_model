# Speaki

![Speaki 3D viewer demo: Real light is switched on and refines the studio, then the figure is rotated, viewed from the front, side and back, shown on peach and night backdrops, zoomed and auto-rotated](docs/demo.gif)

*Speaki in the offline viewer with Real light switched on: it refines whenever the camera rests. Waits are sped up.*

Double-click [index.html](index.html) to view the 100 mm figure offline. The model and viewer are embedded in the HTML, so you can share that file on its own.

The viewer lights the figure in the same studio as the Blender renders. While you move the camera it draws physically based materials with soft shadows. Switch on **Real light** in the toolbar (it is off by default) and, whenever the camera rests, a path tracer refines the image with real bounce light and soft shadows; the label above the toolbar shows its progress. Real light needs a browser with WebGPU, such as a recent Chrome, Edge or Safari, and takes longer on integrated graphics. Other browsers, or `index.html?raster`, show only the live view.

Drag to rotate, scroll or pinch to zoom, and Shift-drag to pan. Choose a preset for a fixed angle or press **R** to reset.

- [Blender scene](models/speaki.blend) and [GLB model](models/speaki.glb)
- [Portrait](previews/speaki-portrait.png) and [four views](previews/speaki-views.png)
- [Blueprint](references/speaki-blueprint.jpeg)

The [Blender generator](scripts/generate_speaki.py) includes rebuild instructions. The viewer source is [scripts/viewer.js](scripts/viewer.js). After regenerating the GLB or editing the viewer, run `npm install` once, then `node scripts/pack_viewer.mjs` from this folder to refresh `index.html`.

## Disclaimer

This is an unofficial, non-commercial fan project. It is not affiliated with, authorized by, sponsored by, or endorsed by [Epid Games](https://epidgames.com/) or any of its partners.

Speaki is a character from *Trickcal: Chibi Go*, created and owned by Epid Games. The character, its name, its design, and all related trademarks, copyrights and other intellectual property belong to Epid Games and their respective rights holders. I claim no ownership of them. The 3D model in this repository is a fan-made interpretation of that character, made for personal, educational and portfolio purposes only.

- The model, viewer and other files here must not be sold or used commercially, and must not be used to imply any association with Epid Games.
- Any rights I hold are limited to my own original work in this repository (such as the scripts and viewer code), and do not extend to the character.

If you are a rights holder and want this project changed or removed, please open an issue or contact me, and I will act on it promptly.
