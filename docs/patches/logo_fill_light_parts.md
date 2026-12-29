# Logo fill 2: only a logo's light parts

`patches/logo_fill_light_parts.json` · **File > Open patch > Pictures and effects > Logo fill 2: only a logo's light parts** · [All guides](README.md)

## What it teaches

**How to fill a logo and keep its look.** This logo has white and gray letters, chiseled so they
catch the light, on a black outline. A plain mask would fill all of it, and the letters would run
into their outline. Here the clip fills only the light parts, the outline stays black, and the grays
still shade the letters.

It adds two ideas to [Logo fill 1](logo_fill.md), so do that one first:

- **A Luma key makes the dark parts clear.** What is left to mask with is only the light parts.
- **Multiply keeps the shading.** Where the logo is white, the clip shows as it is. Where it is
  gray, the clip is darker. Where it is black, it stays black.

What to look for: between Viewers 1 and 2, the black round the letters turns into background. In
Viewer 3 the letters are filled but flat. In Viewer 4 they look carved again.

## How it's built

```
Logo (Media) ──┬──► Light parts (Luma key) ──► Fill the light (Compositor, mask) ──► Put it back (Compositor) ──► Video Out
               │    Fill (Media, a clip) ────►                                       ▲
               ├─────────────────────────────────────────────────────────────────────┤
Background (Solid) ──────────────────────────────────────────────────────────────────┘
```

| Viewer | What it shows | How |
|---|---|---|
| **1. The logo** | the logo as it is | **Show the logo**, a Compositor: Background below, Logo on top |
| **2. Its light parts** | the same, with its black gone | **Light parts**, a Luma key with **threshold** 0.2, laid over Background by **Show the light** |
| **3. Light, filled** | the clip, only in the light parts | **Fill the light**, a Compositor: Fill below, Light parts on top in **mask** mode |
| **4. Put back** | the finished picture | **Put it back**, a Compositor: Background, then Logo in **alpha** mode, then step 3 on top in **multiply** mode |

## Why it's built that way

- **The logo is used twice.** Once to cut the clip, and once as itself, beneath the filled parts. The
  second time brings back what the Luma key took away.
- **Multiply is on the top layer.** It multiplies the clip with what is beneath it. Inside the logo,
  that is the logo.
- **The threshold is low.** At 0.2 even the darkest gray counts as light, and only the black is left
  out. The grays shade the clip instead of being cut away.

## Try this

- **See the clip without the shading.** In **Put it back**, set the top layer's mode to **alpha**. The
  outline is still there, but the letters are flat.
- **Raise the threshold.** Turn up **threshold** in **Light parts**. The darker grays drop out one
  after another, and the logo's own gray shows there instead of the clip.
- **Use your own logo.** Select **Logo** and choose a PNG with a transparent background. If its dark
  parts fill too, raise the threshold a little.
- **Do it all in one box.** Add a **Shape mask**. Wire Logo into **Shape** and Fill into **Fill**, and
  leave **fills** at **light parts**. Lay it over the background: the picture is the same. Its
  **shading** does what multiply does here.
