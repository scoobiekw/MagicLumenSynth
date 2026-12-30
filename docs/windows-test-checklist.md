# Windows tester checklist

The Windows build is the one the maintainer plays shows on, and CI tests it on every pull request.
These are the checks that only a person at a Windows PC can make: real devices, a second screen, a
tablet on the network, a laptop with two GPUs. Work down the list, mark each item **pass**, **fail**
or **skipped**, and for any fail note the Windows version, the PC (GPU and, on a laptop, which GPU
the app runs on), the app version (Help > About) and what you saw. Paste the result on #54, the
show-check issue. The Mac checklist is [mac-test-checklist.md](mac-test-checklist.md).

If something fails, attach the log: **Help > Show the log folder** opens it.

## 1. Install, first open and updates

- [ ] The release's `MagicLumenSynth.exe` opens. If SmartScreen says "Windows protected your PC",
      **More info > Run anyway** opens it, and the next open doesn't ask again.
- [ ] Windows Firewall asks once, the first time a tablet or another app connects; after **Allow**
      on private networks, it connects.
- [ ] Help > Check for updates… finds a newer release, installs it and restarts into it, keeping
      the settings and the current patch.
- [ ] Quitting (File > Quit, or closing the main window) leaves no MagicLumenSynth process in Task
      Manager, and starting it again works straight away (its ports are free).
- [ ] **Laptop with two GPUs:** with the app assigned to the discrete GPU as the README says
      ("Laptops with two GPUs"), Help > About's Renderer line names the NVIDIA or AMD GPU, not the
      Intel one.

## 2. Keyboard, mouse and dialogs

- [ ] With the app running, typing in another app (a browser, Notepad) on a USB keyboard has no lag,
      even with MIDI devices connected (#718).
- [ ] Right-click in a text box (the Paste Shadertoy shader… dialog, a module's name) opens the
      usual Cut/Copy/Paste menu, and Paste works (#718).
- [ ] Ctrl shortcuts work and show in the menus: Ctrl+S, Ctrl+Z, Ctrl+Y, Ctrl+C, Ctrl+V, Del.
- [ ] File > Settings > Keys: rebind a key, then check that it works and shows in Help > Keyboard
      shortcuts.
- [ ] On a touch screen or pen, dragging boxes and faders in the node graph works.

## 3. Video in and out

- [ ] **Spout out:** Video Out shows in a Spout receiver (Resolume, TouchDesigner, Spout Receiver).
- [ ] **Spout in:** Texture In picks up another app's Spout sender (Resolume, NestDrop).
- [ ] **NDI:** with the NDI 6 Runtime installed, NDI Out shows in NDI Studio Monitor and NDI In
      shows another NDI source (NDI Webcam, a PTZ camera). Without the runtime, the app explains
      what to install.
- [ ] **OMT:** OMT Out shows in an OMT receiver, and OMT In receives one.
- [ ] **Camera In:** each camera or capture device in regular use shows by name and gives a
      picture within about 5 s, at its own size and frame rate. #88 has the full device checks;
      add each device to its table.
- [ ] **Camera unplugged and plugged back in** while running: the box says so, then picks it up
      again, and the app doesn't crash.
- [ ] **Blackmagic DeckLink** (if you have one): does it show up in Camera In as "Blackmagic WDM
      Capture", and does it deliver frames? Note the latency (#313).
- [ ] **Media:** a video file and a still image play in a Media module; audio plays out.
- [ ] **FFGL plugins:** a Resolume FFGL plugin from File > FFGL plugins… runs as a module.

## 4. Screens and projectors

- [ ] **Full Screen** (Ctrl+Shift+D) puts an Output on a second display (projector or TV), with no
      taskbar showing, and it stays there when the main window is clicked. Ctrl+Shift+B blacks
      it out.
- [ ] **Ctrl+Shift+D** turns projector windows and Full Screens off and the same ones back on,
      also pressed with a projector window in front. **Ctrl+Shift+B** pressed there blacks out,
      and again brings the picture back.
- [ ] **Projector windows:** View > Output on a screen opens each Viewport Out on its screen;
      `python tools/list_displays.py` (from a checkout) lists the displays as the app numbers them.
- [ ] **Two displays at different refresh rates** (for example 60 and 50 Hz): with a projector
      window on each, the status shows no extra late frames (#706).
- [ ] Display scaling at 125 % or 150 %: the app and its Viewers are sharp, and projector windows
      fill their screens exactly.

## 5. Controllers

- [ ] **MIDI:** a USB MIDI controller shows up; learn a fader; LEDs and rings follow the app.
- [ ] **rtpMIDI and clock:** MIDI clock or Link from another app moves the tempo.
- [ ] **TouchOSC:** the shipped layout on a tablet controls the app, and the app's changes show on it.
- [ ] **Web controller:** scan the QR code in File > Settings from an iPad, in Safari and in Chrome;
      the layout draws; faders, XY pads and buttons work. Drag the crossfader and lift your finger:
      it stays where you left it, with no jump back and forth. Turn the iPad round and back: the
      layout still fits.
- [ ] **Web controller on a show's iPad** (#686): added to the Home Screen and left alone with
      Auto-Lock on, the screen stays awake. Send it to the background for a minute and back, and
      walk out of Wi-Fi reach and back: the dot turns red, then green within seconds, and the
      faders show the app's values. On the show network, run `tools/controller_latency.py` and
      note its numbers on #681.
- [ ] **Web controller Viewers:** on the iPad, tap **Viewers**: Side A, Side B and Selected move live;
      pick another source in a tile, reload the page: it is kept. Tap a tile for it larger. Turn
      Wi-Fi off and on, and send the page to the background and back: the pictures come back.
- [ ] **Two controllers at once** (a main and a backup tablet): both follow each other's changes.
- [ ] **DMX:** a console's Art-Net or sACN fader, mapped with Learn (#605), drives its control; View > DMX input turns it off.
- [ ] **PTZ** (if you have one): VISCA over IP and NDI PTZ pan, tilt and zoom the camera; small
      joystick moves are smooth.

## 6. Performance on the show laptop

- [ ] The instrument patch at 1080p holds its frame rate, as the status bar shows, for 20 minutes
      with Takes, Autos, Look loads, Group swaps and live edits, with no late frames after warm-up.
      #503 has the detailed measurements for the Zephyrus.
- [ ] A Group swap mid-show (`/lumensynth/<group>/swap`) drops no visible frame.
- [ ] Loading a patch mid-show: note how long the picture hitches (#701).
- [ ] The laptop's fans and temperature stay reasonable over that time; note the power mode
      (plugged in, Turbo or Performance).
- [ ] Sleep and wake: after sleep, the app carries on, Outputs come back, and tablets reconnect.
