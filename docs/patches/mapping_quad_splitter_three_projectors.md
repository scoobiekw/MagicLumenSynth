# Mapping: three projectors through a 4K quad splitter

`patches/mapping_quad_splitter_three_projectors.json` · **File > Open patch > Projection mapping > Mapping: three projectors through a 4K quad splitter** · [All guides](README.md)

## What it teaches

**Driving projectors through a 4K quad splitter**: a "4K to quad 1080p" wall controller takes one
3840 × 2160 (UHD) picture from one GPU output, and cuts it 2 × 2 into four 1920 × 1080 outputs,
numbered **left to right, top to bottom**: tile 1 top-left, 2 top-right, 3 bottom-left, 4
bottom-right. A splitter's outputs are locked to each other, so the projectors change frame
together. Separate GPU outputs drift by up to a frame unless the card has sync hardware.

Windows sees the controller as **one display**, 3840 × 2160. So this patch has **one Viewport Out**,
**Quad splitter**, at 3840 × 2160, and in it **one surface per projector**, each pinned to its
tile. Three projectors (left, middle, right on the wall) take tiles 1, 2 and 3. Tile 4 has no
surface, so it's black.

| Surface | Its tile (output px) | Its part of the canvas (across) | Soft L R |
|---|---|---|---|
| **Left projector (tile 1)** | x 0–1920, y 0–1080 | 0–0.37037 | 0, 15 % |
| **Middle projector (tile 2)** | x 1920–3840, y 0–1080 | 0.314815–0.685185 | 15 %, 15 % |
| **Right projector (tile 3)** | x 0–1920, y 1080–2160 | 0.62963–1 | 15 %, 0 |

Each surface takes the whole canvas height (0–1). It is the [three-projector
blend](mapping_three_projector_blend.md): the same 5184 × 1080 canvas, 288 px overlaps and test
picture, laid out for the quad. What to look for: **Splitter output** shows three tiles, each
fading towards the sides it shares, and a black fourth. The tiles sit in a square on the output,
but a row on the wall: which tile feeds which projector is a matter of cables, not of the
picture.

## How it's built

```
Test picture ─┬► Left match (Color)   ─► picture1 ┐
              ├► Middle match (Color) ─► picture2 ├► Quad splitter (Viewport Out, 3840 x 2160) ─► Splitter output
              └► Right match (Color)  ─► picture3 ┘
```

| Module | Settings that matter |
|---|---|
| **Ramp**, **Gray ramp**, **Grid**, **Circles**, **Test picture** | as in [the three-projector patch](mapping_three_projector_blend.md) |
| **Left / Middle / Right match** (Color) | neutral: Value, the RGB Gains and Gamma, to match one projector's brightness and color to the others |
| **Quad splitter** (Viewport Out) | Width 3840, Height 2160, sender "Quad splitter"; three surfaces, each showing its own input (**Input** 1, 2, 3, from its match Color), pinned to its tile, with soft edges as in the table |

## Why it's built that way

- **One Viewport Out, because the controller is one display.** A Viewport Out's projector window fills one
  screen. The controller's screen is the 4K one, so the Viewport Out is that size, and the tiles are
  surfaces.
- **The blend helper can't set this up.** It works across Viewport Outs, and gives every surface of
  one Viewport Out the same part of the canvas. So the viewports and soft edges here were typed
  in (each surface's **Input** view, and **Soft % L R T B**). For other numbers, set three
  Viewport Outs with the helper in the [three-projector patch](mapping_three_projector_blend.md),
  and copy their regions and soft edges here.
- **Pin corners inward only.** Each surface must stay inside its tile. A corner dragged past its
  tile's edge, or a Bend that bows outward, draws onto **another projector** (the tile beside
  it or below it). On separate outputs that part would just be cut off.
- **Keystone moves all of them.** The Viewport Out's Keystone frame is the whole 4K output. To fix one
  projector, move its surface's four corners instead: for one surface, its corner pin is that
  projector's keystone.
- **Test card and Blackout are for the whole output.** The test card fills all four tiles with
  one name and size. **Edit** (E) still outlines each surface, and **Blend check** works per soft
  edge.
- **Two projectors** use tiles 1 and 2 (the top row): delete **Right projector (tile 3)**, and
  set the other two's viewports and soft edges for one overlap.
- **The Combine module avoids these limits.** It tiles several Viewport Outs, one per projector, into the 4K
  output, so the blend helper, Keystone, the test card and Blackout work per projector again. This
  patch shows the other way, with one Viewport Out and nothing to combine.

## Try this

- Turn on **Edit** (E): the three surfaces' outlines show in the **Splitter output**, one per
  tile. In the Outputs window's Output view, click **Right projector (tile 3)**'s top-left corner
  handle and nudge it up with the arrows (Shift for 10 px): the outline crosses into tile 1, so
  that light would land on the left projector. Ctrl+Z.
- Set **Check: gray** in the Outputs window head: each tile shows flat gray through its soft
  edges. On the wall, the three should add up to one even gray.
- Lower **Middle match**'s **Value** to 0.9: tile 2 dims. On a rig whose middle projector is
  brighter than the others, this matches it (use the projector's own menu first).
- With the controller connected, open **View > Output on a screen > Quad splitter** on its
  3840 × 2160 screen, and follow [the run sheet](../projector-test-plan.md).

## With what's new

- **Combine** can replace this patch's single Viewport Out: wire three Viewport Outs (as in the
  three-projector patch) into a Combine at 3840 × 2160, 2 × 2.
- **Another splitter**: a Datapath FX4 or Matrox TripleHead2Go in a 1 × 3 row takes 5760 ×
  1080. Set the Viewport Out to that size and pin the surfaces to thirds across (x 0–⅓, ⅓–⅔, ⅔–1,
  the whole height): [the run sheet](../projector-test-plan.md#21-the-splitter) has the table.
