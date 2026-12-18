# Speaki

[← All figures](../README.md)

![Speaki 3D viewer demo: Real light is switched on and refines the studio, then the figure is rotated, viewed from the front, side and back, shown on peach and night backdrops, zoomed and auto-rotated](docs/demo.gif)

*Speaki in the offline viewer with Real light switched on: it refines whenever the camera rests. Waits are sped up.*

Double-click [index.html](index.html) to view the 100 mm figure offline. The model and viewer are embedded in the HTML, so you can share that file on its own.

The viewer lights the figure in the same studio as the Blender renders. While you move the camera it draws physically based materials with soft shadows. Switch on **Real light** in the toolbar (it is off by default) and, whenever the camera rests, a path tracer refines the image with real bounce light and soft shadows; the label above the toolbar shows its progress. Real light needs a browser with WebGPU, such as a recent Chrome, Edge or Safari, and takes longer on integrated graphics. Other browsers, or `index.html?raster`, show only the live view.

Drag to rotate, scroll or pinch to zoom, and Shift-drag to pan. Choose a preset for a fixed angle or press **R** to reset.

- [Blender scene](models/speaki.blend) and [GLB model](models/speaki.glb)
- [Portrait](previews/speaki-portrait.png) and [four views](previews/speaki-views.png)
- [Blueprint](references/speaki-blueprint.jpeg)

The [Blender generator](scripts/generate_speaki.py) includes rebuild instructions; run it from this folder. The viewer source, shared with the other characters, is [viewer/viewer.js](../viewer/viewer.js). After regenerating the GLB or editing the viewer, run `npm install` once, then `npm run pack -- speaki` from the top folder to refresh `index.html`.

## Printing and painting the figure

The figure can be printed in resin, 110 mm tall, and painted by hand. Use the [hollow STL](print/export/chibi_nun_110mm_hollow.stl): it needs about 136 g of resin and already has drain holes and a vent. The [solid STL](print/export/chibi_nun_110mm_solid.stl) is there if you want to hollow it yourself, and the [QA report](print/export/QA_report.md) lists its measurements and printing notes. Grey resin is the easiest to paint, because the fine lines stay visible.

### What you need

- **Safety:** nitrile gloves, a dust mask (P2/N95 or better) and a well-ventilated place
- **Cleaning and repair:** washing-up liquid, a soft toothbrush, flush cutters, a hobby knife, and putty or UV resin for small pits
- **Sanding:** wet-and-dry sandpaper or sponges in 400, 600 and 1000 grit
- **Primer:** a fine spray primer for models, in light grey or white
- **Paint:** water-based acrylic model paints (see the colours below)
- **Brushes:** a flat 6-10 mm brush for large areas, a size 1 or 2 round, and a size 000 for the face and trim. An airbrush helps on the veil and hair but is optional
- **Finish:** matt varnish for the whole figure, and a little gloss varnish for the eyes
- **Extras:** palette, water cup, kitchen paper, cotton buds, masking tape, and a cork or bottle cap with poster putty to use as a handle. Soft pastel or a make-up sponge for the blush

### Colours

The hex codes are the base colours of the 3D model. Match them by eye on a test piece, since paint brands and screens differ.

