# Command line

From a checkout of the source, start the app with `python -m lumensynth`. The Windows app, `MagicLumenSynth.exe`, takes the same options.

## Examples

Open a patch file:

```powershell
MagicLumenSynth.exe --patch show.json
```

Serve the page with no window, for a computer you control from elsewhere on the desk:

```powershell
python -m lumensynth --no-window
```

Render one frame of a patch to a picture, two seconds in:

```powershell
python -m lumensynth --patch show.json --size 1920x1080 --time 2 --out frame.png
```

## Options

<!-- generated: command_line -->

## Environment variables

| Variable | What it does |
|---|---|
| `LUMENSYNTH_CONFIG_DIR` | Use another settings folder |
| `LUMENSYNTH_OMT_DOWNLOAD` | `0` stops the app downloading libomt for OMT |
| `LUMENSYNTH_OMT_DIR` | A folder holding a libomt of your own |
