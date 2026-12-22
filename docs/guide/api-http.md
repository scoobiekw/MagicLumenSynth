# HTTP

This is the interface between the app's window and its engine. It listens on `http://127.0.0.1:8775`, or the next free port, and only
answers the same computer.

**It can change in any release.** For anything that should last, use [OSC](api-osc.md) or [OSCQuery](api-oscquery.md).

## How it works

- Requests and answers are JSON, unless a route says otherwise. Pictures are PNG.
- A `POST` that works answers `{"ok": true}`, often with more. One that doesn't answers `{"ok": false, "error": "…"}` and changes
  nothing.
- `"frame"` in an answer is a frame number. The change is in every frame after it.

This sets a parameter, just as OSC does:

```bash
curl -X POST http://127.0.0.1:8775/api/control -H "Content-Type: application/json" -d '{"address": "/lumensynth/mixer/crossfade", "args": [0.5]}'
```

## Routes

These descriptions are the developers' own notes, taken from the code. A name in brackets, such as `Host.undo`, is where the work is done.

<!-- generated: http -->
