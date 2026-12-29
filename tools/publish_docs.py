"""Upload the built docs (tools/build_docs.py) to kennedy-williams.net/unclemagic/lumensynth, over SFTP.

    python tools/publish_docs.py --dry-run      connect, and list what would go up
    python tools/publish_docs.py                upload it

.github/workflows/publish-docs.yml runs it. The settings are environment variables there: the repository
secret PUBLISH_TOKEN, and the repository variables PUBLISH_HOST, PUBLISH_USER and PUBLISH_REMOTE (the
folder, which must end in unclemagic/lumensynth: the rest of the site belongs to other repos).

Every file goes up each time, pictures and the stylesheet before the pages that use them. Nothing on the
server is deleted: a page taken out of the docs stays there until it is removed by hand. The server's host
keys are pinned in tools/publish_known_hosts, and a server with any other key is refused.
Needs paramiko (requirements/docs.txt).
"""
import argparse
import os
import posixpath
import stat
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PINNED = os.path.join(HERE, "publish_known_hosts")
FOLDER = "/unclemagic/lumensynth"
SETTINGS = ("PUBLISH_HOST", "PUBLISH_USER", "PUBLISH_REMOTE", "PUBLISH_TOKEN")


def local_files(docs):
    """[(path under docs, with slashes, the file)]: the pages last, so none is up before what it uses."""
    found = [os.path.join(folder, name) for folder, _, names in os.walk(docs) for name in names]
    out = [(os.path.relpath(path, docs).replace(os.sep, "/"), path) for path in found]
    return sorted(out, key=lambda f: (f[0].endswith(".html"), f[0]))


def settings(env):
    """(host, user, folder, token), or SystemExit saying what is missing or wrong."""
    missing = [name for name in SETTINGS if not env.get(name)]
    if missing:
        sys.exit(f"Not set: {', '.join(missing)}. They are the repository's: Settings > Secrets and variables > Actions "
                 "(PUBLISH_TOKEN a secret, the others variables).")
    host, user, remote, token = (env[name].strip() for name in SETTINGS)
    remote = posixpath.normpath(remote)
    if not remote.endswith(FOLDER):
        sys.exit(f"PUBLISH_REMOTE must end in {FOLDER}, not {remote}: the docs go nowhere else on the site.")
    return host, user, remote, token


def connect(host, user, token):
    import paramiko  # noqa: PLC0415 (only the upload needs it)
    client = paramiko.SSHClient()
    client.load_host_keys(PINNED)
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    try:
        client.connect(host, username=user, password=token, look_for_keys=False, allow_agent=False, timeout=30)
    except paramiko.AuthenticationException:
        sys.exit("The server refused the login. See https://status.gandi.net first: the host refuses logins during an "
                 "outage. If it has none, the token may have expired (it lasts a year): put a new one in PUBLISH_TOKEN.")
    except paramiko.BadHostKeyException:
        sys.exit(f"The server's host key isn't the one pinned in {os.path.basename(PINNED)}. Nothing was uploaded.")
    return client


def _stat(sftp, path):
    try:
        return sftp.stat(path)
    except FileNotFoundError:
        return None


def ensure_folder(sftp, path, known):
    if path in known or path in ("", "/"):
        return
    ensure_folder(sftp, posixpath.dirname(path), known)
    there = _stat(sftp, path)
    if there is None:
        sftp.mkdir(path)
    elif not stat.S_ISDIR(there.st_mode):
        sys.exit(f"{path} on the server is a file, not a folder.")
    known.add(path)


def upload(sftp, files, remote, dry_run=False):
    """Send every file; a dry run only says what is new and what would be replaced."""
    known = set()
    for name, path in files:
        to = posixpath.join(remote, name)
        if dry_run:
            print(f"{'replace' if _stat(sftp, to) else 'new    '} {name}")
            continue
        ensure_folder(sftp, posixpath.dirname(to), known)
        sftp.put(path, to)
        print(name)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--docs", default=os.path.join(ROOT, "build", "docs"), help="the built docs (default build/docs)")
    ap.add_argument("--dry-run", action="store_true", help="connect, and list what would go up; upload nothing")
    args = ap.parse_args(argv)
    host, user, remote, token = settings(os.environ)
    files = local_files(args.docs)
    if not any(name == "index.html" for name, _ in files):
        sys.exit(f"No docs in {args.docs}: run tools/build_docs.py first.")
    client = connect(host, user, token)
    try:
        upload(client.open_sftp(), files, remote, args.dry_run)
    finally:
        client.close()
    print(f"{len(files)} files {'would go' if args.dry_run else 'sent'} to {remote}")


if __name__ == "__main__":
    main()
