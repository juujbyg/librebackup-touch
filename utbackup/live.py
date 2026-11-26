"""Everything that touches the running phone: paths, safety copies, the
history daemon, installed apps, and contacts and calendar through syncevolution.

UTBACKUP_HOME replaces the home folder (tests). HISTORY_RESTART=0 skips
restarting the history daemon, UTBACKUP_APPS replaces `click list`.
"""
import datetime
import os
import re
import shutil
import signal
import sqlite3
import subprocess

FOLDERS = ("Pictures", "Music", "Videos", "Documents")
APP_ID = re.compile(r"^[a-z0-9][a-z0-9.+_-]*$")
KEEP_SAFETY = 5


class LiveError(Exception):
    pass


def paths():
    home = os.environ.get("UTBACKUP_HOME") or os.path.expanduser("~")
    share = os.path.join(home, ".local", "share")
    state = os.path.join(share, "utbackup")
    hist = os.path.join(share, "history-service")
    return {"home": home, "share": share, "config": os.path.join(home, ".config"),
            "history_db": os.path.join(hist, "history.sqlite"), "attachments": os.path.join(hist, "attachments"),
            "state": state, "safety": os.path.join(state, "safety"), "imports": os.path.join(state, "imports"),
            "backups": os.path.join(home, "Documents", "Backups")}


def private_dir(path):
    """Creates path (and parents) and makes it readable by the owner only: it holds message copies."""
    os.makedirs(path, mode=0o700, exist_ok=True)
    if os.name == "posix":
        os.chmod(path, 0o700)
    return path


def private_file(path):
    if os.name == "posix":
        os.chmod(path, 0o600)
    return path


def stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")


def sqlite_copy(src, dst):
    """A consistent copy of a database that may be in use (SQLite's backup API)."""
    s = sqlite3.connect("file:%s?mode=ro" % src, uri=True)
    d = sqlite3.connect(dst)
    try:
        s.execute("PRAGMA busy_timeout = 10000")
        s.backup(d)
    finally:
        d.close()
        s.close()


def safety_copy(db):
    p = paths()
    private_dir(p["state"])
    folder = private_dir(p["safety"])
    out = os.path.join(folder, "history-%s.sqlite" % stamp())
    n = 2
    while os.path.exists(out):
        out = os.path.join(folder, "history-%s-%d.sqlite" % (stamp(), n))
        n += 1
    private_file(open(out, "xb").name)          # created empty and private before any data goes in
    sqlite_copy(db, out)
    old = sorted(f for f in os.listdir(folder) if f.startswith("history-") and f.endswith(".sqlite"))
    for name in old[:-KEEP_SAFETY]:
        os.remove(os.path.join(folder, name))
    return out


def restart_history():
    """Stops this user's history daemon so it rereads the database; D-Bus starts it again on the next request."""
    if os.environ.get("HISTORY_RESTART") == "0" or not os.path.isdir("/proc"):
        return 0
    uid, stopped = os.getuid(), 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if os.stat("/proc/" + pid).st_uid != uid:
                continue
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                argv0 = f.read().split(b"\0")[0]
        except OSError:
            continue
        if os.path.basename(argv0) == b"lomiri-history-daemon":
            os.kill(int(pid), signal.SIGTERM)
            stopped += 1
    return stopped


def installed_apps():
    listed = os.environ.get("UTBACKUP_APPS")
    if listed is not None:
        ids = listed.split(",")
    else:
        exe = shutil.which("click")
        if not exe:
            return []
        out = subprocess.run([exe, "list"], capture_output=True, text=True, timeout=120)
        ids = [line.split("\t")[0] for line in out.stdout.splitlines()]
    return sorted({i.strip() for i in ids if APP_ID.match(i.strip())})


# Contacts and calendar ----------------------------------------------------
# Store names are checked on the phone by tests/phone/eds-check.sh.

ADDRESSBOOK = ["backend=evolution-contacts"]
CALENDAR = ["backend=evolution-calendar"]


def _syncevolution(args):
    exe = shutil.which("syncevolution")
    if not exe:
        raise LiveError("syncevolution not found")
    out = subprocess.run([exe, "--daemon=no"] + args, capture_output=True, text=True, timeout=600)
    if out.returncode != 0:
        raise LiveError("syncevolution failed (%d)" % out.returncode)
    return out.stdout


def export_vcard(path):
    _syncevolution(["--export", path] + ADDRESSBOOK)


def export_ics(path):
    _syncevolution(["--export", path] + CALENDAR)


def _read(path):
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        return f.read()


def _import_new(path, export, store, pick):
    """Imports only what the phone doesn't have yet; returns (new, already there)."""
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        have = os.path.join(t, "have")
        export(have)
        files, total = pick(_read(path), _read(have) if os.path.exists(have) else "")
        if files and store is not None:
            # syncevolution takes a whole file as one item, so each item gets its own file.
            todo = os.path.join(t, "new")
            os.mkdir(todo)
            for i, text in enumerate(files):
                with open(os.path.join(todo, "%06d" % i), "w", encoding="utf-8", newline="") as f:
                    f.write(text)
            _syncevolution(["--import", todo] + store)
        return len(files), total - len(files)


def _pick_vcards(incoming, existing):
    from utbackup import items
    return items.new_vcards(incoming, existing), len(items.split_vcards(incoming))


def _pick_events(incoming, existing):
    from utbackup import items
    text, n = items.new_events(incoming, existing)
    return items.split_calendar(text), len(items._blocks(incoming, "VEVENT"))


def import_vcard(path, dry_run=False):
    return _import_new(path, export_vcard, None if dry_run else ADDRESSBOOK, _pick_vcards)


def import_ics(path, dry_run=False):
    return _import_new(path, export_ics, None if dry_run else CALENDAR, _pick_events)
