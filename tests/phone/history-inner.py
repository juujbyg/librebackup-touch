"""Runs inside isolated.py --history: build a messages database with the engine from
the Android test files, then read every event back through a throwaway
lomiri-history-daemon over D-Bus. Prints counts only."""
import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [REPO, os.path.join(REPO, "tests")]

import dbus  # noqa: E402
from helpers import new_history_db  # noqa: E402
from utbackup import android, history  # noqa: E402

db = os.path.join(os.environ["XDG_DATA_HOME"], "history-service", "history.sqlite")
os.makedirs(os.path.dirname(db))
new_history_db(db)

found = {"texts": 0, "calls": 0}
for name in ("android-sms.xml", "android-calls.xml"):
    path = os.path.join(REPO, "tests", "fixtures", name)
    out = subprocess.run([sys.executable, "-I", os.path.join(REPO, "bin", "utbackup"), "import-android", path, "--yes"],
                         capture_output=True, text=True)
    res = json.loads(out.stdout.strip().splitlines()[-1])
    s = android.summary(android.read_android_xml(path, os.path.join(os.environ["HOME"], "scratch")))
    found["texts"] += s["texts"]
    found["calls"] += s["calls"]
    print("import %s: exit %d, texts %s, calls %s" % (name, out.returncode, res.get("texts"), res.get("calls")))

bus = dbus.SessionBus()
h = dbus.Interface(bus.get_object("com.lomiri.HistoryService", "/com/lomiri/HistoryService"), "com.lomiri.HistoryService")
account = history.phone_account(db)
events = list(history.read_events(db))
ok = 0
for ev in events:
    kind = 0 if ev["kind"] == "text" else 1
    got = h.GetSingleEvent(dbus.Int32(kind), account, ev["thread"], ev["event_id"], timeout=10)
    same = str(got.get("eventId", "")) == ev["event_id"] and str(got.get("senderId", "")) == ev["sender"]
    if kind == 0:
        same = same and str(got.get("message", "")) == ev["message"]
        same = same and len(got.get("attachments", [])) == len(ev["attachments"])
    else:
        same = same and int(got.get("duration", -1)) == ev["duration"] and bool(got.get("missed")) == ev["missed"]
    ok += same
texts = sum(e["kind"] == "text" for e in events)
calls = len(events) - texts
print("in the file: texts %d, calls %d; in the database: texts %d, calls %d" % (found["texts"], found["calls"], texts, calls))
print("daemon read back %d/%d events" % (ok, len(events)))
print("history-check: %s" % ("PASS" if ok == len(events) == found["texts"] + found["calls"] else "FAIL"))
