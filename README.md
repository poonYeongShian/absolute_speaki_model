# Speaki

![Speaki 3D viewer demo: drag to rotate, scroll to zoom, switch angle presets](docs/demo.gif)

*Speaki in the offline viewer: rotate, zoom and switch presets.*

Double-click [index.html](index.html) to view the 100 mm figure offline in a browser with WebGL 2. The model is embedded in the HTML, so you can share that file on its own.

Drag to rotate, scroll or pinch to zoom, and Shift-drag to pan. Choose a preset for a fixed angle or press **R** to reset.

- [Blender scene](models/speaki.blend) and [GLB model](models/speaki.glb)
- [Portrait](previews/speaki-portrait.png) and [four views](previews/speaki-views.png)
- [Blueprint](references/speaki-blueprint.jpeg)

The [Blender generator](scripts/generate_speaki.py) includes rebuild instructions. After regenerating the GLB, run `node scripts/pack_viewer.mjs` from this folder to refresh the viewer.

## Disclaimer

This is an unofficial, non-commercial fan project. It is not affiliated with, authorized by, sponsored by, or endorsed by [Epid Games](https://epidgames.com/) or any of its partners.

Speaki is a character from *Trickcal: Chibi Go*, created and owned by Epid Games. The character, its name, its design, and all related trademarks, copyrights and other intellectual property belong to Epid Games and their respective rights holders. I claim no ownership of them. The 3D model in this repository is a fan-made interpretation of that character, made for personal, educational and portfolio purposes only.

- This repository contains no game assets, code, or data extracted from the game.
- The model, viewer and other files here must not be sold or used commercially, and must not be used to imply any association with Epid Games.
- Any rights I hold are limited to my own original work in this repository (such as the scripts and viewer code), and do not extend to the character.

If you are a rights holder and want this project changed or removed, please open an issue or contact me, and I will act on it promptly.
