"""The engine's operations: backup, restore, imports, undo, inspect.

Each returns a dict of counts (never message text, numbers or names).
Restores and imports change nothing unless yes=True; then they first save a
copy of the messages database and record what they add, so undo(id) can take
it back out.
"""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile

from utbackup import android, archive, history, items, live

PARTS = ("messages", "contacts", "calendar", "files", "apps")
ID = re.compile(r"^[0-9]{8}-[0-9]{6}(-[0-9]+)?$")
INFO = "messages/info.json"


class UsageError(Exception):
    pass


def parse_parts(text):
    parts = [p.strip() for p in (text or ",".join(PARTS)).split(",") if p.strip()]
    for p in parts:
        if p not in PARTS:
            raise UsageError("unknown part %r" % p)
    return parts


def walk_files(root, skip=()):
    """(path, relative posix name) of the plain files under root, links left out."""
    skip = {os.path.realpath(s) for s in skip}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(dirpath, d))
                         and os.path.realpath(os.path.join(dirpath, d)) not in skip)
        for name in sorted(files):
            path = os.path.join(dirpath, name)
            if os.path.islink(path) or not os.path.isfile(path) or os.path.realpath(path) in skip:
                continue
            yield path, os.path.relpath(path, root).replace(os.sep, "/")


def _within(root, path):
    root = os.path.realpath(root)
    return os.path.commonpath([root, os.path.realpath(path)]) == root


# Backup -------------------------------------------------------------------

def backup_messages(w, p, out):
    db = p["history_db"]
    if not os.path.exists(db):
        return {"texts": 0, "calls": 0, "attachments": 0, "missing": True}
    with tempfile.TemporaryDirectory() as t:
        copy = os.path.join(t, "history.sqlite")
        live.sqlite_copy(db, copy)
        texts = calls = 0
        for ev in history.read_events(copy):
            if ev["kind"] == "text":
                texts += 1
            else:
                calls += 1
        w.add_file("messages/history.sqlite", copy)
    w.add_bytes(INFO, json.dumps({"attachments_root": p["attachments"]}).encode("utf-8"))
    n = 0
    if os.path.isdir(p["attachments"]):
        for path, rel in walk_files(p["attachments"]):
            if archive.safe_name(rel):
                w.add_file("messages/attachments/" + rel, path)
                n += 1
    return {"texts": texts, "calls": calls, "attachments": n}


def _backup_tree(w, root, prefix, skip):
    files = size = skipped = 0
    for path, rel in walk_files(root, skip):
        name = prefix + rel
        if not archive.safe_name(name):
            skipped += 1
            continue
        w.add_file(name, path)
        files += 1
        size += os.path.getsize(path)
    return files, size, skipped


def backup_files(w, p, out):
    skip = [p["backups"], out, out + ".part"]
    files = size = skipped = 0
    for folder in live.FOLDERS:
        root = os.path.join(p["home"], folder)
        if os.path.isdir(root):
            f, s, k = _backup_tree(w, root, "files/%s/" % folder, skip)
            files, size, skipped = files + f, size + s, skipped + k
    return {"files": files, "bytes": size, "skipped": skipped} if skipped else {"files": files, "bytes": size}


def backup_apps(w, p, out):
    apps = files = 0
    for app in live.installed_apps():
        n = 0
        for kind in ("share", "config"):
            root = os.path.join(p[kind], app)
            if os.path.isdir(root) and not os.path.islink(root):
                n += _backup_tree(w, root, "apps/%s/%s/" % (kind, app), [out, out + ".part", p["state"]])[0]
        if n:
            apps, files = apps + 1, files + n
    return {"apps": apps, "files": files}


def _backup_export(w, name, export):
    with tempfile.TemporaryDirectory() as t:
        path = os.path.join(t, name)
        try:
            export(path)
        except live.LiveError as e:
            return {"skipped": str(e)}
        with open(path, "rb") as f:
            data = f.read()
        w.add_file(name.split(".")[0] + "/" + name, path)
    key = b"BEGIN:VCARD" if name.endswith(".vcf") else b"BEGIN:VEVENT"
    return {"items": data.upper().count(key)}


def backup_contacts(w, p, out):
    return _backup_export(w, "contacts.vcf", live.export_vcard)


def backup_calendar(w, p, out):
    return _backup_export(w, "calendar.ics", live.export_ics)


BACKUP = {"messages": backup_messages, "contacts": backup_contacts, "calendar": backup_calendar,
          "files": backup_files, "apps": backup_apps}


def backup(out, parts=None, on_bytes=None):
    out = os.path.abspath(out)
    if os.path.lexists(out) or os.path.lexists(out + ".part"):
        raise UsageError("%s already exists" % out)
    parts = parse_parts(parts)
    p = live.paths()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    w = archive.ArchiveWriter(out)
    w.on_progress = on_bytes
    try:
        info = {part: BACKUP[part](w, p, out) for part in parts}
        w.close(info)
    except BaseException:
        w.abort()
        raise
    return {"ok": True, "out": out, "parts": info}


