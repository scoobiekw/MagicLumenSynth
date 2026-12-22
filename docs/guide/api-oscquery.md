# OSCQuery

OSCQuery lets a program find every parameter by itself. The app serves its parameter tree over HTTP on TCP port **9109**, on every
network. It is listed on the network as `_oscjson._tcp`.

Until version 0.3.22 the port was 9012. A client that was given 9012 by hand needs the new port. One that finds the app on the
network by itself, such as Chataigne's OSCQuery module, follows it.

It is read only. Set values with [OSC](api-osc.md), on port 9010.

## Requests

| Request | Returns |
|---|---|
| `GET /` | The whole tree |
| `GET /<path>` | The node at an OSC address, such as `/lumensynth/mixer/crossfade` |
| `GET /<path>?VALUE` | One attribute of it, such as `{"VALUE": [0.5]}` |
| `GET /?HOST_INFO` | The app's name, its OSC port and what it supports |

Try it in a browser on the same computer: `http://127.0.0.1:9109/lumensynth`. If nothing answers,
[another program may have the port](settings.md#the-web-controller-or-oscquery-isnt-served).

## A parameter's node

| Attribute | Meaning |
|---|---|
| `FULL_PATH` | Its OSC address |
| `TYPE` | `f` a number, `i` a whole number, `s` a choice, colour or text, `T` a toggle, `I` a Trigger |
| `VALUE` | Its value now |
| `RANGE` | `MIN` and `MAX`, or `VALS` for a choice |
| `ACCESS` | 3: read and write. 2: write only |
| `UNIT` | Its unit |
| `DESCRIPTION` | Its tip |
| `CLIPMODE` | `both`: values outside the range go to its ends |

Some actions are write-only nodes too: an instance's `preset/recall`, `copy_to` and `swap_with`, and a Group's `swap`. Their
`VALS` are the names you can send.

Glide times are under each instance's `glide` container, in seconds.

## Live values

Open a WebSocket on the same address, and send:

```json
{"COMMAND": "LISTEN", "DATA": "/lumensynth/mixer/crossfade"}
```

The app sends the value now, and again when it changes, as binary OSC messages: at most 30 a second. Give a container's path to
follow everything in it. `IGNORE` stops.

When the patch changes, the app sends a text message: `PATH_ADDED`, `PATH_REMOVED`, `PATH_RENAMED` or `PATH_CHANGED`.