| Part | Colour | Hex | Simple mix |
|---|---|---|---|
| Face, hands, neck | Peach cream | `#FFDFCA` | White + a little light skin tone |
| Cheeks | Soft pink | `#FF9FA2` | Pink + white, very thin |
| Cheek strokes | Rose | `#EC7D84` | Pink + a touch of red |
| Hair | Vanilla | `#FFE5B1` | White + a little yellow ochre |
| Back hair | Butter | `#FADDAB` | The hair mix + a touch more ochre |
| Veil | Blackcurrant | `#574455` | Purple + dark grey + a little brown |
| Dress and sleeves | Cassis | `#554156` | The veil mix, slightly more purple |
| Skull eyes, waist sash | Dark plum | `#35263D` | Dark purple + black |
| Chest edging, inside of the veil | Aubergine | `#423245` | The veil mix + black |
| Headband, ruffles, lace, cuffs, chest panel | Ivory white | `#FBF6FF` | White + a tiny drop of purple |
| Stockings | Pearl white | `#F3EBF1` | White + a tiny drop of pink and grey |
| Skull | Bone white | `#FFFBF5` | White + a tiny drop of cream |
| Bow | Honey | `#FFC469` | Warm yellow + a little orange |
| Crosses, gold lines, chest lacing | Soft gold | `#EBB35F` | Yellow ochre + a little orange, or a metallic gold |
| Shoes | Brown | `#614046` | Brown + a little purple |
| Shoe soles | Dark brown | `#4C3333` | The shoe mix + black |
| Eyes, brows, mouth outline | Dark cherry | `#48272D` | Dark brown + a little red |
| Mouth, inside | Strawberry to dark red | `#FF979C` to `#A14751` | Pink, darker towards the top |
| Eye highlights | Warm white | `#FFFCF9` | White |

### Step by step

1. **Check that it is fully cured.** The surface should be dry and hard, not sticky. If it is tacky or resin seeps from the holes, wear gloves, clean it again with isopropyl alcohol, let it dry completely and cure it longer.
2. **Remove the supports and sand.** Cut the stubs flush, then wet-sand from 400 to 1000 grit. Keep the dust wet and wear the mask. Stay off the face, crosses and gold lines: the face lines are only 0.13-0.24 mm high and sand away in seconds.
3. **Wash** with washing-up liquid and a soft toothbrush, rinse, and let it dry overnight. Shake the water out of the holes underneath.
4. **Prime** with two or three very thin coats from about 20-30 cm. Thick primer fills the face lines. Look for scratches, fix them and prime those spots again.
5. **Paint from light to dark,** in two or three thin coats each, thinned until the paint flows like milk:
   1. skin
   2. hair
   3. white parts: headband, ruffles, lace, stockings and skull
   4. veil, dress and shoes
   5. bow
   6. gold crosses, lines and lacing
6. **Pick out the raised trim.** Load a small brush lightly and drag its side across the crosses and gold lines, so the paint only touches the raised part. Tidy the edges with the veil colour.
7. **Paint the face last,** with the size 000 brush and the raised lines as your guide. Do the dark eye shapes first, then the white highlights and tears, the mouth, and the brows. Dab on the blush softly, then add the cheek strokes. Wipe off mistakes at once with a damp cotton bud.
8. **Add depth (optional).** Brush a thin, darker wash into the hair grooves, under the veil and between the ruffles, and wipe off the excess.
9. **Varnish.** Once the paint is dry, ideally after 24 hours, spray two thin coats of matt varnish. When that has dried, add a drop of gloss to the eyes.

Let every coat dry before the next one, following the times on the label, and test the primer, paint and varnish together on a spare piece or under the base first. Keep the finished figure out of direct sun and heat, which can yellow or warp resin. It is a display piece with small parts, not a toy for children.

## Disclaimer

This is an unofficial, non-commercial fan project. It is not affiliated with, authorized by, sponsored by, or endorsed by [Epid Games](https://epidgames.com/) or any of its partners.

Speaki is a character from *Trickcal: Chibi Go*, created and owned by Epid Games. The character, its name, its design, and all related trademarks, copyrights and other intellectual property belong to Epid Games and their respective rights holders. I claim no ownership of them. The 3D model in this repository is a fan-made interpretation of that character, made for personal, educational and portfolio purposes only.

- The model, viewer and other files here must not be sold or used commercially, and must not be used to imply any association with Epid Games.
- Any rights I hold are limited to my own original work in this repository (such as the scripts and viewer code), and do not extend to the character.

If you are a rights holder and want this project changed or removed, please open an issue or contact me, and I will act on it promptly.
