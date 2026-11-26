import os
import stat
import tempfile
import unittest

import helpers  # noqa: F401  (puts the repo on the import path)
from utbackup import android, toandroid
from test_history import SAMPLE, call, text


def picture(thread, event_id, sender, ts, message, path):
    ev = text(thread, event_id, sender, ts, message, ts if sender == "self" else None, 4 if sender == "self" else 0)
    ev["attachments"] = [{"id": "p0", "content_type": "image/jpeg", "file": path}]
    return ev


def read(path):
    with open(path, "rb") as f:
        return f.read()


def essentials(events):
    """What must survive the trip, whatever ids or read times each side makes up."""
    out = []
    for e in events:
        if e["kind"] == "text":
            out.append(("text", e["thread"], e["sender"], e["timestamp"], e["message"], e["status"] in (1, 4, 5),
                        e["sender"] == "self" or e["read_timestamp"] is not None,    # sent counts as read
                        [read(a["file"]) for a in e["attachments"]]))
        else:
            out.append(("call", e["thread"], e["sender"], e["timestamp"], e["duration"], e["missed"]))
    return sorted(out, key=repr)


class ToAndroidTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "attachments")
        os.makedirs(os.path.join(self.root, "t"))
        self.jpg = os.path.join(self.root, "t", "0.jpg")
        with open(self.jpg, "wb") as f:
            f.write(b"\xff\xd8\xff\xe0 fake jpeg \x00\x01\x02")
        self.sms = os.path.join(self.tmp.name, "sms.xml")
        self.calls = os.path.join(self.tmp.name, "calls.xml")

    def export(self, events, groups=()):
        return toandroid.write_android(events, self.sms, self.calls, self.root, set(groups))

    def read_back(self):
        got = []
        for path in (self.sms, self.calls):
            got += android.read_android_xml(path, os.path.join(self.tmp.name, "in"))
        return got

    def test_round_trip_through_the_importer(self):
        events = SAMPLE + [
            picture("+1555010003", "m1", "+1555010003", "2024-03-02T09:30:00.000Z", "Mira", self.jpg),
            picture("+1555010003", "m2", "self", "2024-03-02T09:31:00.000Z", "", self.jpg),
            call("+1555010004", "c2", "self", "2024-03-02T12:00:00.000Z", 75, False),
            call("+1555010004", "c3", "+1555010004", "2024-03-02T12:05:00.000Z", 12, False),
        ]
        res = self.export(events)
        self.assertEqual((res["texts"], res["calls"], res["skipped"]), (4, 3, 0))
        want = essentials(events)
        got = essentials(self.read_back())
        self.assertEqual(got, want)

    def test_awkward_text_survives(self):
        body = 'a "quote" & <tag> \'x\'\nnew line\ttab, émoji 🙂, control\x01char'
        self.export([text("+1555010001", "e9", "+1555010001", "2024-03-01T10:00:00.000Z", body)])
        [ev] = self.read_back()
        self.assertEqual(ev["message"], body.replace("\x01", ""))

    def test_other_timestamp_forms(self):
        self.export([text("+1555010001", "a", "+1555010001", "2024-03-01T10:00:00Z", "x"),
                     text("+1555010001", "b", "+1555010001", "2024-03-01T11:00:00.000+01:00", "y")])
        self.assertEqual(sorted(e["timestamp"] for e in self.read_back()),
                         ["2024-03-01T10:00:00.000Z", "2024-03-01T10:00:00.000Z"])

    def test_group_conversations_are_counted_not_written(self):
        res = self.export(SAMPLE + [text("group-1", "g1", "+1555010009", "2024-03-01T10:00:00.000Z", "hi")],
                          groups={"group-1"})
        self.assertEqual((res["texts"], res["group_skipped"]), (2, 1))
        self.assertEqual(len([e for e in self.read_back() if e["kind"] == "text"]), 2)

    def test_pictures_only_from_the_attachments_folder(self):
        outside = os.path.join(self.tmp.name, "secret.jpg")
        with open(outside, "wb") as f:
            f.write(b"not yours")
        res = self.export([picture("+1555010003", "m1", "+1555010003", "2024-03-02T09:30:00.000Z", "a", outside),
                           picture("+1555010003", "m2", "+1555010003", "2024-03-02T09:31:00.000Z", "b",
                                   os.path.join(self.root, "t", "gone.jpg"))])
        self.assertEqual(res["attachments_missing"], 2)
        self.assertEqual(sorted((e["message"], e["attachments"]) for e in self.read_back()), [("a", []), ("b", [])])
        with open(self.sms, encoding="utf-8") as f:
            self.assertNotIn("bm90IHlvdXJz", f.read())          # base64 of the outside file

    def test_bad_timestamp_is_skipped(self):
        res = self.export([text("+1555010001", "a", "+1555010001", "yesterday", "x")] + SAMPLE)
        self.assertEqual((res["texts"], res["skipped"]), (2, 1))

    def test_count_attribute_matches(self):
        self.export(SAMPLE)
        with open(self.sms, encoding="utf-8") as f:
            head = f.read(300)
        self.assertIn('<smses count="2"', head)
        with open(self.calls, encoding="utf-8") as f:
            self.assertIn('<calls count="1"', f.read(300))

    @unittest.skipUnless(os.name == "posix", "file modes")
    def test_files_are_owner_only(self):
        self.export(SAMPLE)
        for p in (self.sms, self.calls):
            self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)
        self.assertFalse(os.path.exists(self.sms + ".part"))


if __name__ == "__main__":
    unittest.main()