# Writing messages to the phone -------------------------------------------

def new_id(p):
    live.private_dir(p["state"])
    live.private_dir(p["imports"])
    base = live.stamp()
    i, n = base, 2
    while os.path.exists(os.path.join(p["imports"], i + ".json")) or \
            os.path.exists(os.path.join(p["attachments"], "utbackup", i)):
        i, n = "%s-%d" % (base, n), n + 1
    return i


def record(p, import_id, kind, account, result, files=(), dirs=()):
    rec = {"id": import_id, "kind": kind, "account": account, "added": [list(a) for a in result.added],
           "files": list(files), "dirs": list(dirs)}
    path = os.path.join(p["imports"], import_id + ".json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        live.private_file(f.name)
        json.dump(rec, f)
    os.replace(path + ".tmp", path)


def _referenced(db, prefix):
    conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    try:
        return {r[0] for r in conn.execute("SELECT filePath FROM text_event_attachments")
                if r[0] and r[0].startswith(prefix)}
    finally:
        conn.close()


def _prune(folder, keep):
    """Deletes files under folder that the database doesn't use, then empty folders."""
    for dirpath, dirs, files in os.walk(folder, topdown=False):
        for name in files:
            path = os.path.join(dirpath, name)
            if path not in keep:
                os.remove(path)
        if not os.listdir(dirpath):
            os.rmdir(dirpath)


def _merge_counts(result):
    return {"texts": result.texts, "calls": result.calls, "threads": result.threads, "skipped": result.skipped}


def _need_db(p):
    if not os.path.exists(p["history_db"]):
        raise live.LiveError("no messages database yet: open the Messages app once, then try again")
    return p["history_db"]


def _dry_merge(db, events, account):
    with tempfile.TemporaryDirectory() as t:
        copy = os.path.join(t, "history.sqlite")
        live.sqlite_copy(db, copy)
        return history.merge_events(copy, events, account)


# Restore ------------------------------------------------------------------

def restore_messages(a, p, yes):
    with tempfile.TemporaryDirectory() as t:
        src = os.path.join(t, "history.sqlite")
        a.extract_one("messages/history.sqlite", src)
        info = json.loads(a.read_bytes(INFO, 2**20))
        old_root = info.get("attachments_root") or ""
        groups = history.group_threads(src)
        events = [e for e in history.read_events(src) if e["thread"] not in groups]
        skipped_groups = {"group_threads_skipped": len(groups)} if groups else {}
        new_root = p["attachments"]
        wanted = {}                     # archive member -> live path
        for ev in events:
            kept = []
            for att in ev.get("attachments", []):
                f = att["file"] or ""
                rel = f[len(old_root):].lstrip("/") if old_root and f.startswith(old_root.rstrip("/") + "/") else ""
                member = "messages/attachments/" + rel
                if rel and archive.safe_name(member) and member in a.manifest["files"]:
                    att["file"] = os.path.join(new_root, *rel.split("/"))
                    wanted[member] = att["file"]
                    kept.append(att)
            # A picture whose file isn't inside the backup could point anywhere on the phone
            # (a key, another app's data): it is left out, the message text is kept.
            ev["attachments"] = kept
        db = _need_db(p)
        account = history.phone_account(db)
        if not yes:
            return dict(_merge_counts(_dry_merge(db, events, account)), **skipped_groups)
        live.safety_copy(db)
    written = []
    for member, path in wanted.items():
        rel = os.path.relpath(path, new_root).split(os.sep)
        os.makedirs(new_root, exist_ok=True)
        parent = archive.make_dirs(new_root, rel[:-1])
        if parent is not None and not os.path.lexists(path):
            a.extract_one(member, path)
            written.append(path)
    result = history.merge_events(db, events, account)
    import_id = new_id(p)
    record(p, import_id, "restore", account, result, files=written)
    return dict(_merge_counts(result), id=import_id, **skipped_groups)


def _dest_state(a, name, dest):
    """'new', 'same' or 'different' for one archive member against a file on the phone."""
    if not os.path.lexists(dest):
        return "new"
    if os.path.isfile(dest) and archive._sha256_file(dest) == a.manifest["files"][name]["sha256"]:
        return "same"
    return "different"


def restore_files(a, p, yes):
    """Only into the folders a backup takes (Pictures, Music, Videos, Documents): a backup made
    elsewhere could otherwise drop start-up files or settings into the rest of the home folder."""
    allowed = {"files/%s/" % f for f in live.FOLDERS}
    outside = sum(not any(n.startswith(x) for x in allowed) for n in a.names("files"))
    if yes:
        written = []
        for folder in live.FOLDERS:
            written += a.extract("files/" + folder, os.path.join(p["home"], folder))
        refused = len(a.refused) + outside
        return {"files": len(written), "refused": refused} if refused else {"files": len(written)}
    n = 0
    for folder in live.FOLDERS:
        for name in a.names("files/" + folder):
            if archive.safe_name(name):
                dest = os.path.join(p["home"], *name[len("files/"):].split("/"))
                n += _dest_state(a, name, dest) != "same"
    return {"files": n, "refused": outside} if outside else {"files": n}


def restore_apps(a, p, yes):
    apps = sorted({n.split("/")[2] for n in a.names("apps") if n.count("/") >= 3})
    installed = set(live.installed_apps())
    restored, kept, missing, files = [], [], [], 0
    for app in apps:
        if app not in installed or not live.APP_ID.match(app):
            missing.append(app)        # also what keeps "environment.d" or "autostart" out
            continue
        dests = {kind: os.path.join(p[kind], app) for kind in ("share", "config")}
        if any(os.path.isdir(d) and os.listdir(d) for d in dests.values()):
            kept.append(app)
            continue
        restored.append(app)
        for kind, dest in dests.items():
            part = "apps/%s/%s" % (kind, app)
            files += len(a.extract(part, dest)) if yes else len(a.names(part))
    return {"apps": restored, "kept": kept, "not_installed": len(missing), "files": files}


def restore_items(a, p, yes, part, name, importer):
    member = "%s/%s" % (part, name)
    if member not in a.manifest["files"]:
        return {"items": 0}
    data = a.read_bytes(member, 200 * 2**20)
    key = b"BEGIN:VCARD" if name.endswith(".vcf") else b"BEGIN:VEVENT"
    with tempfile.TemporaryDirectory() as t:
        path = os.path.join(t, name)
        with open(path, "wb") as f:
            f.write(data)
        try:
            new, known = importer(path, dry_run=not yes)
        except live.LiveError as e:
            return {"items": data.upper().count(key), "skipped": str(e)}
        return {"items": new, "already_there": known}


def restore(file, parts=None, yes=False):
    p = live.paths()
    with archive.open_archive(file) as a:
        parts = [x for x in parse_parts(parts) if x in a.manifest.get("parts", {})]
        out = {"dry_run": not yes}
        for part in parts:
            if part == "messages":
                out[part] = restore_messages(a, p, yes)
            elif part == "files":
                out[part] = restore_files(a, p, yes)
            elif part == "apps":
                out[part] = restore_apps(a, p, yes)
            elif part == "contacts":
                out[part] = restore_items(a, p, yes, "contacts", "contacts.vcf", import_vcard)
            elif part == "calendar":
                out[part] = restore_items(a, p, yes, "calendar", "calendar.ics", import_ics)
    if yes and "messages" in out:
        live.restart_history()
    return out


# Imports ------------------------------------------------------------------

def import_android(file, yes=False):
    p = live.paths()
    db = _need_db(p)
    account = history.phone_account(db)
    stats = {}
    if not yes:
        with tempfile.TemporaryDirectory() as t:
            events = list(android.read_android_xml(file, t, stats))
            result = _dry_merge(db, events, account)
        return dict(_merge_counts(result), dry_run=True, found=android.summary(events), **stats)
    import_id = new_id(p)
    staging = os.path.join(p["attachments"], "utbackup", import_id)
    try:
        events = list(android.read_android_xml(file, staging, stats))
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    live.safety_copy(db)
    result = history.merge_events(db, events, account)
    if os.path.isdir(staging):
        _prune(staging, _referenced(db, staging))
    record(p, import_id, "android", account, result, dirs=[staging])
    live.restart_history()
    return dict(_merge_counts(result), id=import_id, dry_run=False, **stats)


def import_vcard(path, dry_run=False):
    return live.import_vcard(path, dry_run)


def import_ics(path, dry_run=False):
    return live.import_ics(path, dry_run)


def import_items(file, importer, yes=False):
    if os.path.getsize(file) > 200 * 2**20:
        raise UsageError("file larger than 200 MiB")
    new, known = importer(file, dry_run=not yes)
    return {"dry_run": not yes, "items": new, "already_there": known}


def undo(import_id):
    if not ID.match(import_id or ""):
        raise UsageError("bad import id")
    p = live.paths()
    path = os.path.join(p["imports"], import_id + ".json")
    if not os.path.exists(path):
        raise UsageError("no import with that id")
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    removed = history.remove_events(p["history_db"], rec["account"], [tuple(x) for x in rec["added"]])
    root = p["attachments"]
    for f in rec.get("files", []):
        if _within(root, f) and os.path.isfile(f):
            os.remove(f)
    for d in rec.get("dirs", []):
        if _within(root, d) and os.path.realpath(d) != os.path.realpath(root):
            shutil.rmtree(d, ignore_errors=True)
    os.replace(path, os.path.join(p["imports"], import_id + ".undone.json"))
    live.restart_history()
    return {"ok": True, "removed": removed}


def inspect(file):
    with archive.open_archive(file) as a:
        return {"created": a.manifest.get("created"), "parts": a.manifest.get("parts"),
              "files": len(a.manifest["files"]), "damaged": a.verify()}
