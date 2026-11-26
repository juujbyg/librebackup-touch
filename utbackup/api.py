"""What the app calls. Every function returns plain data (dicts, lists, numbers)."""
import os
import re
import shutil
import time

from utbackup import history, items, live, ops, toandroid

__all__ = ["sizes", "backup", "list_backups", "inspect", "preview_restore", "restore", "find_imports",
           "preview_import", "run_import", "list_imports", "undo", "messages_open", "export_android"]

IMPORT_ROOTS = ("Downloads", "Documents")
_XML_ROOT = re.compile(rb"<(smses|calls)[\s>/]")


def _tree_bytes(root, skip=()):
    files = size = 0
    for path, _ in ops.walk_files(root, skip):
        files += 1
        size += os.path.getsize(path)
    return files, size


def _parts_list(parts):
    if parts is None:
        return None
    return ",".join(parts) if isinstance(parts, (list, tuple)) else parts


def sizes():
    p = live.paths()
    out = {}
    msg = {"texts": 0, "calls": 0, "bytes": 0}
    if os.path.exists(p["history_db"]):
        for ev in history.read_events(p["history_db"]):
            msg["texts" if ev["kind"] == "text" else "calls"] += 1
        msg["bytes"] = os.path.getsize(p["history_db"])
        if os.path.isdir(p["attachments"]):
            msg["bytes"] += _tree_bytes(p["attachments"])[1]
    out["messages"] = msg
    available = shutil.which("syncevolution") is not None
    out["contacts"] = {"available": available}
    out["calendar"] = {"available": available}
    files = size = 0
    for folder in live.FOLDERS:
        root = os.path.join(p["home"], folder)
        if os.path.isdir(root):
            f, s = _tree_bytes(root, [p["backups"]])
            files, size = files + f, size + s
    out["files"] = {"files": files, "bytes": size}
    apps = size = 0
    for app in live.installed_apps():
        app_bytes = 0
        for kind in ("share", "config"):
            root = os.path.join(p[kind], app)
            if os.path.isdir(root) and not os.path.islink(root):
                app_bytes += _tree_bytes(root, [p["state"]])[1]
        if app_bytes:
            apps, size = apps + 1, size + app_bytes
    out["apps"] = {"apps": apps, "bytes": size}
    return out


def backup(parts, progress=None):
    """Backs up into Documents/Backups; progress(done_bytes, total_bytes) as it goes."""
    p = live.paths()
    est = sizes()
    total = sum(est[x].get("bytes", 0) for x in parts if x in est)
    out = os.path.join(p["backups"], time.strftime("backup-%Y-%m-%d-%H%M%S.tar"))
    n = 2
    while os.path.lexists(out) or os.path.lexists(out + ".part"):
        out = os.path.join(p["backups"], time.strftime("backup-%Y-%m-%d-%H%M%S") + "-%d.tar" % n)
        n += 1
    state = {"total": total}

    def on_bytes(done):
        state["total"] = max(state["total"], done)
        if progress is not None:
            progress(done, state["total"])

    live.private_dir(p["backups"])           # backups hold every message: owner only
    res = ops.backup(out, _parts_list(parts), on_bytes)
    if progress is not None:
        done = os.path.getsize(out)
        progress(max(done, state["total"]), max(done, state["total"]))
    res["bytes"] = os.path.getsize(out)
    return res


