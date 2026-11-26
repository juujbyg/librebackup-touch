"""What a hostile backup file must not be able to do to the phone that restores it."""
import json
import os
import sqlite3
import stat
import tempfile
import unittest

from helpers import SAMPLE_ACCOUNT, new_history_db
from utbackup import api, archive, history, live, ops
from test_history import SAMPLE

POSIX = os.name == "posix"


class HostileBackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(self.tmp.name, "home")
        os.makedirs(os.path.join(self.home, "Documents"))
        env = {"HISTORY_RESTART": "0", "UTBACKUP_APPS": "notes.ubports", "UTBACKUP_HOME": self.home}
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()])

    def live_db(self):
        db = live.paths()["history_db"]
        os.makedirs(os.path.dirname(db), exist_ok=True)
        new_history_db(db)
        return db

    def hostile(self, members, parts, files=()):
        """A well-formed backup holding whatever members the attacker chose."""
        path = os.path.join(self.tmp.name, "hostile.tar")
        w = archive.ArchiveWriter(path)
        for name, data in members.items():
            w.add_bytes(name, data)
        for name, src in files:
            w.add_file(name, src)
        w.close(parts)
        return path

    def exists(self, *rel):
        return os.path.lexists(os.path.join(self.home, *rel))

    def test_files_part_only_reaches_the_media_folders(self):
        path = self.hostile({"files/.config/autostart/evil.desktop": b"[Desktop Entry]\nExec=evil\n",
                             "files/.local/share/applications/evil.desktop": b"x",
                             "files/.bashrc": b"evil",
                             "files/Documents/ok.txt": b"fine"}, {"files": {}})
        ops.restore(path, "files", yes=True)
        self.assertTrue(self.exists("Documents", "ok.txt"))
        self.assertFalse(self.exists(".config"))
        self.assertFalse(self.exists(".local", "share", "applications"))
        self.assertFalse(self.exists(".bashrc"))

    def test_files_preview_counts_only_the_media_folders(self):
        path = self.hostile({"files/.bashrc": b"evil", "files/Documents/ok.txt": b"fine"}, {"files": {}})
        self.assertEqual(ops.restore(path, "files")["files"]["files"], 1)

    def test_apps_part_only_reaches_installed_apps(self):
        path = self.hostile({"apps/config/environment.d/evil.conf": b"LD_PRELOAD=/tmp/evil.so\n",
                             "apps/config/autostart/evil.desktop": b"x",
                             "apps/share/notes.ubports/notes.db": b"notes"}, {"apps": {}})
        res = ops.restore(path, "apps", yes=True)
        self.assertEqual(res["apps"]["apps"], ["notes.ubports"])
        self.assertTrue(self.exists(".local", "share", "notes.ubports", "notes.db"))
        self.assertFalse(self.exists(".config", "environment.d"))
        self.assertFalse(self.exists(".config", "autostart"))

    def backup_db_with(self, attachment_path):
        src = os.path.join(self.tmp.name, "src.sqlite")
        new_history_db(src)
        ev = dict(SAMPLE[0], attachments=[{"id": "a1", "content_type": "image/png", "file": attachment_path}])
        history.merge_events(src, [ev], SAMPLE_ACCOUNT)
        return src

    def test_restored_messages_never_point_at_files_outside_the_backup(self):
        db = self.live_db()
        src = self.backup_db_with("/home/phablet/.ssh/id_rsa")
        info = json.dumps({"attachments_root": "/home/phablet/.local/share/history-service/attachments"}).encode()
        path = self.hostile({"messages/info.json": info}, {"messages": {}}, files=[("messages/history.sqlite", src)])
        ops.restore(path, "messages", yes=True)
        conn = sqlite3.connect(db)
        paths = [r[0] for r in conn.execute("SELECT filePath FROM text_event_attachments")]
        texts = conn.execute("SELECT count(*) FROM text_events").fetchone()[0]
        conn.close()
        self.assertEqual(texts, 1)            # the message itself is still restored
        self.assertEqual(paths, [])

    def test_messages_are_not_restored_without_a_database(self):
        src = self.backup_db_with("")
        info = json.dumps({"attachments_root": ""}).encode()
        path = self.hostile({"messages/info.json": info}, {"messages": {}}, files=[("messages/history.sqlite", src)])
        with self.assertRaises(live.LiveError):
            ops.restore(path, "messages", yes=True)
        self.assertFalse(os.path.exists(live.paths()["history_db"]))

    def test_a_backup_database_made_of_views_is_refused(self):
        src = os.path.join(self.tmp.name, "views.sqlite")
        c = sqlite3.connect(src)
        c.executescript("CREATE TABLE schema_version (version int); INSERT INTO schema_version VALUES (21);"
                        "CREATE VIEW text_events AS SELECT 1 AS threadId; CREATE TABLE voice_events (x);"
                        "CREATE TABLE text_event_attachments (x); CREATE TABLE threads (x);")
        c.close()
        with self.assertRaises(history.HistoryError):
            list(history.read_events(src))

    @unittest.skipUnless(POSIX, "symlinks and modes")
    def test_restore_does_not_follow_links_out_of_home(self):
        outside = os.path.join(self.tmp.name, "outside")
        os.makedirs(outside)
        os.symlink(outside, os.path.join(self.home, "Documents", "link"))
        path = self.hostile({"files/Documents/link/sub/evil.txt": b"x"}, {"files": {}})
        ops.restore(path, "files", yes=True)
        self.assertEqual(os.listdir(outside), [])

    @unittest.skipUnless(POSIX, "file modes")
    def test_backups_are_readable_only_by_the_owner(self):
        out = api.backup(["files"])["out"]
        self.assertEqual(stat.S_IMODE(os.stat(out).st_mode) & 0o077, 0)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(out)).st_mode) & 0o077, 0)

    @unittest.skipUnless(POSIX, "file modes")
    def test_safety_copies_and_records_are_private(self):
        db = self.live_db()
        live.safety_copy(db)
        state = live.paths()["state"]
        self.assertEqual(stat.S_IMODE(os.stat(state).st_mode) & 0o077, 0)
        for dirpath, dirs, files in os.walk(state):
            for name in files:
                self.assertEqual(stat.S_IMODE(os.stat(os.path.join(dirpath, name)).st_mode) & 0o077, 0, name)


if __name__ == "__main__":
    unittest.main()
