# Print QA: chibi nun, 110 mm

Measured by `print/scripts/step5_print.py` in Blender 4.5.17 LTS. No slicer and no printer was used, so nothing here says how the part prints.

## Files

| File | Size | Content |
|---|---|---|
| `chibi_nun_110mm_solid.stl` | 23.3 MB | one solid mesh, 466798 triangles, binary, millimetres, scale 1.0 |
| `chibi_nun_110mm_assembly.3mf` | 8.5 MB | 160 closed parts in the groups Veil, Costume and Head_Hair, 23 named materials with colours, 757308 triangles, overlapping on purpose |

Print the STL. The 3MF is for colour separation or for printing parts apart; its build item is moved by (60, 55, 0) mm so that all coordinates are positive, as the 3MF specification advises.

## Size

|  |  |
|---|---|
| Bounding box X x Y x Z | 104.42 x 99.88 x 110.00 mm |
| Volume | 442.9 cm3 |
| Resin, printed solid | about 487 g at 1.1 g/cm3 |
| Resin, hollowed with a 2.5 mm wall | about 130 g (118 cm3) |
| Triangles | 466798 |

## Checks

The 3D-Print Toolbox add-on is not installed here. These are the same tests with the same names, written for this script. "STL" means the exported file read back from disk.

| Test | Merged mesh | STL | Result |
|---|---|---|---|
| Non-manifold edges | 0 | 0 | pass |
| Bad contiguous edges | 0 | 0 | pass |
| Intersecting faces | 0 | 0 | pass |
| Zero-area faces (0.0001 mm2 or less) | 0 | 0 | pass |
| Zero-area faces (under 1e-8 mm2) | 0 | 0 | pass |
| Zero-length edges (0.0001 mm or less) | 0 | 0 | pass |
| Sharp edges (add-on test, over 160 degrees) | 0 | 0 | pass |
| Floating debris shells | 0 | 0 | pass |
| Sealed cavities | 0 | 0 | pass |
| Shells | 1 | 1 | pass |
| Lowest point, Z in mm | 0.0000 | 0.0000 | pass |
| Contact area on the floor, mm2 | 468 | 468 | info |
| Overhangs over 45 degrees, mm2 | 8075 of 54699 | 8075 | info |
| Thin faces, ray under 1.2 mm, mm2 | 437 (0.8%) | same mesh | classified below: no truly thin wall |

## Wall thickness, minimum 1.2 mm

An inward ray reports every sharp corner as thin, so each of 1641274 surface points was also tested with a 1.2 mm ball that touches the surface from inside. Where the ball does not fit, the distance to the nearest place where it does fit, through solid material, decides:

| Class | Criterion | Area, mm2 | Share |
|---|---|---|---|
| Thick enough | ray at least 1.2 mm and the ball fits | 51377 | 93.9% |
| a. Relief | raised detail within 0.6 mm of the part that carries it | 1628 | 3.0% |
| b. Corners and edges | within 0.6 mm of material that takes the ball | 1694 | 3.1% |
| c. Truly thin | farther than 0.6 mm | 0.00 | 0.00% |

Class c, the only failures: none.

"None" depends on that 0.6 mm limit: a lip or web that ends less than 0.6 mm from thick material counts as a corner. These are the thinnest places of that kind that were looked at one by one:

| Place | Position | Thinnest ray | Reach beyond thick material | What it is |
|---|---|---|---|---|
| Curtain, notch at its base | (2.3, 32.2, 2.6) | 0.06 mm | 0.54 mm | small step in the side of a massive block |
| Left side lock, tip | (-26.3, -28.3, 31.6) | 0.04 mm | 0.28 mm | 0.2 mm step at the corner of a tip 5 to 6 mm wide |
| Right side lock, tip | (26.3, -28.3, 31.6) | 0.07 mm | 0.28 mm | the same on the right |
| Bow wing L, beside the knot | (-2.2, -24.5, 32.3) | 0.92 mm | 0.24 mm | ridge between two folds, on a wing about 4 mm thick |
| Bow wing R, beside the knot | (2.2, -24.5, 32.3) | 0.92 mm | 0.23 mm | ridge between two folds, on a wing about 4 mm thick |
| Sash lip, right hip | (13.1, 4.1, 35) | 1.06 mm | 0.58 mm | backed by a filler |
| Scapular welt L, lower end | (-5.6, -19.2, 21) | 0.90 mm | 0.54 mm | backed by a filler |
| Scapular welt R, lower end | (5.6, -19.2, 21) | 0.03 mm | 0.53 mm | backed by a filler |