def export_android(parts):
    """Writes files an Android phone can take in, into Documents/Backups/for-android-<time>/:
    messages and calls for "SMS Backup & Restore", contacts.vcf and calendar.ics."""
    p = live.paths()
    stamp = time.strftime("%Y%m%d%H%M%S")
    live.private_dir(p["backups"])
    folder = os.path.join(p["backups"], "for-android-" + stamp)
    n = 2
    while os.path.lexists(folder):
        folder = os.path.join(p["backups"], "for-android-%s-%d" % (stamp, n))
        n += 1
    live.private_dir(folder)
    res = {"folder": os.path.relpath(folder, p["home"]), "stamp": stamp}
    if "messages" in parts:
        db = p["history_db"]
        events = history.read_events(db) if os.path.exists(db) else []
        groups = history.group_threads(db) if os.path.exists(db) else set()
        res.update(toandroid.write_android(events, os.path.join(folder, "sms-%s.xml" % stamp),
                                           os.path.join(folder, "calls-%s.xml" % stamp), p["attachments"], groups))
    for part, name, export, count in (("contacts", "contacts.vcf", live.export_vcard, items.split_vcards),
                                      ("calendar", "calendar.ics", live.export_ics,
                                       lambda t: items.split_calendar(t) if "BEGIN:VEVENT" in t else [])):
        if part in parts:
            path = os.path.join(folder, name)
            export(path)
            live.private_file(path)
            with open(path, encoding="utf-8", errors="replace", newline="") as f:
                res["contacts" if part == "contacts" else "events"] = len(count(f.read()))
    return res


def list_backups():
    folder = live.paths()["backups"]
    found = []
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if name.endswith(".tar") and os.path.isfile(path) and not os.path.islink(path):
                st = os.stat(path)
                found.append({"path": path, "name": name, "bytes": st.st_size, "created": int(st.st_mtime)})
    return sorted(found, key=lambda x: (x["created"], x["name"]), reverse=True)


def inspect(path):
    return ops.inspect(path)


def preview_restore(path, parts=None):
    return ops.restore(path, _parts_list(parts), False)


def restore(path, parts=None):
    return ops.restore(path, _parts_list(parts), True)


def _kind(path):
    name = path.lower()
    if name.endswith(".vcf"):
        return "contacts"
    if name.endswith(".ics"):
        return "calendar"
    if name.endswith(".xml"):
        with open(path, "rb") as f:
            if _XML_ROOT.search(f.read(4096)):
                return "android"
    return None


def find_imports():
    p = live.paths()
    found = []
    for top in IMPORT_ROOTS:
        root = os.path.join(p["home"], top)
        if not os.path.isdir(root):
            continue
        for dirpath, dirs, files in os.walk(root):
            depth = os.path.relpath(dirpath, root).count(os.sep) + (dirpath != root)
            dirs[:] = [d for d in dirs if depth < 1 and not os.path.islink(os.path.join(dirpath, d))
                       and os.path.realpath(os.path.join(dirpath, d)) != os.path.realpath(p["backups"])]
            for name in files:
                path = os.path.join(dirpath, name)
                if os.path.islink(path) or not os.path.isfile(path):
                    continue
                try:
                    kind = _kind(path)
                except OSError:
                    continue
                if kind:
                    st = os.stat(path)
                    found.append({"path": path, "name": name, "kind": kind, "bytes": st.st_size,
                                  "modified": int(st.st_mtime)})
    return sorted(found, key=lambda x: x["modified"], reverse=True)


def _import(path, kind, yes):
    if kind == "android":
        return ops.import_android(path, yes)
    if kind == "contacts":
        return ops.import_items(path, ops.import_vcard, yes)
    if kind == "calendar":
        return ops.import_items(path, ops.import_ics, yes)
    raise ops.UsageError("unknown kind of file")


def preview_import(path, kind):
    return _import(path, kind, False)


def run_import(path, kind):
    return _import(path, kind, True)


def list_imports():
    import json
    folder = live.paths()["imports"]
    out = []
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            if not name.endswith(".json") or name.endswith(".undone.json"):
                continue
            try:
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    rec = json.load(f)
                if rec["added"]:                 # undo only removes messages and calls
                    out.append({"id": rec["id"], "kind": rec["kind"], "added": len(rec["added"])})
            except (OSError, ValueError, KeyError):
                continue
    return sorted(out, key=lambda x: x["id"], reverse=True)


def undo(import_id):
    return ops.undo(import_id)


def messages_open():
    """True while the Messages app runs (restores and imports should wait for it to close)."""
    if not os.path.isdir("/proc") or not hasattr(os, "getuid"):
        return False
    uid = os.getuid()
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if os.stat("/proc/" + pid).st_uid != uid:
                continue
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                if b"lomiri-messaging-app" in f.read().split(b"\0")[0]:
                    return True
        except OSError:
            continue
    return False
