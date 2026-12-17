"""Bigger copies of a TouchOSC layout, to find how many nodes a tablet handles smoothly
(docs/touchosc-style.md, rule 7).

    python tools/touchosc_budget_variants.py patches/performance_instrument.tosc out_folder 1 2 4 6

Each variant adds that many hidden copies of the layout's Perform pages: they never show, but carry
the same scripts and receive the same feedback, so the tablet does the work real pages would. It
prints each file's nodes, scripts and OSC messages. Load them in turn on the tablet, with it
connected to a copy of the app playing the patch, and note where opening, switching tabs or
following a fader first lags.
"""
import copy
import os
import sys
import uuid
import xml.etree.ElementTree as ET
import zlib


def prop(n, key):
    for p in n.findall("properties/property"):
        if p.findtext("key") == key:
            return p


def name(n):
    p = prop(n, "name")
    return p.findtext("value") if p is not None else None


def counts(root):
    nodes = list(root.iter("node"))
    scripts = sum(1 for n in nodes if (prop(n, "script") is not None and (prop(n, "script").findtext("value") or "").strip()))
    osc = sum(len(n.findall("messages/osc")) for n in nodes)
    return len(nodes), scripts, osc


def inflate(raw, copies):
    root = ET.fromstring(raw)
    perform = next(n for n in root.find("node").findall("children/node") if name(n) == "perform")
    kids = perform.find("children")
    pages = [n for n in kids.findall("node") if (name(n) or "").startswith("page")]
    for i in range(copies):
        for page in pages:
            c = copy.deepcopy(page)
            prop(c, "name").find("value").text = f"{name(page)}_copy{i + 1}"
            visible = prop(c, "visible")
            if visible is None:                 # TouchOSC shows a page with no visible property
                visible = ET.SubElement(c.find("properties"), "property", type="b")
                ET.SubElement(visible, "key").text = "visible"
                ET.SubElement(visible, "value")
            visible.find("value").text = "0"
            for n in c.iter("node"):            # TouchOSC wants every ID its own
                n.set("ID", str(uuid.uuid4()))
            kids.append(c)
    return root


def main(src, folder, *copies):
    with open(src, "rb") as f:
        raw = zlib.decompress(f.read())
    os.makedirs(folder, exist_ok=True)
    for k in [0, *map(int, copies)]:
        root = inflate(raw, k)
        nodes, scripts, osc = counts(root)
        out = os.path.join(folder, f"v{k}_{nodes}.tosc")
        with open(out, "wb") as f:
            f.write(zlib.compress(b"<?xml version='1.0' encoding='UTF-8'?>" + ET.tostring(root, encoding="utf-8", xml_declaration=False)))
        print(f"{out}: {nodes} nodes, {scripts} scripts, {osc} OSC messages")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
