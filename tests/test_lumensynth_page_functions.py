"""The page's top-level functions each have a name of their own.

A second `function name(` at the top level of page.html silently replaces the first (function
declarations are hoisted, and the last one wins). Two `ptzRow`s did that: the Group Control one
replaced the PTZ panel's, so any patch with a PTZ box threw in buildInstances and the page came up
black with an empty node graph (the performance instrument, 0.2.29 and 0.2.30).
"""
import collections
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "lumensynth", "page.html")


def test_no_two_top_level_functions_share_a_name():
    with open(PAGE, encoding="utf-8") as f:
        names = re.findall(r"^(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(", f.read(), re.MULTILINE)
    assert names, "found no top-level functions in page.html"
    twice = sorted(n for n, k in collections.Counter(names).items() if k > 1)
    assert not twice, f"page.html declares these top-level functions more than once (the last wins): {twice}"
