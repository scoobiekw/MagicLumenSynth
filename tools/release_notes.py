"""Draft a release's notes from the pull requests merged since the last release (#232).

    python tools/release_notes.py                 # print the draft
    python tools/release_notes.py --out notes.md  # write it (refuses to overwrite)
    release.ps1 -DraftNotes [-Notes notes.md]     # the same, from the release script

The pull requests are the first-parent merge commits ("Merge pull request #N from ...") between the
highest `magiclumensynth-v*` tag, by version, and origin/main. Each gets its number, title, linked
issues and the first bullets of its "What" section (or its first paragraph), under the headings the
release notes use. The draft only gathers: the writer still turns it into user-facing notes, in the
app's own words (GLOSSARY.md). The macOS line is left out, since `release.ps1 -MacOS` adds it.
"""
import argparse
import json
import os
import re
import subprocess
import sys

TAG_PREFIX = "magiclumensynth-v"
MERGE_SUBJECT = re.compile(r"^Merge pull request #(\d+) from \S+")
TAG_VERSION = re.compile(rf"^{re.escape(TAG_PREFIX)}(\d+(?:\.\d+)*)(?:-rc\.(\d+))?$")
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*$")
BULLET = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+")
CLOSES = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+(?:scoobiekw/MagicLumenSynth)?#(\d+)", re.I)
SUMMARY_SECTIONS = ("what", "what it does", "what changes", "changes", "summary")
NOT_CHECKED_SECTIONS = ("not checked", "not checked yet", "not tested")
GOOD_TO_KNOW_SECTIONS = ("limits to know", "good to know", "known limits")
INTERNAL_PREFIXES = ("ci", "release", "docs", "tests", "tools", "build", "build_lumensynth", "chore", "readme",
                     "claude", "agents")
SUMMARY_BULLETS = 4
SECTION_BULLETS = 6


def version_key(tag):
    """Sort key for a release tag, or None for a tag that isn't one: 0.2.10 > 0.2.9, rc before final."""
    m = TAG_VERSION.match(tag)
    if not m:
        return None
    numbers = tuple(int(n) for n in m.group(1).split("."))
    return numbers, (0, int(m.group(2))) if m.group(2) else (1, 0)


def last_tag(tags):
    """The highest release tag by version (not by text), or None."""
    releases = [t for t in tags if version_key(t)]
    return max(releases, key=version_key) if releases else None


def pr_numbers(subjects):
    """PR numbers from merge-commit subjects, oldest first (git log lists newest first)."""
    numbers = [int(m.group(1)) for m in map(MERGE_SUBJECT.match, subjects) if m]
    return numbers[::-1]


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          encoding="utf-8").stdout


def merged_prs(cwd=None, head="origin/main"):
    """(last tag, PR numbers merged on head's first-parent line since it, oldest first)."""
    tag = last_tag(git("tag", "--list", f"{TAG_PREFIX}*", cwd=cwd).split())
    span = f"{tag}..{head}" if tag else head
    subjects = git("log", "--first-parent", "--merges", "--format=%s", span, cwd=cwd).splitlines()
    return tag, pr_numbers(subjects)


def sections(body):
    """{lower-case heading: its lines}, with the text before the first heading under ''."""
    out, name = {"": []}, ""
    for line in (body or "").replace("\r\n", "\n").split("\n"):
        m = HEADING.match(line)
        if m:
            name = re.sub(r"\s*\(.*\)$", "", m.group(1)).strip().lower()
            out.setdefault(name, [])
        else:
            out[name].append(line)
    return out


def bullets(lines, limit):
    """The section's first top-level bullets, as single lines."""
    found = []
    for line in lines:
        if BULLET.match(line) and not line.startswith((" ", "\t")):
            found.append(BULLET.sub("", line).strip())
            if len(found) == limit:
                break
    return found


def first_paragraph(lines):
    """The first paragraph that isn't only a "Closes #N" line."""
    para = []
    for line in lines + [""]:
        if line.strip():
            para.append(line.strip())
        elif para:
            text = " ".join(para)
            if not re.fullmatch(r"(?:Closes|Fixes|Part of)\b[^.]*\.?", text, re.I):
                return text
            para = []
    return ""


def pick(found, names):
    for name in names:
        if name in found:
            return found[name]
    return None


