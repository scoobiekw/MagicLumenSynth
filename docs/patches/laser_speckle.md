# Laser speckle: a rough surface in a laser's light

`patches/laser_speckle.json` · **File > Open patch > Pictures and effects > Laser speckle: a rough surface in a laser's light** · [All guides](README.md)

## What it teaches

**Speckle**: the grainy sparkle a laser makes on any matt surface. A rough surface sends back
light from many points at slightly different distances. A laser's light is coherent over a
long path, so the light from each patch of the surface interferes with itself and comes out bright
or dark at random: a field of tiny spots that twinkle as anything moves. In white light, coherent over only a micron or
two, the same surface looks evenly lit.

What to look for: the **Rough surface** Viewer is grey noise; **Laser: speckle** turns it into
sharp bright and dark grains; **White light: no speckle** shows the same surface as flat grey.

## How it's built

```
Rough surface (ISF shader) ─┬─► Path ─► Laser (Interference, 532 nm) ──► Video Out
                            └─► Path ─► White light (Interference)
```

| Module | Settings that matter |
|---|---|
| **Rough surface** (an ISF shader the patch carries) | Grain 0.012 of the canvas's height; Boil 0.3: that share of each grain's height glides to a new random one every second |
| **Laser** (Interference) | laser, 532 nm; Path scale 2000 nm, Path offset 3000 nm; Path offset on a 4-bar LFO |
| **White light** (Interference) | white; the same Path scale and offset |

The surface's grey, 0 to 1, becomes a path difference of 3000 to 5000 nm.

## Why it's built that way

- **A noisy Path, not a noisy picture.** Speckle isn't noise added to the light: it is
  interference, made by random path differences. So the noise goes into Interference's **Path**,
  and the brightness comes out of the physics.
- **3 to 5 µm of path.** Many wavelengths of path give the laser fully random phases, so every
  grain is independent. The same path is far past white light's coherence length, which is why
  its colours wash out to grey.
- **Boil.** A real surface moves, or the laser does, and speckle boils. Boil is how much of each
  grain's height keeps gliding to a new random one, second by second, with no jumps; at 0 the
  surface holds still.
- **The shader travels with the patch.** It is carried in the patch file, so the patch opens on any
  computer, with or without the shader in your Shaders folder.

## Try this

- Raise **Grain** on the Rough surface: bigger grains, as from a closer surface or a smaller
  aperture.
- Set Boil to 0: the speckle freezes, and only the 4-bar LFO on the path offset makes it twinkle.
- Change the Laser's wavelength from 532 to 633 nm (a red HeNe laser): the same grains, a different
  pattern of bright and dark.
- Set the White light's Path offset to 0: near the zero path, white light shows colours again
  (thin-film colours), and fades back to grey as you raise the offset.
- Put the Laser into the light of a Polarizer (its **Light** input): speckle through a stressed
  sheet.
