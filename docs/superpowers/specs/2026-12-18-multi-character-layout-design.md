# One folder per character

## Why

The repo was built for Speaki alone: its files sit at the top level and the scripts point there. A second character,
Sparrot, is next. Each character should go through the same route (Blender generator, GLB, offline viewer page and,
optionally, a resin print version) without their files mixing.

## Goals

- `speaki/` holds everything that is Speaki's, with the same inside layout as the old top level.
- `sparrot/` exists, ready for its references and generator.
- The viewer code and its packer are shared, at the top level, and work for any character.
- The top-level README is a short front page: one entry per character and the shared disclaimer.

## Non-goals

- No change to the Speaki model, its renders or its print files.
- No Sparrot model yet.
- No character switcher in the viewer.
- No GitHub repo rename (the owner may do that on GitHub).

## Approaches

1. **One viewer page per character (picked).** `speaki/index.html`, `sparrot/index.html`. Each page stays a single file
   that can be shared on its own.
2. One page with a character switcher. Both models embedded would make one page of 30 MB or more. Can come later.

## Layout

```
README.md          front page
package.json       npm run pack -- <character>
viewer/            viewer.js, pack.mjs (from scripts/)
speaki/
  README.md        the old README: demo GIF, print and paint guide
  index.html
  scripts/generate_speaki.py
  models/ previews/ references/ docs/
  print/           scripts and export in git; checkpoints, renders, refs, BRIEF.md local only
  work/            local only
sparrot/
  README.md        placeholder
  references/      for the blueprint and photos
```

## Decided

- Files move with `git mv`, so history follows them.
- Scripts are run from inside the character's folder. Paths in the generator, print scripts and packer are fixed to match.
- The three Speaki-only parts of the viewer become settings in the character's page: its name, the fallback portrait, and
  the face-paint materials that should not cast shadows.
- The local `work/` folder and the demo recorder move under `speaki/`, with the recorder's page path fixed.

## Left to the builder

- How the page passes its settings to the viewer.
- Wording of the front page and the Sparrot placeholder.
