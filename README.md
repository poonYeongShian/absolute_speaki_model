# Trickcal figures

Fan-made 3D figures of characters from *Trickcal: Chibi Go*. Each figure is built in Blender and has an offline viewer page, and some also have files for resin printing.

| | Character | Status |
|---|---|---|
| <img src="speaki/previews/speaki-portrait.png" width="140" alt="Speaki"> | **[Speaki](speaki/)** | Finished: [viewer page](speaki/index.html), [GLB model](speaki/models/speaki.glb), 110 mm print files and a [painting guide](speaki/README.md#printing-and-painting-the-figure) |
| | **[Sparrot](sparrot/)** | In progress |

## Viewing a figure

Download a character's `index.html` and double-click it. The model and the viewer are embedded in the page, so it works offline and you can share that file on its own.

## Layout

Each character has its own folder, named after it, with the same layout:

- `index.html`: the offline viewer page
- `models/`: the Blender scene and the GLB model
- `previews/`: renders
- `references/`: the blueprint and reference images
- `scripts/`: the Blender generator, run from the character's folder
- `print/` (optional): the resin print pipeline and its STL and 3MF files

[viewer/](viewer/) holds the viewer that every character's page uses.

## Rebuilding a viewer page

Run `npm install` once. Then, from this folder, `npm run pack -- speaki` embeds `speaki/models/speaki.glb` and the viewer into `speaki/index.html`.

To check a page, `node viewer/check.mjs speaki/index.html shot.png` opens it in headless Chrome, confirms the model loads and saves a screenshot.

## Adding a character

1. Make a folder named after the character, in lower case, with the layout above, and export its model as `<name>/models/<name>.glb`.
2. Copy another character's `index.html` into the folder. Near the top of the copy, change the name in the `<title>`, the canvas label, the "Loading" text, the portrait's alt text, the `<h1>`, and the Download link's `download` and `href`. Replace the small logo in the header if you want a different one.
3. Edit the settings block, `<script type="application/json" id="settings">`, just before the model:
   - `portrait`: the image shown when 3D cannot run, relative to the page, such as `previews/<name>-portrait.png`
   - `shadowless`: the names of the face-print materials that sit just above the skin and should not cast shadows
4. Run `npm run pack -- <name>`. It replaces the copied model and viewer with the character's own.

## Disclaimer

This is an unofficial, non-commercial fan project. It is not affiliated with, authorized by, sponsored by, or endorsed by [Epid Games](https://epidgames.com/) or any of its partners.

The characters here are from *Trickcal: Chibi Go*, created and owned by Epid Games. The characters, their names, their designs, and all related trademarks, copyrights and other intellectual property belong to Epid Games and their respective rights holders. I claim no ownership of them. The 3D models in this repository are fan-made interpretations of those characters, made for personal, educational and portfolio purposes only.

- The models, viewer and other files here must not be sold or used commercially, and must not be used to imply any association with Epid Games.
- Any rights I hold are limited to my own original work in this repository (such as the scripts and viewer code), and do not extend to the characters.

If you are a rights holder and want this project changed or removed, please open an issue or contact me, and I will act on it promptly.
