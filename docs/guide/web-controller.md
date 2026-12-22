# Web controller

A tablet or phone can play the patch from its browser. There is no app to buy. It shows the same controls as the
[TouchOSC layout](controllers.md#touchosc), and you can use both at once.

## Connect a tablet

1. Put the computer and the tablet on the same network.
2. Turn on **Serve** in **File > Settings > Web controller**.
3. Scan the QR code there with the tablet's camera.

Up to four pages can be open at once.

If the settings say another program has the port, [give the web controller another one](settings.md#the-web-controller-or-oscquery-isnt-served).

The link has the port in it, which is 9110 unless you change it. Until version 0.3.22 it was 9013, so
[a link saved before then needs scanning again](settings.md#a-tablets-link-stopped-working-after-an-update).

The link has a pairing code in it, and a page without the code is refused. **New code** makes another, which closes the
old link everywhere. Anyone with the link can play your patch, so don't show the QR code on a big screen.

## What is on the page

The page has your Perform view, the Groups' Controls, routers, the crossfader and Tap. Each PTZ camera has a joystick, a zoom
rocker and its presets. The dot at the top right is green while it is connected, and red when it isn't.

To choose what appears, change the [Perform view](performing.md#the-perform-view) and the
[Groups' Controls](user-guide.md#groups) in the app.

## Viewers on the tablet

Press **Viewers** at the top right to see live pictures. **3 × 1** shows three side by side, and **1 large** shows one.
Each picture's menu picks what it shows. Tap a picture for a larger one.

Three pictures at the usual 8 frames a second use about 2.3 Mbit/s of Wi-Fi. Nothing is sent while the strip is closed.

## On an iPad, for a show

- **Full screen.** In Safari, choose **Share > Add to Home Screen**, then open it from its icon.
- **Keep the screen on.** The page does this by itself from your first touch. Before iPadOS 18.4 it can't when opened from the
  Home Screen, so set **Settings > Display & Brightness > Auto-Lock** to **Never**.
- **Stop stray gestures.** Turn on **Settings > Accessibility > Guided Access**. Open the controller, triple-click the top
  button and tap **Start**.
- **Use your own Wi-Fi.** A small access point for the computer and tablets is better than the venue's network. After a drop, the
  page reconnects by itself and takes the app's current values.
- **Check the delay.** **File > Settings > Web controller** shows each tablet's round trip, and the time from a touch to the
  Output.

After you update the app, reload the page on each tablet.