def summary(body):
    found = sections(body)
    what = pick(found, SUMMARY_SECTIONS)
    if what is not None:
        lines = bullets(what, SUMMARY_BULLETS)
        if lines:
            return lines
        para = first_paragraph(what)
        if para:
            return [para]
    para = first_paragraph(found[""])
    return [para] if para else []


def linked_issues(pr):
    numbers = [i["number"] for i in pr.get("closingIssuesReferences") or []]
    numbers += [int(n) for n in CLOSES.findall(pr.get("body") or "")]
    return sorted(set(numbers))


def heading_for(pr):
    """Where a PR's entry goes: What's new, Fixed or Internal (a guess the writer corrects)."""
    title = pr["title"]
    labels = {label["name"].lower() for label in pr.get("labels") or []}
    prefix = title.split(":", 1)[0].strip().lower() if ":" in title else ""
    prefix = re.split(r"[\s./\\]", prefix)[0]   # "release.ps1", "tools/x.py" and "CI checks" count
    if prefix in INTERNAL_PREFIXES or labels & {"ci", "documentation", "release"}:
        return "Internal"
    if "bug" in labels or re.match(r"(?i)fix", title) or re.search(r"(?i)\bfix(es|ed)?\b", title):
        return "Fixed"
    return "What's new"


def entry(pr):
    issues = [n for n in linked_issues(pr) if f"#{n}" not in re.findall(r"#\d+", pr["title"])]
    link = f" (issue {', '.join(f'#{n}' for n in issues)})" if issues else ""
    lines = [f"- **#{pr['number']} {pr['title']}**{link}"]
    lines += [f"  - {line}" for line in summary(pr.get("body"))]
    return lines


def draft(prs, tag=None):
    """The draft's Markdown, from gh's PR records in merge order."""
    groups = {"What's new": [], "Fixed": [], "Internal": []}
    good, unchecked = [], []
    for pr in prs:
        groups[heading_for(pr)] += entry(pr)
        found = sections(pr.get("body"))
        for names, into in ((GOOD_TO_KNOW_SECTIONS, good), (NOT_CHECKED_SECTIONS, unchecked)):
            lines = pick(found, names)
            if lines:
                into += [f"- #{pr['number']}: {b}" for b in bullets(lines, SECTION_BULLETS)]
    since = f"since {tag}" if tag else "so far"
    out = [f"<!-- Draft from the {len(prs)} pull requests merged {since}. Rewrite it for users, in the",
           "     app's own words (GLOSSARY.md), and delete what they don't need. release.ps1 -MacOS adds",
           "     the macOS line. -->", "",
           "One-line summary of this build. It is still an early preview, published as a prerelease.", ""]
    for name, lines in (("What's new", groups["What's new"]), ("Fixed", groups["Fixed"]),
                        ("Good to know", ["- Patches saved by earlier versions still open."] + good),
                        ("Not checked yet", unchecked or ["- (nothing listed in the pull requests)"])):
        out += [f"## {name}", "", *(lines or ["- (none)"]), ""]
    if groups["Internal"]:
        out += ["<!-- Behind the scenes (CI, tools, docs): usually left out of the notes.", "",
                *groups["Internal"], "-->", ""]
    return "\n".join(out)


def pr_record(number, cwd=None):
    fields = "number,title,body,labels,closingIssuesReferences,url"
    done = subprocess.run(["gh", "pr", "view", str(number), "--json", fields], cwd=cwd, check=True,
                          capture_output=True, text=True, encoding="utf-8")
    return json.loads(done.stdout)


def main(argv=None):
    try:
        run(argv)
    except subprocess.CalledProcessError as e:
        sys.exit(f"{' '.join(e.cmd)} failed:\n{(e.stderr or '').strip()}")


def run(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", help="write the draft here (refuses to overwrite a file)")
    parser.add_argument("--head", default="origin/main", help="the end of the range (default origin/main)")
    parser.add_argument("--no-fetch", action="store_true", help="don't fetch origin first")
    args = parser.parse_args(argv)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if args.out and os.path.exists(args.out):
        sys.exit(f"{args.out} already exists: pick another name or delete it first.")
    if not args.no_fetch:
        git("fetch", "-q", "--tags", "origin", cwd=root)
    tag, numbers = merged_prs(cwd=root, head=args.head)
    print(f"{len(numbers)} pull requests merged since {tag or 'the start'}: "
          + ", ".join(f"#{n}" for n in numbers), file=sys.stderr)
    text = draft([pr_record(n, cwd=root) for n in numbers], tag)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"Wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
