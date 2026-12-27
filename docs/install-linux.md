# Running on Linux, from source

There is no Linux download yet, but Magic LumenSynth runs from its source code, with its page in your
web browser. These steps were checked on a clean **Ubuntu 24.04** (64-bit Intel or AMD) without a
graphics card. Nobody has reported on a real Linux desktop yet, so treat it as experimental and don't
plan a show on it. [Tell us how it went](https://github.com/scoobiekw/MagicLumenSynth/issues/19).

You need Python 3.12 or newer, a graphics driver with OpenGL 3.3, and Chrome, Edge or another
Chromium browser.

## 1. Install what it needs

On Ubuntu or Debian:

```bash
sudo apt update
sudo apt install git python3-venv libportaudio2 avahi-daemon
```

`libportaudio2` is for audio in. `avahi-daemon` lets NDI find sources on your network.

## 2. Get the code

```bash
git clone https://github.com/scoobiekw/MagicLumenSynth.git
cd MagicLumenSynth
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements/app-linux.txt
```

## 3. Run it

```bash
.venv/bin/python -m lumensynth --browser
```

Your browser opens the app's page, at `http://127.0.0.1:8775`. To quit, press <kbd>Ctrl</kbd>+<kbd>C</kbd> in
the terminal: closing the browser tab leaves the app running. Settings and your last patch are kept in
`~/.config/MagicLumenSynth`.

## 4. Update it

```bash
git pull
.venv/bin/python -m pip install -r requirements/app-linux.txt
```

## What works, and what doesn't

| | On Linux |
| --- | --- |
| Drawing patches, and the page in the browser | Works |
| NDI In and NDI Out | Work |
| OSC, network MIDI (rtpMIDI) and the web controller | Should work: their tests pass on Linux |
| Cameras, USB MIDI, audio in, Ableton Link | Install, but haven't been tried with real devices |
| The app's own window | Not yet: use `--browser` |
| Full Screen outputs to a projector or display | Windows only: send over NDI instead |
| Video Out | Not on Linux: it needs Spout (Windows) or Syphon (Mac) |
| OMT In and OMT Out | Not on Linux: OMT has no Linux release |
| FFGL plugins and game controllers | Windows only |

## If something goes wrong

- **"GPU: drawing on llvmpipe"** along the top of the page means Linux is drawing without your graphics
  card, so frames will drop. Install your card's driver, then start the app again.
- **`ALSA lib seq_hw.c … open /dev/snd/seq failed`** in the terminal means the computer has no MIDI
  devices. Everything else still works.
- **No NDI sources** in the list: check that Avahi is running, with `systemctl status avahi-daemon`.
