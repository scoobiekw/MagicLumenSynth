# 0012. The Shader manager culls in place: marks by module id in the Shaders folder, deletes to the recycle bin

Status: accepted (2026-12-14). Context: scoobiekw/MagicLumenSynth#267 (Shader manager), #266 (the
Shaders folder's place is a setting). Amends docs/adr/0005.

## Context

Scan and Import can bring thousands of shaders, plugins and MilkDrop presets into the Shaders
folder (docs/adr/0005), and the add menu offers every one. The performer needs to cull them:
hide some, mark favourites, delete others, sort them into folders. Where those choices live
decides whether they survive the folder moving (#266), a file moving between folders, and a copy
of the folder to another computer.

## Decision

- **Hidden** and **Favourite** are kept in one file in the Shaders folder itself,
  `Shaders/library.json`, keyed by **module id**, not by path and not in the settings folder.
  The culling then goes with the folder when #266 moves it or it is copied to another computer.
  Moving a file between folders keeps its marks. Hiding a name hides every file that has that id.
  A mark for an id no file has is kept, so it applies again when the file comes back.
- Hiding moves nothing: no `Hidden` folder, so the folder tree stays only the add menu's
  submenus.
- **Delete** sends the file to the operating system's recycle bin (`send2trash`), not to a
  "culled" folder the host would ignore. Undo is the OS's Restore, and nothing grows unseen in
  the Shaders folder. A shader's companions go with it: an ISF shader's `.vs` and IMPORTED
  images, the folder named after it. Delete is refused for a plugin that is loaded or used by
  the running patch (Windows can't delete a loaded DLL), and for anything outside the Shaders
  folder (folders added in File > FFGL plugins, #263, can only be hidden).
- Shaders are **not renamed** in the manager: an ISF, Shadertoy or MilkDrop module's id comes
  from its name, so a rename would cut it off from the patches, Groups and Presets that use it.
  Moving between folders is allowed, within its kind's folder. A plugin's entry in the FFGL
  cache (keyed by path) moves with it, so a plugin marked bad stays bad.

## Considered options

- Marks in the settings folder (by id): they would stay behind when the Shaders folder moves.
- Hiding by moving files into a `Hidden` folder: a file move for a reversible choice, and the
  folder tree would hold state as well as the menu's shape.
- A `Culled` folder with Restore in the app: cross-platform without a new package, but it keeps
  the disk space and needs its own emptying.

## Consequences

- A patch carries the text of each ISF, Shadertoy and MilkDrop shader it uses, so deleting one
  never breaks a patch. A plugin is kept by id only: a patch using a deleted plugin opens with a
  placeholder, and the delete warning says so.
- `send2trash` is a new bundled package: its section in THIRD_PARTY_NOTICES.md.
