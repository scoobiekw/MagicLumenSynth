# Mapping: three projectors through one splitter

`patches/mapping_splitter_three_projectors.json` · **File > Open patch > Mapping: three projectors through one splitter** · [All guides](README.md)

## What it teaches

**Driving three projectors through a splitter**: a Datapath FX4 or a Matrox TripleHead2Go takes
one wide picture from one GPU output and cuts it into three, one per projector. A splitter's
outputs are locked to each other, so the three projectors change frame together. Separate GPU
outputs drift by up to a frame unless the card has sync hardware.

Windows sees the splitter as **one display**, 5760 × 1080 (three 1920 × 1080 tiles side by
side). So this patch has **one Mapping**, **Splitter**, at 5760 × 1080, and in it **one surface
per projector**, each pinned to its third of the output:

| Surface | Its tile (output px) | Its part of the canvas | Soft L R |
|---|---|---|---|
| **Left projector** | 0–1920 | 0–0.37037 | 0, 15 % |
| **Middle projector** | 1920–3840 | 0.314815–0.685185 | 15 %, 15 % |
| **Right projector** | 3840–5760 | 0.62963–1 | 15 %, 0 |

It is the [three-projector blend](mapping_three_projector_blend.md) (the same 5184 × 1080 canvas,
288 px overlaps and test picture), laid out for a splitter. What to look for: **Splitter
output** shows the three pictures side by side, each fading towards the sides it shares. Each
third is what that projector shows.

## How it's built

```
Test picture ─┬► Left match (Color)   ─► picture1 ┐
              ├► Middle match (Color) ─► picture2 ├► Splitter (Mapping, 5760 x 1080) ─► Splitter output
              └► Right match (Color)  ─► picture3 ┘
```

| Module | Settings that matter |
|---|---|
| **Ramp**, **Grey ramp**, **Grid**, **Circles**, **Test picture** | as in [the three-projector patch](mapping_three_projector_blend.md) |
| **Left / Middle / Right match** (Color) | neutral: Value, the RGB Gains and Gamma, to match one projector's brightness and colour to the others |
| **Splitter** (Mapping) | Width 5760, Height 1080, sender "Splitter"; three surfaces, each showing its own input (**Input** 1, 2, 3, so each has its own match Color), pinned to its third, with soft edges as in the table |

## Why it's built that way

- **One Mapping, because the splitter is one display.** A Mapping's projector window fills one
  screen. The splitter's screen is the wide one, so the Mapping is that size, and the tiles are
  surfaces.
- **The blend helper can't set this up.** It works across Mappings, and gives every surface of
  one Mapping the same part of the canvas. So the input regions and soft edges here were typed
  in (each surface's **Input** view, and **Soft % L R T B**). For other numbers, set three
  Mappings with the helper in the [three-projector patch](mapping_three_projector_blend.md),
  and copy their regions and soft edges here.
- **Pin corners inward only.** Each surface must stay inside its third: a corner dragged past
  its tile's edge, or a Bend that bows outward, draws onto the **neighbouring projector**. On
  separate outputs that part would just be cut off.
- **Keystone moves all three.** The Mapping's Keystone frame is the whole 5760 px output. To fix
  one projector, move its surface's four corners instead: for one surface, its corner pin is
  that projector's keystone.
- **Test card and Blackout are for all three.** The test card fills the whole output with one
  name and size. **Edit** (E) still outlines each surface, and **Blend check** works per soft
  edge.
- **Combine output (#197)** fixes these: one Mapping per projector, tiled into one output for
  the splitter, so the blend helper, Keystone, the test card and Blackout work per projector
  again. Until it lands, this patch is the way to drive a splitter.

## Try this

- Turn on **Edit** (E): the three surfaces' outlines show in the **Splitter output**, one per
  third. In the Mapping pane's Output view, click **Middle projector**'s top-left
  corner handle and nudge it left with the arrows (Shift for 10 px): the outline crosses into the left projector's third. That light would
  land on the left projector. Ctrl+Z.
- Set **Check: grey** in the Mapping pane head: each third shows flat grey through its soft
  edges. On the wall the three should add up to one even grey.
- Lower **Middle match**'s **Value** to 0.9: the middle third dims. On a rig whose middle
  projector is brighter than the others, this matches it (use the projector's own menu first).
- With the splitter connected, open **View > Projector window > Splitter** on the splitter's
  5760 × 1080 screen, and follow [the run sheet](../projector-test-plan.md).

## With what's new

- **Combine output** (#197), when it lands, replaces this patch's single Mapping: three
  Mappings (as in the three-projector patch) into a Combine at 5760 × 1080.
