"""Which open pull requests merge cleanly with main and with each other, and in what order to merge them.

    python tools/merge_order.py                     # the open PRs into main, read with gh
    python tools/merge_order.py --pr 226 --pr 227   # just these
    python tools/merge_order.py --branch a=feat/a --branch b=origin/feat/b   # refs, no gh
    python tools/merge_order.py --base-rev main --branch ...   # onto a local commit, no fetch
    python tools/merge_order.py --json              # the same report, for a script

For each PR it trial-merges the head into the base (origin/main, fetched first) with
`git merge-tree --write-tree`, which touches no working tree or index, and names the files that
conflict. For each pair that both merge cleanly it builds a real trial merge commit
(`git commit-tree -p <base> -p <head>` on the merged tree) and merges the other head onto that:
merge-tree takes commits, and handing it a tree instead gives wrong answers without an error.

The suggested order merges, one at a time, the PR that is clean on top of everything merged so far
and conflicts with the fewest of the PRs still waiting (then: shares the fewest files with them).
Those left over need their conflicts fixed; they're listed fewest conflicting files first, each
against everything merged before it, so each is fixed once rather than once per merge.

Nothing is merged or pushed: the trial commits are dangling objects that `git gc` removes. Needs
git 2.38 or newer. Run from Python it needs no MSYS_NO_PATHCONV: it never passes `rev:path`.
"""
import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from dataclasses import field

# commit-tree needs an identity; a CI runner or fresh clone may have none
IDENTITY = {"GIT_AUTHOR_NAME": "merge_order", "GIT_AUTHOR_EMAIL": "merge_order@localhost",
            "GIT_COMMITTER_NAME": "merge_order", "GIT_COMMITTER_EMAIL": "merge_order@localhost"}


@dataclass
class Head:
    """One PR (or branch) to merge: `name` as reported (#226), `rev` a commit."""
    name: str
    rev: str
    title: str = ""
    files: set = field(default_factory=set)       # changed since its merge base with the base


@dataclass
class Merge:
    clean: bool
    tree: str
    conflicts: list                                # file paths, sorted


class Git:
    def __init__(self, repo="."):
        self.repo = repo

    def run(self, *args, ok=(0,)):
        p = subprocess.run(["git", "-C", self.repo, *args], capture_output=True,
                           encoding="utf-8", errors="replace", env={**os.environ, **IDENTITY})
        if p.returncode not in ok:
            raise RuntimeError(f"git {' '.join(args)} failed ({p.returncode}): {p.stderr.strip()}")
        return p

    def commit(self, rev):
        p = self.run("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", ok=(0, 1))
        if p.returncode:
            raise RuntimeError(f"no commit {rev} here (a PR pushed since it was listed? run again)")
        return p.stdout.strip()

    def can_write_tree(self):
        """merge-tree --write-tree came in git 2.38."""
        p = self.run("merge-tree", "-h", ok=(0, 129))
        return "--write-tree" in p.stdout + p.stderr

    def merge(self, ours, theirs):
        """Trial-merge two commits; the merged tree (with conflict markers if not clean)."""
        p = self.run("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z",
                     ours, theirs, ok=(0, 1))
        tree, *paths = [s for s in p.stdout.split("\0") if s]
        return Merge(p.returncode == 0, tree, sorted(set(paths)))

    def merge_commit(self, ours, theirs, tree):
        """A real commit for a clean trial merge, for merging the next head onto."""
        return self.run("commit-tree", tree, "-p", ours, "-p", theirs,
                        "-m", f"merge_order trial: {theirs} into {ours}").stdout.strip()

    def changed(self, base, rev):
        out = self.run("diff", "--name-only", "-z", f"{base}...{rev}").stdout
        return {s for s in out.split("\0") if s}


def analyse(git, base, heads):
    """The report: each head against the base, each clean pair, and an order. `heads` in the
    order to break ties (PR number)."""
    base = git.commit(base)
    for h in heads:
        h.rev = git.commit(h.rev)
        h.files = git.changed(base, h.rev)
    names = [h.name for h in heads]

    alone = {h.name: git.merge(base, h.rev) for h in heads}
    clean = [h for h in heads if alone[h.name].clean]

    pairs = {}                                     # (a, b) in heads' order -> conflicting files
    for i, a in enumerate(clean):
        on_a = git.merge_commit(base, a.rev, alone[a.name].tree)
        for b in clean[i + 1:]:
            pairs[(a.name, b.name)] = git.merge(on_a, b.rev).conflicts

    return {
        "base": base,
        "heads": [{"name": h.name, "rev": h.rev, "title": h.title, "files": sorted(h.files),
                   "clean": alone[h.name].clean, "conflicts": alone[h.name].conflicts}
                  for h in heads],
        "pairs": [{"a": a, "b": b, "clean": not c, "conflicts": c}
                  for (a, b), c in sorted(pairs.items(),
                                          key=lambda kv: (names.index(kv[0][0]),
                                                          names.index(kv[0][1])))],
        **order(git, base, heads),
    }


