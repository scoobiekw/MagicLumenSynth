# OSC

Send OSC over UDP to port **9010**. Feedback comes back on port **9011**. Both can be changed in
**File > Settings > Connections**.

## A first message

With the Starter rig open, this fades the Mixer to the middle:

```text
/lumensynth/mixer/crossfade 0.5
```

This Python sends it with no extra packages:

```python
import socket
import struct

def osc(address, *numbers):
    """An OSC message with float arguments."""
    def text(s):
        raw = s.encode() + b"\0"
        return raw + b"\0" * (-len(raw) % 4)
    return text(address) + text("," + "f" * len(numbers)) + struct.pack(f">{len(numbers)}f", *numbers)

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.sendto(osc("/lumensynth/mixer/crossfade", 0.5), ("127.0.0.1", 9010))
```

## How addresses work

- `<instance>` is a box's **id**, such as `mixer` or `pattern1`. It isn't the name shown on the box. Right-click a parameter and
  choose **Copy OSC address** to see it.
- A Group's id works the same way, with its Controls in place of parameters.
- Upper and lower case are the same.
- A value outside the range goes to the nearest end. A hue goes round instead: 370° is 10°. An unknown address changes nothing, and **View > OSC monitor** says so.
- A choice takes its name or its number, counting from 0. A toggle takes 1 or 0, and flips with no argument.
- A Trigger fires with any argument or none.

## Addresses from 0.3 and earlier

Version 0.4 spells every address the American way:

| 0.3 and earlier | 0.4 |
|---|---|
| `centre_x`, `centre_y` (Kaleidoscope, Twirl) | `center_x`, `center_y` |
| `colour_mode` (Edges) | `color_mode` |
| `colour_a` to `colour_d`, `line_colour` (Color map) | `color_a` to `color_d`, `line_color` |
| `key_colour` (Key) | `key_color` |
| `analyser_angle` (Polarizer) | `analyzer_angle` |
| `/lumensynth/saved_colour/<1-8>` | `/lumensynth/saved_color/<1-8>` |

The choices `colour`, `centre`, `ease_centre` and `grey` are now `color`, `center`, `ease_center` and `gray`.

- The app always takes messages to the old addresses, and the old choice names. Patches saved in 0.3 open as before.
- What the app sends uses the new addresses, so a fader set up for an old one still moves the app but no longer follows it.
  To have it follow again, tick **Use 0.3 and earlier OSC addresses** in **File > Settings > Connections**. OSC feedback,
  OSCQuery and the TouchOSC layouts the app serves and exports then all use the old addresses.
- The app's own labels and its web controller keep the 0.4 spelling either way.
- A patch saved in 0.4 and opened in 0.3 loses the settings of the parameters above.
- A box keeps the id your patch gives it, so one you called `colour` stays at `/lumensynth/colour`. A few bundled patches'
  boxes were renamed, and answer to their old ids too.

## Smooth moves and automation

A value glides to where you send it. For a timeline that already draws its own curve, add `/now` to the address: the value is
there on the next frame. `/norm` takes 0 to 1 over the parameter's range, which suits a fader.

## Feedback

The app sends values back to the last 8 devices that sent it OSC. A device gets every value the first time, and then what
changes. Send `/lumensynth/sync` to get them all again.

## Addresses

<!-- generated: osc -->
