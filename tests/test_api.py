import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from helpers import HERE, SAMPLE_ACCOUNT, new_history_db
from utbackup import android, api, history, live
from test_history import SAMPLE

ANDROID = os.path.join(HERE, "fixtures", "android-sms.xml")


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = h = os.path.join(self.tmp.name, "home")
        old = {k: os.environ.get(k) for k in ("UTBACKUP_HOME", "HISTORY_RESTART", "UTBACKUP_APPS")}
        os.environ.update({"UTBACKUP_HOME": h, "HISTORY_RESTART": "0", "UTBACKUP_APPS": "notes.ubports"})
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in old.items()])
        self.db = os.path.join(h, ".local", "share", "history-service", "history.sqlite")
        os.makedirs(os.path.dirname(self.db))
        new_history_db(self.db)
        history.merge_events(self.db, SAMPLE, SAMPLE_ACCOUNT)
        self.write("Pictures/a.jpg", b"x" * 5000)
        self.write("Music/b.mp3", b"y" * 3000)
        self.write(".local/share/notes.ubports/notes.db", b"z" * 2000)
        self.write("Documents/Backups/old.tar", b"not counted")

    def write(self, rel, data):
        path = os.path.join(self.home, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_sizes(self):
        s = api.sizes()
        self.assertEqual((s["messages"]["texts"], s["messages"]["calls"]), (2, 1))
        self.assertGreater(s["messages"]["bytes"], 0)
        self.assertEqual(s["files"], {"files": 2, "bytes": 8000})
        self.assertEqual(s["apps"], {"apps": 1, "bytes": 2000})
        self.assertIn("available", s["contacts"])

    def test_backup_progress(self):
        seen = []
        res = api.backup(["messages", "files", "apps"], progress=lambda done, total: seen.append((done, total)))
        self.assertTrue(os.path.exists(res["out"]))
        self.assertTrue(os.path.basename(res["out"]).startswith("backup-"))
        self.assertEqual(os.path.dirname(res["out"]), os.path.join(self.home, "Documents", "Backups"))
        self.assertGreater(len(seen), 2)
        self.assertEqual([d for d, _ in seen], sorted(d for d, _ in seen))
        self.assertEqual(seen[-1][0], seen[-1][1])
        self.assertTrue(all(d <= t for d, t in seen))

    def test_list_backups_newest_first(self):
        a = api.backup(["files"])["out"]
        time.sleep(1.1)
        b = api.backup(["files"])["out"]
        self.write("Documents/Backups/cut.tar.part", b"half")
        found = api.list_backups()
        self.assertEqual([x["path"] for x in found if x["name"] != "old.tar"], [b, a])
        self.assertNotIn("cut.tar.part", [x["name"] for x in found])

    def test_restore_preview_then_restore(self):
        out = api.backup(["messages", "files"])["out"]
        shutil.rmtree(os.path.join(self.home, "Pictures"))
        pre = api.preview_restore(out)
        self.assertEqual((pre["dry_run"], pre["files"]["files"], pre["messages"]["texts"]), (True, 1, 0))
        self.assertFalse(os.path.exists(os.path.join(self.home, "Pictures")))
        done = api.restore(out)
        self.assertEqual(done["files"]["files"], 1)
        self.assertTrue(os.path.exists(os.path.join(self.home, "Pictures", "a.jpg")))

    def test_find_imports(self):
        shutil.copy(ANDROID, self.write("Downloads/sms-2024.xml", b""))
        self.write("Downloads/notes.xml", b"<?xml version='1.0'?><html/>")
        self.write("Documents/people.vcf", b"BEGIN:VCARD\r\nFN:x\r\nEND:VCARD\r\n")
        self.write("Documents/sub/cal.ics", b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n")
        self.write("Documents/Backups/inside.vcf", b"BEGIN:VCARD\r\nEND:VCARD\r\n")
        found = {x["name"]: x["kind"] for x in api.find_imports()}
        self.assertEqual(found, {"sms-2024.xml": "android", "people.vcf": "contacts", "cal.ics": "calendar"})

    def test_import_list_and_undo(self):
        pre = api.preview_import(ANDROID, "android")
        self.assertEqual((pre["dry_run"], pre["found"]["texts"], pre["texts"]), (True, 5, 4))
        done = api.run_import(ANDROID, "android")
        self.assertEqual(done["texts"], 4)
        listed = api.list_imports()
        self.assertEqual([(x["id"], x["kind"], x["added"]) for x in listed], [(done["id"], "android", 4)])
        self.assertEqual(api.undo(done["id"])["removed"], 4)
        self.assertEqual(api.list_imports(), [])

    def test_undo_list_skips_restores_that_added_no_messages(self):
        # Undo only takes messages and calls back out, so a restore that only copied a photo back
        # has nothing to undo and must not be offered.
        out = api.backup(["messages", "files"])["out"]
        os.remove(os.path.join(self.home, "Pictures", "a.jpg"))
        done = api.restore(out)
        self.assertEqual(done["files"]["files"], 1)
        self.assertEqual(api.list_imports(), [])

    def test_export_for_android(self):
        # syncevolution only exists on the phone; stand in for it with fixture files.
        def fake(name):
            return lambda path: shutil.copy(os.path.join(HERE, "fixtures", name), path)
        with mock.patch.object(live, "export_vcard", fake("contacts.vcf")),                 mock.patch.object(live, "export_ics", fake("calendar.ics")):
            res = api.export_android(["messages", "contacts", "calendar"])
        self.assertEqual((res["texts"], res["calls"], res["contacts"], res["events"]), (2, 1, 3, 2))
        folder = os.path.join(self.home, res["folder"])
        self.assertEqual(os.path.dirname(folder), os.path.join(self.home, "Documents", "Backups"))
        names = sorted(os.listdir(folder))
        self.assertEqual(names[:2], ["calendar.ics", "calls-%s.xml" % res["stamp"]])
        self.assertEqual(names[2:], ["contacts.vcf", "sms-%s.xml" % res["stamp"]])
        got = list(android.read_android_xml(os.path.join(folder, names[3]), os.path.join(self.tmp.name, "a")))
        self.assertEqual(len(got), 2)
        self.assertEqual([b["name"] for b in api.list_backups()], ["old.tar"])      # the folder is no backup

    def test_export_messages_only(self):
        res = api.export_android(["messages"])
        self.assertEqual(sorted(os.listdir(os.path.join(self.home, res["folder"]))),
                         ["calls-%s.xml" % res["stamp"], "sms-%s.xml" % res["stamp"]])
        self.assertNotIn("contacts", res)

    def test_messages_open_is_false_here(self):
        self.assertFalse(api.messages_open())


if __name__ == "__main__":
    unittest.main()
