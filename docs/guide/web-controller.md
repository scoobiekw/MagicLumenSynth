# Web controller

A tablet or phone can play the patch from its browser. There is no app to buy. It shows the same controls as the
[TouchOSC layout](controllers.md#touchosc), and you can use both at once.

## Connect a tablet

1. Put the computer and the tablet on the same network.
2. Turn on **Serve** in **File > Settings > Web controller**.
3. Scan the QR code there with the tablet's camera.

On Windows, the QR code is for the computer's Ethernet connection when it has one, and otherwise for its Wi-Fi. The links for
its other networks are listed under it: if the tablet can't open the page, click the link of the network the tablet is on, and
scan the QR code again.

Up to four pages can be open at once.

If the settings say another program has the port, [give the web controller another one](settings.md#the-web-controller-or-oscquery-isnt-served).

The link has the port in it, which is 9110 unless you change it. Until version 0.3.22 it was 9013, so
[a link saved before then needs scanning again](settings.md#a-tablets-link-stopped-working-after-an-update).

The link has a pairing code in it, and a page without the code is refused. **New code** makes another, which closes the
old link everywhere. Anyone with the link can play your patch, so don't show the QR code on a big screen.

## What is on the page

The page has your Perform view, the Groups' Controls, routers, the crossfader and Tap. Each PTZ camera has a joystick, a
rocker for its zoom and one for its focus (each press of **+** or **−** is one small step), and its presets. The dot at the top right is green while it is connected, and red when it isn't.

A fader's handle follows your finger. To reach exactly 0 or 1, touch anywhere within half a handle's length of that end.

On Perform, the button in the middle of the top bar names the source the picked bus has on Program. Tap it and that
source's controls pop out over Perform, with the level faders and crossfader still in reach; tap it again, another bus, **Perform** or a
menu to close them. It shows the controls only, so pick sources on the Inputs page. Pick something on Preview and it follows
that instead, marked **(Preview)**, until you pick another bus or Program changes. A bus with no such source has no button.

To choose what appears, change the [Perform view](performing.md#the-perform-view) and the
[Groups' Controls](user-guide.md#groups) in the app.

To move the controls, or add others, use the [Layout Editor](#the-layout-editor).

## Play it on this computer

**Window > Controller** opens the same page in a window on the computer the app runs on, to play with the mouse or a touch
screen. It works whether or not the web controller is on, and doesn't count as one of the four pages.

You can't change the layout in it, whatever **Allow editing** says. It can stay open beside the Layout Editor, and shows
each edit as you make it. If the app runs in a browser instead of its own window, the controller opens as a tab.

## The Layout Editor

![The Layout Editor: the controller's Perform page on the left, with a box round each control, and on the right the Library, open at Side A, S1 color, listing only its faders](images/layout-editor.webp)

The app lays out the controls for you. The Layout Editor changes that layout. The web controller and TouchOSC both show
the result, and it is saved with the patch.

Open it with **Window > Layout editor**. It works whether or not the web controller is on. To edit in a browser on
another computer, turn on **Allow editing** in **File > Settings > Web controller** and click **Edit layout** there. Editing
needs a mouse or a trackpad: a tablet or a phone only plays the layout.

The editor is for setting up, not for the show. One page edits at a time. You can't edit while an Output is shown on a
display or received over NDI or OMT: when one starts, editing stops at once, and **Edit layout** comes back after it ends.
**Allow editing** switches itself off after 30 minutes with no edit, and is off each time the app starts.

| To | Do this |
|---|---|
| Move a control | Drag it. The arrow keys nudge it |
| Resize it | Select it, then drag a corner |
| Turn a fader or a row of buttons | **Turn** |
| Make a fader a wheel, or a row of buttons a grid or a dropdown | **Kind…** |
| Change what it plays, its name or its color | **Edit…** |
| Change one tab and leave the others | Press **All tabs**, so it says **This tab** |
| Go to another page or tab | **Play**, tap the page or tab, then **Arrange** |
| Take back a step | **Undo** |

**Choices.** A choice of three or fewer shows as buttons. A choice of four or more shows as a dropdown: one button that
opens its choices over the page. **Kind…** changes either one. A layout you have edited keeps the kind it has.
Over a mirror's dropdown, **Mirror** is its Bypass button: press it to turn the mirror off, and again to bring the fold back.

**Colors.** A color shows as a button in the color it is now. Tap it to open its picker over the page, and tap anywhere else to
close it. Under the pad are the patch's eight saved colors: tap one to use it, or hold one to store the color shown in its place.

**Add controls from the Library.** Press **Library**. It lists every control in the patch by where it is: open a Group, then a
module. The buttons at the top show one type, such as **Faders**. The search looks in the place you have open. **Not on a page
yet** shows what you haven't used. Drag a control onto the page, or tap it to put it in the middle. You can drag a whole
Group or module too. A tick means the control is on a page already: tap the tick to go to it.

**Make your own pages.** **Pages…** makes a new page or tab, copies a page, and changes a page's name, color and place in the
menus.

**Add a control to the Source panel.** A control of one source shows only while that source is chosen, so two sources'
controls can stand in the same place: Pattern One's pattern menu and Pattern Two's, say.

**Start from blank.** **Pages… > Start from blank** hides every page and gives you one empty page to fill from the Library. It
takes Perform's place at the top left. The hidden pages are listed at the bottom of **Pages…**: tap one to show it again. What
you add to the patch later doesn't appear on a page by itself; find it in the Library under **Not on a page yet**.

**Clear or hide one page.** **Pages… > Clear page** takes everything off the page. When the bar says **This tab**, the
choice is **Clear tab** and empties only that tab.
**Hide page** leaves the page out of the menus and keeps what is on it. **Undo** takes back any of these in one step.

**Go back to the app's layout.** Once you edit a page, the app stops changing it when the patch changes. **Regenerate…** makes the
page, or one tab, the way the app lays it out now, and throws your changes to it away. **Undo** brings them back.

## Viewers on the tablet

Press **Viewers** at the top right to see live pictures. **3 × 1** shows three side by side, and **1 large** shows one.
Each picture's menu picks what it shows. Tap a picture for a larger one.

If **3 × 1** covers a control you need, drag it by its top bar. Each tablet remembers where you put it. Double-tap the bar to
put it back.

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
