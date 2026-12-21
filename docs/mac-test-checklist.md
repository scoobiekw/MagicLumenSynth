# Mac tester checklist

The Mac build boots and runs on Apple Silicon (confirmed 2026-12-21). These are the open questions
only a person at a Mac can answer. Work down the list, mark each item **pass**, **fail** or
**skipped**, and for any fail note the macOS version, the Mac (chip), the app version (Help >
About) and what you saw. Paste the result on #54, the show-check issue.

If something fails, the log is in the settings folder: **File > Settings > Open settings folder**.

## 1. Install and first open

- [ ] Intel Mac: the `x86_64` zip opens and runs too (only Apple Silicon is confirmed).
- [ ] The first open follows [install-mac.md](install-mac.md) step 4 as written: "Open Anyway" in
      Privacy & Security works, and a second double-click opens it without asking.
- [ ] Help > Check for updates… opens the release page (the Mac doesn't install updates itself).
- [ ] Quitting (Cmd-Q, or the red close button on the main window) leaves no Magic LumenSynth
      process in Activity Monitor.

## 2. Permissions

- [ ] **Camera:** add a Camera In. macOS asks once; after Allow the picture shows.
- [ ] **Microphone:** turn on audio in. macOS asks once; the picture follows the sound.
- [ ] **Local network:** open TouchOSC or the web controller on a tablet. macOS asks once; after
      Allow the tablet connects.
- [ ] After **Don't Allow**, turning it on in System Settings > Privacy & Security works after
      restarting the app.

## 3. Video in and out

- [ ] **Syphon out:** Video Out shows in a Syphon client (Resolume, Syphon Simple Client, MadMapper).
- [ ] **Syphon in:** Texture In picks up another app's Syphon server.
- [ ] **NDI:** with the NDI 6 Runtime installed, NDI Out shows in NDI Studio Monitor, and NDI In
      shows another NDI source. Without the runtime, the app explains what to install.
- [ ] **Camera In:** the built-in camera and a USB camera or capture card both show, and unplugging
      one mid-patch doesn't crash the app.
- [ ] **Media:** a video file and a still image play in a Media module.
- [ ] **Fullscreen output:** an Output window goes fullscreen on a second display (projector or
      TV), with no menu bar or Dock showing, and stays there when the main window is clicked.

## 4. PTZ cameras (if you have one)

- [ ] **VISCA over IP:** pan, tilt and zoom move the camera; small joystick moves are smooth.
- [ ] **NDI PTZ:** the same, with an NDI camera.
- [ ] The built-in Tongveo profile (if it's a Tongveo) gives the expected speeds.

## 5. Controllers

- [ ] **MIDI:** a USB MIDI controller shows up; learn a fader; LEDs and rings follow the app.
- [ ] **TouchOSC:** the shipped layout on a tablet controls the app, and the app's changes show on it.
- [ ] **Web controller in Safari (iPad or Mac):** scan the QR code in File > Settings; the layout
      draws; faders, XY pads and buttons work. Drag the crossfader and lift your finger: it should
      stay where you left it, with no jump back and forth.
- [ ] Web controller added to the iPad Home Screen opens without Safari's bars, and the screen
      stays on while it's open.

## 6. The app on macOS

- [ ] **Keyboard shortcuts** use Cmd where Windows uses Ctrl (Cmd-S, Cmd-Z, Cmd-Shift-Z, Cmd-C,
      Cmd-V), and the menu shows Cmd.
- [ ] Right-click (or Control-click, or a two-finger click) opens the context menus.
- [ ] Trackpad: two-finger scroll pans the graph; pinch zooms it.
- [ ] **A Viewer pane moved to a second window** shows its picture there (it fails on macOS CI, #55).
- [ ] Fonts in Text modules look right, and the font list shows your Mac's fonts.
- [ ] ISF shaders in `/Library/Graphics/ISF` show up as sources.
- [ ] MilkDrop presets load and play.
- [ ] Retina: the app and its Viewers are sharp, not blurry, on a Retina display.

## 7. Performance

- [ ] The instrument patch at 1080p holds 60 fps (or the host's target), as the status bar shows,
      for 10 minutes with a few Takes and Look loads.
- [ ] The fans and the Mac's temperature stay reasonable over that time (note the Mac model).
- [ ] Sleep and wake: after the lid closes and opens, the app carries on and tablets reconnect.
