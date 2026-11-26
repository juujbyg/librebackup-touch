import contextlib
import hashlib
import io
import json
import os
import shutil
import tempfile
import unittest

from helpers import HERE, SAMPLE_ACCOUNT, new_history_db
from utbackup import cli, history
from test_history import SAMPLE

ANDROID = os.path.join(HERE, "fixtures", "android-sms.xml")
SECRET_WORDS = ["Hello", "Ça va", "555010001", "555010002", "Look at this"]


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {"HISTORY_RESTART": "0", "UTBACKUP_APPS": "notes.ubports"}
        old = {k: os.environ.get(k) for k in list(env) + ["UTBACKUP_HOME"]}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()])

    def home(self, name, events=SAMPLE, photo=b"photo-1"):
        h = os.path.join(self.tmp.name, name)
        db = os.path.join(h, ".local", "share", "history-service", "history.sqlite")
        os.makedirs(os.path.dirname(db))
        new_history_db(db)
        if events:
            history.merge_events(db, events, SAMPLE_ACCOUNT)
        if photo:
            os.makedirs(os.path.join(h, "Pictures", "trip"))
            with open(os.path.join(h, "Pictures", "trip", "a.jpg"), "wb") as f:
                f.write(photo)
        os.makedirs(os.path.join(h, "Documents", "Backups"))
        with open(os.path.join(h, "Documents", "Backups", "old.tar"), "wb") as f:
            f.write(b"an older backup")
        return h

    def db(self, home):
        return os.path.join(home, ".local", "share", "history-service", "history.sqlite")

    def run_cli(self, home, *args):
        os.environ["UTBACKUP_HOME"] = home
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(list(args))
        text = out.getvalue()
        for word in SECRET_WORDS:
            self.assertNotIn(word, text)
        return code, json.loads(text.strip().splitlines()[-1])

    def events(self, home):
        return sorted((e["kind"], e["thread"], e["timestamp"], e.get("message")) for e in history.read_events(self.db(home)))

    def test_export_android(self):
        a = self.home("a")
        code, res = self.run_cli(a, "export-android", "--parts", "messages")
        self.assertEqual(code, 0)
        self.assertEqual((res["texts"], res["calls"]), (2, 1))
        self.assertTrue(os.path.isfile(os.path.join(a, res["folder"], "sms-%s.xml" % res["stamp"])))

    def test_backup_then_restore_on_another_phone(self):
        a = self.home("a")
        notes = os.path.join(a, ".local", "share", "notes.ubports")
        os.makedirs(notes)
        with open(os.path.join(notes, "notes.db"), "wb") as f:
            f.write(b"my notes")
        out = os.path.join(self.tmp.name, "backup.tar")
        code, res = self.run_cli(a, "backup", "--out", out, "--parts", "messages,files,apps")
        self.assertEqual(code, 0)
        self.assertEqual(res["parts"]["messages"], {"texts": 2, "calls": 1, "attachments": 0})
        self.assertEqual(res["parts"]["files"]["files"], 1)              # the Backups folder is left out
        self.assertEqual(res["parts"]["apps"], {"apps": 1, "files": 1})

        b = self.home("b", events=[], photo=None)
        code, res = self.run_cli(b, "restore", out, "--yes")
        self.assertEqual(code, 0)
        self.assertEqual(res["messages"]["texts"], 2)
        self.assertEqual(self.events(b), self.events(a))
        self.assertEqual(digest(os.path.join(b, "Pictures", "trip", "a.jpg")), digest(os.path.join(a, "Pictures", "trip", "a.jpg")))
        with open(os.path.join(b, ".local", "share", "notes.ubports", "notes.db"), "rb") as f:
            self.assertEqual(f.read(), b"my notes")
        self.assertTrue(os.listdir(os.path.join(b, ".local", "share", "utbackup", "safety")))

        code, res = self.run_cli(b, "restore", out, "--yes")                     # again: nothing new
        self.assertEqual((code, res["messages"]["texts"], res["messages"]["calls"], res["files"]["files"]), (0, 0, 0, 0))
        self.assertEqual(len(self.events(b)), 3)

    def test_group_conversations_are_not_restored_as_one_person(self):
        import sqlite3
        a = self.home("a")
        c = sqlite3.connect(self.db(a))
        c.execute("INSERT INTO threads (accountId, threadId, type, count, unreadCount, chatType) "
                  "VALUES (?, 'group-1', 0, 0, 0, 2)", (SAMPLE_ACCOUNT,))
        c.execute("INSERT INTO text_events (accountId, threadId, eventId, senderId, timestamp, newEvent, message, "
                  "messageType, messageStatus) VALUES (?, 'group-1', 'g1', '+1555010005', "
                  "'2024-03-02T10:00:00.000Z', 0, 'hi all', 0, 0)", (SAMPLE_ACCOUNT,))
        c.commit()
        c.close()
        out = os.path.join(self.tmp.name, "backup.tar")
        self.run_cli(a, "backup", "--out", out, "--parts", "messages")
        b = self.home("b", events=[], photo=None)
        code, res = self.run_cli(b, "restore", out, "--yes")
        self.assertEqual((code, res["messages"]["texts"], res["messages"]["group_threads_skipped"]), (0, 2, 1))
        self.assertNotIn("group-1", [e[1] for e in self.events(b)])

    def test_restore_without_yes_changes_nothing(self):
        out = os.path.join(self.tmp.name, "backup.tar")
        self.run_cli(self.home("a"), "backup", "--out", out, "--parts", "messages,files")
        b = self.home("b", events=[], photo=None)
        before = digest(self.db(b))
        code, res = self.run_cli(b, "restore", out)
        self.assertEqual(code, 0)
        self.assertEqual((res["dry_run"], res["messages"]["texts"], res["files"]["files"]), (True, 2, 1))
        self.assertEqual(digest(self.db(b)), before)
        self.assertFalse(os.path.exists(os.path.join(b, "Pictures")))

    def test_import_android_twice_then_undo(self):
        h = self.home("a")
        before = self.events(h)
        code, res = self.run_cli(h, "import-android", ANDROID)
        self.assertEqual((code, res["dry_run"], res["found"]["texts"], res["texts"]), (0, True, 5, 4))
        self.assertEqual(self.events(h), before)
        code, res = self.run_cli(h, "import-android", ANDROID, "--yes")
        self.assertEqual((code, res["texts"], res["threads"]), (0, 4, 2))   # "Hello" from +1555010001 was already there
        import_id = res["id"]
        self.assertEqual(len(self.events(h)), len(before) + 4)
        code, res = self.run_cli(h, "import-android", ANDROID, "--yes")
        self.assertEqual((code, res["texts"]), (0, 0))
        code, res = self.run_cli(h, "undo", import_id)
        self.assertEqual((code, res["removed"]), (0, 4))
        self.assertEqual(self.events(h), before)
        self.assertFalse(os.path.exists(os.path.join(h, ".local", "share", "history-service", "attachments", "utbackup", import_id)))

    def test_imported_mms_picture_lands_in_history_attachments(self):
        h = self.home("a", events=[])
        self.run_cli(h, "import-android", ANDROID, "--yes")
        att = [a for e in history.read_events(self.db(h)) for a in e["attachments"]]
        self.assertEqual(len(att), 1)
        root = os.path.join(h, ".local", "share", "history-service", "attachments", "utbackup")
        self.assertTrue(att[0]["file"].startswith(root))
        self.assertEqual(os.path.getsize(att[0]["file"]), 239)       # the 96x96 test PNG
        self.assertEqual(sum(len(fs) for _, _, fs in os.walk(root)), 1)   # pictures of skipped messages aren't left behind

    def test_apps_keep_current_data(self):
        a = self.home("a")
        os.makedirs(os.path.join(a, ".config", "notes.ubports"))
        with open(os.path.join(a, ".config", "notes.ubports", "conf"), "w") as f:
            f.write("old")
        out = os.path.join(self.tmp.name, "backup.tar")
        self.run_cli(a, "backup", "--out", out, "--parts", "apps")
        b = self.home("b", events=[], photo=None)
        os.makedirs(os.path.join(b, ".config", "notes.ubports"))
        with open(os.path.join(b, ".config", "notes.ubports", "conf"), "w") as f:
            f.write("new")
        code, res = self.run_cli(b, "restore", out, "--yes")
        self.assertEqual(res["apps"]["kept"], ["notes.ubports"])
        with open(os.path.join(b, ".config", "notes.ubports", "conf")) as f:
            self.assertEqual(f.read(), "new")

    def test_bad_input(self):
        h = self.home("a")
        junk = os.path.join(self.tmp.name, "junk.tar")
        with open(junk, "wb") as f:
            f.write(b"not a tar at all")
        self.assertEqual(self.run_cli(h, "restore", junk)[0], 2)
        self.assertEqual(self.run_cli(h, "undo", "../../etc")[0], 2)
        out = os.path.join(self.tmp.name, "exists.tar")
        shutil.copy(junk, out)
        self.assertEqual(self.run_cli(h, "backup", "--out", out)[0], 2)      # never overwrites

    def test_inspect(self):
        out = os.path.join(self.tmp.name, "backup.tar")
        self.run_cli(self.home("a"), "backup", "--out", out, "--parts", "messages")
        code, res = self.run_cli(self.home("b"), "inspect", out)
        self.assertEqual((code, res["damaged"], res["parts"]["messages"]["texts"]), (0, [], 2))


if __name__ == "__main__":
    unittest.main()
