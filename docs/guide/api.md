# API reference

There are three ways to talk to a running app, and a command line to start it.

| Interface | Use it to | Where |
|---|---|---|
| [OSC](api-osc.md) | Set parameters, fire Triggers, edit the patch, follow values | UDP 9010 in, 9011 out |
| [OSCQuery](api-oscquery.md) | Discover every parameter with its type and range, and stream values | TCP 9109, read only |
| [HTTP](api-http.md) | What the app's own window uses: state, patches, pictures | TCP 8775, this computer only |
| [Command line](api-command-line.md) | Start it without a window, render a frame, change ports | |

[The module reference](api-modules.md) lists every module's ports and parameters.

## Which one to use

**Use OSC and OSCQuery.** They are made for other software and work across a network. Old addresses keep working in new versions.

The HTTP interface is the app's own, between its window and its engine. It answers only on the same computer, and it can change
in any release. It is documented for people working on the app, and for local tools that can keep up with it.

## These pages come from the code

The lists of addresses, routes, options, modules and parameters are generated when the docs are built. The project's tests check
them against the code that answers. They are for the version named at the foot of each page.
