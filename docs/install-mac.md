# Installing Magic LumenSynth on a Mac

**Download the newest version:**

- [Apple Silicon Mac (M1, M2, M3…)](https://github.com/scoobiekw/MagicLumenSynth/releases/latest/download/MagicLumenSynth-mac-arm64.zip)
- [Intel Mac](https://github.com/scoobiekw/MagicLumenSynth/releases/latest/download/MagicLumenSynth-mac-x86_64.zip)

Not sure which you have? See step 1. Then follow the steps below.

The Mac app needs **macOS 14 (Sonoma) or later**. It isn't notarized by Apple yet, so macOS asks
you to confirm it the first time it opens (step 4).

## 1. Find out which Mac you have

Open the Apple menu > **About This Mac**:

- **Chip: Apple M1, M2, M3…**: an Apple Silicon Mac.
- **Processor: …Intel…**: an Intel Mac.

## 2. Download it

Click the link for your Mac at the top of this page: [Apple Silicon](https://github.com/scoobiekw/MagicLumenSynth/releases/latest/download/MagicLumenSynth-mac-arm64.zip)
or [Intel](https://github.com/scoobiekw/MagicLumenSynth/releases/latest/download/MagicLumenSynth-mac-x86_64.zip). They always fetch the newest version. Every
version, with what changed in it, is on the
[Releases page](https://github.com/scoobiekw/MagicLumenSynth/releases).

## 3. Unzip it and move it to Applications

Safari unzips downloads by itself; with another browser, double-click the zip in Downloads.
Drag **Magic LumenSynth** into the **Applications** folder.

## 4. Open it the first time

Double-click Magic LumenSynth in Applications. macOS stops it, saying Apple can't verify that it's
free of malware. Click **Done** (or **OK**), then:

1. Open the Apple menu > **System Settings** > **Privacy & Security**.
2. Scroll down to **Security**: it says "Magic LumenSynth" was blocked. Click **Open Anyway**.
3. Enter your Mac's password if it asks, and click **Open Anyway** again in the dialog.

macOS remembers this: from now on the app opens with a double-click.

On macOS 14 you can instead Control-click (or right-click) the app in Applications, choose
**Open**, then click **Open** in the dialog.

### If macOS says the app "is damaged and can't be opened"

Versions up to 0.3.01 show this message. Click **Cancel**, not Move to Trash. Open **Terminal**
(Applications > Utilities), paste this line, press Return, then open the app again:

```bash
xattr -dr com.apple.quarantine "/Applications/Magic LumenSynth.app"
```

This only removes the "downloaded from the internet" mark that the browser put on the app.

## 5. Allow what it asks for

macOS asks once for each of these, the first time the app uses it. Click **Allow** for the ones
you'll use:

- **Camera:** for Camera In, bringing live video into a patch.
- **Microphone:** for audio in, so the picture can follow the sound. Any audio input counts as the
  microphone, a mixer's or an audio interface's too.
- **Local network:** for TouchOSC, OSC and other devices on your network that control the app.

If you clicked **Don't Allow** by mistake, turn it on in **System Settings > Privacy & Security**,
under **Camera**, **Microphone** or **Local Network**.

## Updating

The app checks for new versions when it starts (**Help > Check for updates…** checks now). On the
Mac it opens the new release's page rather than installing it: download the zip again (steps 2
and 3), and replace the old app in Applications when the Finder asks. Your settings and patches
are kept. macOS may ask you to confirm the new version (step 4) once.

## NDI

NDI In and NDI Out need NDI's own runtime, which the app can't include (NDI's license). Install the
[NDI 6 Runtime for macOS](https://ndi.link/NDIRedistV6Apple), or NDI Tools for Mac, which includes
it, then open the app. Until one is installed, NDI In and NDI Out say where to get it.

Versions up to 0.3.02 have no NDI on the Mac at all, even with NDI installed. With those, Video Out
can send over Syphon, and OMT In and OMT Out work as on Windows.

If NDI In or NDI Out says it couldn't load the NDI runtime, the folder it is installed in may not
be readable. In Terminal, `ls -ld /usr/local/lib` should start with `drwxr-xr-x`. If it doesn't,
`sudo chmod 755 /usr/local/lib` fixes it, as NDI's install guides say.
