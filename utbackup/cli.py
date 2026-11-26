"""Command line: backup, restore, import-android, import-contacts,
import-calendar, undo, inspect, export-android.

Every command prints one line of JSON with counts only (never message text,
numbers or names). Exit 0: done; 2: bad input (a file that isn't a backup or
an export, a bad name); 1: anything else failed. Restores and imports change
nothing without --yes; with it they first save a copy of the messages
database and record what they add, so `undo <id>` can take it back out.
"""
import argparse
import json
import sqlite3

from utbackup import android, api, archive, history, items, live, ops


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False, sort_keys=True))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="utbackup", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--out", required=True)
    b.add_argument("--parts")
    r = sub.add_parser("restore")
    r.add_argument("file")
    r.add_argument("--parts")
    r.add_argument("--yes", action="store_true")
    for name in ("import-android", "import-contacts", "import-calendar"):
        i = sub.add_parser(name)
        i.add_argument("file")
        i.add_argument("--yes", action="store_true")
    sub.add_parser("undo").add_argument("id")
    sub.add_parser("inspect").add_argument("file")
    e = sub.add_parser("export-android")
    e.add_argument("--parts", default="messages,contacts,calendar")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    commands = {
        "backup": lambda a: ops.backup(a.out, a.parts),
        "restore": lambda a: ops.restore(a.file, a.parts, a.yes),
        "import-android": lambda a: ops.import_android(a.file, a.yes),
        "import-contacts": lambda a: ops.import_items(a.file, ops.import_vcard, a.yes),
        "import-calendar": lambda a: ops.import_items(a.file, ops.import_ics, a.yes),
        "undo": lambda a: ops.undo(a.id),
        "inspect": lambda a: ops.inspect(a.file),
        "export-android": lambda a: api.export_android(a.parts.split(",")),
    }
    try:
        emit(commands[args.cmd](args))
        return 0
    except (ops.UsageError, archive.ArchiveError, android.AndroidError, items.ItemsError, FileNotFoundError) as e:
        emit({"ok": False, "error": str(e)})
        return 2
    except (history.HistoryError, live.LiveError, OSError, sqlite3.Error) as e:
        emit({"ok": False, "error": str(e)})
        return 1
