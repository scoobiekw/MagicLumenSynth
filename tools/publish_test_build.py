"""Upload test builds to kennedy-williams.net/unclemagic/lumensynth/test-builds, over SFTP.

    python tools/publish_test_build.py FOLDER --name my-branch --dry-run    connect, and list what would go up
    python tools/publish_test_build.py FOLDER --name my-branch              upload, and print the links

.github/workflows/test-build.yml runs it, with the docs upload's settings (tools/publish_docs.py). FOLDER
holds the builds, each in a folder of its own with a commit.txt (the commit it was built from). They go
to test-builds/<name>/ with the commit in their file names, and replace the builds of the same kind that
were there: one test build per name is kept, so the site doesn't fill up. Nothing else is deleted.
"""
import argparse
import os
import posixpath
import re
import sys
import urllib.request

import publish_docs

SITE = "https://kennedy-williams.net/unclemagic/lumensynth"
FOLDER = "test-builds"
KINDS = ("MagicLumenSynth.exe", "MagicLumenSynth-mac-arm64.zip", "MagicLumenSynth-mac-x86_64.zip")


def slug(name):
    """`name` (a branch, as a rule) as one folder's name: it can't climb out of test-builds."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.") or "build"


def with_commit(kind, commit):
    stem, ext = os.path.splitext(kind)
    return f"{stem}-{commit}{ext}"


def older(kind, name):
    """Whether the server's file `name` is a test build of this kind, whichever commit."""
    stem, ext = os.path.splitext(kind)
    return bool(re.fullmatch(rf"{re.escape(stem)}-[0-9a-f]{{7,40}}{re.escape(ext)}(\.part)?", name))


def builds(folder):
    """[(kind, file, commit)] of the builds found under `folder`."""
    found = []
    for at, _, names in os.walk(folder):
        for kind in KINDS:
            if kind not in names:
                continue
            if "commit.txt" not in names:
                sys.exit(f"{os.path.join(at, kind)} has no commit.txt beside it.")
            with open(os.path.join(at, "commit.txt"), encoding="utf-8-sig") as f:
                commit = f.read().strip()
            if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
                sys.exit(f"{os.path.join(at, 'commit.txt')} doesn't hold a commit: {commit!r}")
            found.append((kind, os.path.join(at, kind), commit))
    return sorted(found)


def upload(sftp, found, remote, name, dry_run=False):
    """Send the builds to <remote>/test-builds/<name>, each under a temporary name until it is all
    there, then remove the older ones of its kind. Returns their names; a dry run changes nothing."""
    to = posixpath.join(remote, FOLDER, slug(name))
    if not dry_run:
        publish_docs.ensure_folder(sftp, to, set())
    sent = []
    for kind, path, commit in found:
        file = with_commit(kind, commit)
        sent.append(file)
        if dry_run:
            print(f"would send {file} ({os.path.getsize(path) >> 20} MB) to {to}")
            continue
        final = posixpath.join(to, file)
        sftp.put(path, final + ".part")
        sftp.posix_rename(final + ".part", final)
        for there in sftp.listdir(to):
            if there != file and older(kind, there):
                sftp.remove(posixpath.join(to, there))
                print(f"removed the older {there}")
        print(f"sent {file}")
    return sent


def url(name, file):
    return f"{SITE}/{FOLDER}/{slug(name)}/{file}"


def served(link, size, fetch=urllib.request.urlopen):
    """"" where the site serves `link` whole, or what is wrong with it."""
    request = urllib.request.Request(link, method="HEAD", headers={"User-Agent": "test-build-check"})
    try:
        with fetch(request, timeout=30) as answer:
            length = answer.headers.get("Content-Length")
    except OSError as e:
        return f"{link}: {e}"
    return "" if length in (None, str(size)) else f"{link}: the site says {length} bytes, not {size}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", help="the builds, each with a commit.txt beside it")
    ap.add_argument("--name", required=True, help="the folder on the site: the branch built")
    ap.add_argument("--dry-run", action="store_true", help="connect, and list what would go up; upload nothing")
    args = ap.parse_args(argv)
    host, user, remote, token = publish_docs.settings(os.environ)
    found = builds(args.folder)
    if not found:
        sys.exit(f"No builds in {args.folder}: none passed, or none was downloaded.")
    for kind in KINDS:
        if kind not in [k for k, _, _ in found]:
            print(f"::warning::No {kind}: its build or self-test failed")
    client = publish_docs.connect(host, user, token)
    try:
        sent = upload(client.open_sftp(), found, remote, args.name, args.dry_run)
    finally:
        client.close()
    if args.dry_run:
        return
    wrong = [w for w in (served(url(args.name, file), os.path.getsize(path))
                         for file, (_, path, _) in zip(sent, found)) if w]
    links = "".join(f"- [{file}]({url(args.name, file)})\n" for file in sent)
    print(links, end="")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"Test build of `{args.name}`:\n\n{links}")
    if wrong:
        sys.exit("Uploaded, but the site doesn't serve:\n" + "\n".join(wrong))


if __name__ == "__main__":
    main()