Three features did hang free before: the lip of the sash on the right hip (0.84 mm thick, reaching 1.26 mm beyond thick material) and the lower ends of both scapular welts (0.9 mm thick, reaching 0.74 mm). They are now backed by 5 small ellipsoids, 1.4 to 2 mm across and up to 4.4 mm long, in the crook under the sash and behind the welts, where they show only from below. They are named "Filler" in the 3MF.

## Relief height on the merged mesh

| Detail | Median, mm | 10th to 90th percentile | Before the union |
|---|---|---|---|
| Veil crosses (23) | 0.430 | 0.428 to 0.432 | 0.430 |
| Skirt crosses (10) | 0.430 | 0.428 to 0.430 | 0.430 |
| Headband cross | 0.430 | 0.429 to 0.430 | 0.430 |
| Veil piping | 0.430 | 0.428 to 0.431 | 0.430 |
| Skirt hem line | 0.429 | 0.426 to 0.430 | 0.429 |
| Waist seams (2) | 0.430 | 0.427 to 0.430 | 0.430 |
| Corset lacing (2 tapes) | 0.432 | 0.430 to 0.860 | 0.432 |
| Scapular welts (2) | 0.532 | 0.349 to 0.567 | 0.520 |
| Brows (4) | 0.242 | 0.206 to 0.259 | 0.221 |
| Cheek strokes (6) | 0.167 | 0.161 to 0.176 | 0.167 |
| Eyes and tear rims | 0.431 | 0.153 to 0.443 | 0.429 |

Where the two tapes cross, the lacing is twice as high. The eyes and tear rims are stacks of layers, so their height varies.

The union is a Boolean, not a remesh, so no relief was lost. Merging slivers moved the surface by at most 0.013 mm.

## Before you print

- **It is solid: 443 cm3, about 487 g.** Consider hollowing it in the slicer. At a 2.5 mm wall the inside becomes one connected chamber of 325 cm3, from Z = 2.9 to Z = 106.9 mm, and the weight falls to about 130 g.
- **Drain holes**: put them where the figure stands on its base, so they are out of sight. The chamber comes within 2.5 to 4.5 mm of the floor near (-17.9, 30.5), (-33.7, 32.1), (23.7, 26.7), (37.2, 9.8). Use two or more holes of at least 3 mm there, and one vent in the recess under the back of the veil, for example near (15.6, 35.1, 44.5): the chamber lies right behind it, and it cannot be seen from level or from above. If it is printed standing on the plate, the plate closes those holes, so the vent is not optional.
- **Supports**: 8075 mm2 (15%) of the surface overhangs by more than 45 degrees. Most of it: inside of the veil 1475 mm2, underside of the hair 1464 mm2, face and chin 1425 mm2, bodice 504 mm2, back hair 434 mm2, veil ruffles 422 mm2. The undercut below the veil is deep, and supports in there are hard to reach with a tool afterwards.
- **Base**: it stands on 18 separate flat patches, 468 mm2 in all; the largest are right leg 65 mm2 at (-15, 24.5), left leg 65 mm2 at (-30.7, 26), back hair 56 mm2 at (22.1, 26.5), back hair 44 mm2 at (35.3, 10.1). The centre of mass, at (-0.1, 0.5, 57.9), lies inside their outline.
- **Face**: the eyes, mouth and lines are very low steps. The smallest step between two layers is about 0.135 mm (Tear R), and most lines stand 0.17 to 0.24 mm above the skin. At 0.05 mm layers that is 2 to 5 layers, so sanding or thick primer can erase them.
- **Facets**: the STL is made of flat triangles. They deviate from the smooth curve by 0.007 mm on average and 0.10 mm at worst, and 95% of them by less than 0.020 mm. The bends may still show on glossy resin, above all on the fringe, sleeves, stockings and back hair. They come from the part meshes, not from the union.
- **Crevices**: 86 narrow places where two surfaces meet, 28 mm2 in all, are under 0.35 mm wide. They are open, and will fill with resin. The largest: two strands of the fringe near (16.9, -41.4, 78.3); inside of the veil and headband near (35.3, -15, 87); inside of the veil and headband near (-35.3, -15, 86.9); skirt and back hair near (-10.5, 31.9, 36.4).

## Deviations from the specification

- The specification asks for a Voxel Remesh at 0.07 mm, smoothing and Decimate at 0.6. None was used, because the MANIFOLD Boolean gave a clean union and keeps the edges exact. 25 sealed pockets (0.78 mm3 together) were filled.
- The tests are rewritten versions of the 3D-Print Toolbox tests, not the add-on itself.
- The 3MF was read back by two XML readers (this script and .NET) and checked against the core specification, but it has not been opened in a slicer or another 3MF program. The STL has not been opened in a slicer either.
- The 3MF keeps the parts apart, so it holds the hidden overlaps and the sealed pockets that the STL no longer has.
