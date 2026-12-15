# 0005. Shaders and plugins live in the settings folder's Shaders

Status: accepted (2026-12-11). Context: the ISF/Shadertoy host (#172, PR #177) and the FFGL host
(#175, PR #179).

## Context

The add-module menu offered FFGL plugins under their own heading and ISF and Shadertoy shaders
mixed in with the host's own modules (Sources, Process...). They were found in several places:
the settings folder's `Shaders` and `FFGL Plugins`, the standard ISF folders
(`%ProgramData%\ISF`; `/Library/Graphics/ISF` on macOS), Resolume's Extra Effects folders, and
plugin files picked by hand from anywhere. Nothing a user could organise showed in the menu, and
what was offered changed with what other apps installed.

## Decision

- One folder per kind, under the settings folder: `Shaders/ISF`, `Shaders/Shadertoy` and
  `Shaders/FFGL` (`shader_folders.py`). (Amended by scoobiekw/MagicLumenSynth#266: where the
  Shaders folder is is a setting, **Shaders folder** in **File > Settings**, kept in the settings
  folder's `folders.json`; the settings folder's `Shaders` is only its default, so nothing moves
  for a performer who leaves it. The kinds' folders stay under it. Changing it offers to move
  what the old one's kinds' folders hold into the new one's, or to leave it there and start with
  what the new one holds, then looks for shaders there; what the FFGL cache knows of a moved
  plugin goes with it. Loose files are sorted into the kinds' folders only in the default one:
  a folder set elsewhere is the performer's to keep as they like.) A later kind (NestDrop) gets `Shaders/NestDrop` when it
  exists; until then the menu shows it greyed out. (Superseded for that kind by docs/adr/0006:
  NestDrop's presets are MilkDrop presets, in `Shaders/MilkDrop`.)
- The add menu's **Shaders** heading has a submenu per kind, and each subfolder of a kind's
  folder is a nested submenu. A folder named after the one shader or plugin it holds (as
  **File > Add shader** keeps an ISF shader with its images, and as plugins often come) is that
  shader, not a submenu.
- The host reads only these folders. It no longer reads the standard ISF folders, Resolume's
  Extra Effects, or picked files where they are. (Amended by scoobiekw/MagicLumenSynth#263: a
  folder of FFGL plugins the performer adds in **File > FFGL plugins** is scanned where it is too,
  kept in the settings folder's `folders.json` until removed; its plugins are not copied in.)
- On the first start with this layout the host moves its own old folders in: `Shaders/*.fs` (and
  their folders) to `Shaders/ISF`, `Shaders/*.json` to `Shaders/Shadertoy`, `FFGL Plugins` to
  `Shaders/FFGL` (keeping what the FFGL cache knows of each file, so a plugin marked bad stays
  bad). Plugin files once picked by hand are copied into `Shaders/FFGL`.
- The other places are offered, not read: **File > Import shaders** scans the standard ISF
  folders, Resolume's Extra Effects and the Downloads folder (three folders deep), and any folder
  the performer adds there (read as Downloads is: scoobiekw/MagicLumenSynth#263), lists what each
  holds and how much is new, and copies the ones ticked into a subfolder of the kind's folder
  named after the place (`Shaders/FFGL/Resolume Arena`, `Shaders/ISF/Downloads`). A folder made
  for shaders is copied whole; from Downloads only the files that are shaders or plugins (an ISF
  header, a Shadertoy export, a DLL exporting `plugMain`, found without loading it) are copied,
  each ISF shader with its `.vs` and images. Zips in Downloads are looked into too, after a
  reality check (at most 100 MB, 2000 files and 512 MB unpacked, no file packed more than 200 to
  1, nothing encrypted or with a path leading out of it); what one holds is copied into a folder
  named after it. Nothing is moved where it was found, and a file
  already in is left as it is. Adding a plugin by its path copies it into `Shaders/FFGL`.
- Files dropped loose into `Shaders` are sorted into the kinds' folders at the next start, as the
  old layout was.

## Consequences

- Module ids don't change (`isf_<name>`, `shadertoy_<name>`, `ffgl_<unique id>`), so patches
  saved before open unchanged, and a patch names its shaders by module id, never by path, so it
  finds them after the Shaders folder moves; a shader carried by a patch, not on disk, is offered at the top
  of its kind's submenu.
- A plugin copied alone may miss a file it loads from beside it; copying its folder in keeps them
  together.
- Two shaders of one name in different folders are still one module id: the first found wins.
- Culling what the folder holds (hiding, favourites, deleting, moving between folders) is the
  Shader manager's: docs/adr/0012. Its marks are kept in the Shaders folder by module id.