def order(git, base, heads):
    """Merge greedily onto a running trial commit; then those that need conflicts fixed."""
    tip, merged, waiting = base, [], list(heads)
    while True:
        onto = {h.name: git.merge(tip, h.rev) for h in waiting}
        ready = [h for h in waiting if onto[h.name].clean]
        if not ready:
            break

        def cost(h):
            others = [o for o in ready if o is not h]
            if others:
                on_h = git.merge_commit(tip, h.rev, onto[h.name].tree)
                clashes = sum(not git.merge(on_h, o.rev).clean for o in others)
            else:
                clashes = 0
            shared = sum(bool(h.files & o.files) for o in waiting if o is not h)
            return clashes, shared, heads.index(h)

        pick = min(ready, key=cost)
        tip = git.merge_commit(tip, pick.rev, onto[pick.name].tree)
        merged.append(pick.name)
        waiting.remove(pick)

    fix = sorted(waiting, key=lambda h: (len(onto[h.name].conflicts), heads.index(h)))
    return {"order": merged,
            "fix": [{"name": h.name, "conflicts": onto[h.name].conflicts} for h in fix]}


def report(r):
    """The report as text for a person."""
    heads = {h["name"]: h for h in r["heads"]}
    width = max([len(n) for n in heads] + [4])
    out = [f"Base {r['base'][:9]}", ""]
    if not heads:
        return "\n".join(out + ["No open pull requests."])

    out.append("Against the base")
    for h in r["heads"]:
        state = "clean" if h["clean"] else "CONFLICTS: " + ", ".join(h["conflicts"])
        out.append(f"  {h['name']:<{width}}  {state}" + (f"   ({h['title']})" if h["title"] else ""))

    clean = [h["name"] for h in r["heads"] if h["clean"]]
    if len(clean) > 1:
        verdict = {}
        for p in r["pairs"]:
            verdict[(p["a"], p["b"])] = verdict[(p["b"], p["a"])] = "ok" if p["clean"] else "X"
        out += ["", "With each other (both merged onto the base: ok = clean, X = conflicts)",
                "  " + " " * width + "".join(f"  {n:>{width}}" for n in clean)]
        for a in clean:
            out.append(f"  {a:<{width}}" + "".join(
                f"  {('-' if a == b else verdict[(a, b)]):>{width}}" for b in clean))
        bad = [p for p in r["pairs"] if not p["clean"]]
        if bad:
            out.append("")
            out += [f"  {p['a']} + {p['b']}: " + ", ".join(p["conflicts"]) for p in bad]
    left = [h["name"] for h in r["heads"] if not h["clean"]]
    if left:
        out += ["", "Not tried with the others (conflicts with the base first): " + ", ".join(left)]

    out += ["", "Suggested order"]
    n = 0
    for name in r["order"]:
        n += 1
        out.append(f"  {n}. {name}  merges cleanly"
                   + ("" if heads[name]["clean"] else " once those above have merged"))
    for f in r["fix"]:
        n += 1
        out.append(f"  {n}. {f['name']}  needs a fix: " + ", ".join(f["conflicts"]))
    if r["fix"]:
        out.append("  Fix each once those above it have merged: merge the base into it, then fix.")
        out.append("  The files named are its conflicts with the base and the clean PRs above.")
    return "\n".join(out)


def open_prs(git, base_branch, only=()):
    """The open PRs into `base_branch`, oldest first, their heads fetched."""
    p = subprocess.run(["gh", "pr", "list", "--state", "open", "--base", base_branch,
                        "--limit", "100", "--json", "number,title,headRefOid,isDraft"],
                       cwd=git.repo, capture_output=True, encoding="utf-8")
    if p.returncode:
        raise RuntimeError(f"gh pr list failed: {p.stderr.strip()}")
    prs = sorted(json.loads(p.stdout), key=lambda x: x["number"])
    if only:
        prs = [x for x in prs if x["number"] in only]
        missing = set(only) - {x["number"] for x in prs}
        if missing:
            raise RuntimeError(f"not open into {base_branch}: "
                               + ", ".join(f"#{n}" for n in sorted(missing)))
    if prs:
        git.run("fetch", "--quiet", "--no-write-fetch-head", "origin",
                *[f"pull/{x['number']}/head" for x in prs])
    return [Head(f"#{x['number']}", x["headRefOid"],
                 ("draft: " if x["isDraft"] else "") + x["title"]) for x in prs]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n\n", 1)[1])
    ap.add_argument("--repo", default=".", help="the repository (default: here)")
    ap.add_argument("--base", default="main", help="the branch PRs merge into (default: main)")
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--pr", type=int, action="append", default=[], help="only this PR (repeat)")
    ap.add_argument("--branch", action="append", default=[], metavar="NAME=REV",
                    help="trial these refs instead of reading PRs from GitHub (repeat)")
    ap.add_argument("--base-rev", metavar="REV",
                    help="trial onto this commit, not a fetched <remote>/<base>")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    a = ap.parse_args(argv)

    git = Git(a.repo)
    try:
        if not git.can_write_tree():
            raise RuntimeError("needs git 2.38 or newer (merge-tree --write-tree)")
        base = a.base_rev
        if not base:
            git.run("fetch", "--quiet", a.remote, a.base)
            base = f"{a.remote}/{a.base}"
        if a.branch:
            heads = [Head(*b.split("=", 1)) if "=" in b else Head(b, b) for b in a.branch]
            names = [h.name for h in heads]
            if len(set(names)) < len(names):
                raise RuntimeError("each --branch needs a name of its own")
        else:
            heads = open_prs(git, a.base, set(a.pr))
        r = analyse(git, base, heads)
    except RuntimeError as e:
        print(f"merge_order: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if a.json else report(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
