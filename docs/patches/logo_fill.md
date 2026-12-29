# Logo fill 1: a clip inside a solid logo

`patches/logo_fill.json` · **File > Open patch > Pictures and effects > Logo fill 1: a clip inside a solid logo** · [All guides](README.md)

## What it teaches

**How to fill a logo with a moving picture.** The logo is solid black on a transparent background.
A clip plays inside it, and the background still shows around it.

It takes two ideas:

- **Transparency.** At each point, a picture also says how solid it is. That is its alpha. The logo
  is solid, and everything round it is clear.
- **A mask.** One layer of a **Compositor** can cut the layers beneath it, instead of being drawn
  on them. In **mask** mode, what is beneath stays only where the mask is solid. The mask's own
  color never shows, so a black logo works as well as a white one.

What to look for: the four Viewers along the top are the four steps, from left to right.

## How it's built

```
Logo (Media) ─────────► Fill the logo (Compositor, mask) ──► Lay it over (Compositor) ──► Video Out
Fill (Media, a clip) ─►                                      ▲
Background (Solid) ──────────────────────────────────────────┘
```

| Viewer | What it shows | How |
|---|---|---|
| **1. The logo** | the black logo, with the background round it and inside its loops | **Show the logo**, a Compositor: Background below, Logo on top in **alpha** mode |
| **2. The fill** | the clip, filling the frame | **Fill**, a Media module |
| **3. The logo, filled** | the clip, only where the logo is | **Fill the logo**, a Compositor: Fill below, Logo on top in **mask** mode |
| **4. Laid over** | the finished picture | **Lay it over**, a Compositor: Background below, step 3 on top in **alpha** mode |

## Why it's built that way

- **Step 1 is only there to look at.** A Viewer shows transparent parts as black, so a black logo on
  its own would be all black. Laid over a blue background, you can see it.
- **The logo goes on top in step 3.** A mask cuts what is beneath it. With the clip on top, the
  logo would be what gets cut.
- **Two Compositors, not one.** A mask cuts every layer beneath it. If the background were in the
  same Compositor, it would be cut to the logo too. Cut first, then lay the result over the rest.
- **The result stays transparent.** Step 3 is clear outside the logo, so it can go over anything:
  another clip, a camera, a whole show.

## Try this

- **Use your own logo.** Select **Logo** and choose a file. It needs a transparent background, so use
  a PNG that has one.
- **Fill the outside instead.** In **Fill the logo**, set the top layer's mode to **mask inverted**.
  The clip now fills everything but the logo.
- **Lift it off the background.** Put a **Drop shadow** between **Fill the logo** and **Lay it over**.
  The shadow follows the logo's outline, because the outline is still in the picture.
- **Do it all in one box.** Add a **Shape mask**. Wire Logo into **Shape** and Fill into **Fill**, and
  set **fills** to **whole shape**. Wire it into **Lay it over** in place of step 3: the picture is
  the same.
- **Go on to [Logo fill 2](logo_fill_light_parts.md)**, for a logo with white, gray and black in it.
