# Shaders and plugins

You can add effects made for other apps. They become modules like any other, with parameters you can play, learn and save.

| Kind | Files | Notes |
|---|---|---|
| **ISF** shaders | `.fs` | From the [ISF library](https://editor.isf.video/shaders), VDMX or Resolume |
| **Shadertoy** shaders | A JSON export, or pasted code | |
| **MilkDrop** presets | `.milk` | As NestDrop and Winamp play them. They move with the sound from the audio input |
| **FFGL** plugins | 64-bit DLLs | Windows only |

## Add some

- **File > Scan and Import…** looks in the usual places (ISF folders, Resolume's extra effects, NestDrop, Downloads) and
  copies in what you choose.
- **File > Add shader…** adds one file, with the images it uses.
- **File > Paste Shadertoy shader…** takes code tab by tab.
- **File > FFGL plugins…** adds a plugin, or a folder of them.

They then appear in the node graph's add menu, under **Shaders**.

Some Shadertoy shaders expect a square texture, and would squash your picture to one side and smear its edge. The app
finds those as it loads them and fits the picture to the whole canvas. Their code stays as it was.

A patch carries the text of its shaders and MilkDrop presets, so it opens on another computer. It doesn't carry FFGL plugins:
install those on the other computer too. Until then, a placeholder passes the picture through.

The app shows a shader's credit but never checks its licence. Whether you may use it is up to you.

## Keep them in order

**File > Shader manager…** lists them all, with a thumbnail for each. You can:

- search by name, credit or category;
- **Hide** the ones you never use, or mark **Favourites** to list first;
- sort them into folders, which become submenus;
- see which patches use one before you **Delete** it (it goes to the recycle bin);
- open **Broken** to see what doesn't load, and why.

## Write your own

An ISF shader is the quickest way to try an idea. To make a full module that works with fields, see
[Writing a module](../writing-a-module.md).
