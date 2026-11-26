import base64
import os
import subprocess
import sys
import tempfile
import unittest

from helpers import HERE
from utbackup import android

SMS = os.path.join(HERE, "fixtures", "android-sms.xml")
CALLS = os.path.join(HERE, "fixtures", "android-calls.xml")


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class AndroidTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.attach = os.path.join(self.tmp.name, "attach")

    def tearDown(self):
        self.tmp.cleanup()

    def texts(self):
        return [e for e in android.read_android_xml(SMS, self.attach)]

    def test_sms(self):
        ev = self.texts()
        first = ev[0]
        self.assertEqual((first["kind"], first["thread"], first["sender"], first["timestamp"], first["message"]),
                         ("text", "+1555010001", "+1555010001", "2024-03-01T10:00:00.000Z", "Hello"))
        self.assertEqual(first["read_timestamp"], "2024-03-01T10:00:00.000Z")
        self.assertEqual((ev[1]["sender"], ev[1]["message"]), ("self", "Ça va\ntout va bien?"))
        self.assertIsNone(ev[2]["read_timestamp"])        # read="0"
        self.assertNotIn("draft, never sent", [e["message"] for e in ev])

    def test_calls(self):
        ev = list(android.read_android_xml(CALLS, self.attach))
        self.assertEqual([(e["kind"], e["sender"], e["duration"], e["missed"]) for e in ev],
                         [("call", "+1555010002", 42, False), ("call", "+1555010002", 0, True),
                          ("call", "self", 120, False), ("call", "+1555010001", 0, True)])
        self.assertEqual(ev[0]["timestamp"], "2024-03-01T11:00:00.000Z")

    def test_mms_text_and_image(self):
        mms = [e for e in self.texts() if e["thread"] == "+1555010003"]
        self.assertEqual([(e["sender"], e["message"]) for e in mms], [("self", "Look at this"), ("+1555010003", "Nice!")])
        att = mms[0]["attachments"]
        self.assertEqual(len(att), 1)
        self.assertEqual(att[0]["content_type"], "image/png")
        self.assertTrue(att[0]["file"].endswith(".png"))
        with open(att[0]["file"], "rb") as f:
            png = f.read()
        # A real picture: Messages showed "Error decoding" for the old fake bytes on the phone.
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(png[12:16], b"IHDR")
        self.assertEqual(png[-8:-4], b"IEND")
        root = os.path.realpath(self.attach)
        self.assertTrue(os.path.realpath(att[0]["file"]).startswith(root + os.sep))   # the name in the file is never used

    def test_group_mms_skipped_and_counted(self):
        stats = {}
        ev = list(android.read_android_xml(SMS, self.attach, stats))
        self.assertNotIn("group chat", [e["message"] for e in ev])
        self.assertEqual(stats, {"group_mms_skipped": 1, "drafts_skipped": 1})

    def test_stable_event_ids(self):
        a = [e["event_id"] for e in self.texts()]
        b = [e["event_id"] for e in self.texts()]
        self.assertEqual(a, b)
        self.assertEqual(len(set(a)), len(a))

    def test_summary(self):
        self.assertEqual(android.summary(self.texts()), {"texts": 5, "calls": 0, "threads": 3})
        self.assertEqual(android.summary(android.read_android_xml(CALLS, self.attach)), {"texts": 0, "calls": 4, "threads": 2})

    def test_hostile_inputs(self):
        d = self.tmp.name
        cases = {
            "laughs": write(os.path.join(d, "laughs.xml"),
                            '<?xml version="1.0"?><!DOCTYPE smses [<!ENTITY a "aaaaaaaaaa">'
                            + "".join('<!ENTITY %s "%s">' % (chr(98 + i), ("&%s;" % chr(97 + i)) * 10) for i in range(9))
                            + ']><smses><sms address="1" date="1" type="1" body="&j;"/></smses>'),
            "external": write(os.path.join(d, "external.xml"),
                              '<?xml version="1.0"?><!DOCTYPE smses [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
                              '<smses><sms address="1" date="1" type="1" body="&x;"/></smses>'),
            "bigbody": write(os.path.join(d, "bigbody.xml"),
                             '<smses><sms address="1" date="1" type="1" body="' + "a" * (2 * 2**20) + '"/></smses>'),
            "truncated": write(os.path.join(d, "truncated.xml"), read_text(SMS)[:1500]),
            "baddate": write(os.path.join(d, "baddate.xml"), '<smses><sms address="1" date="abc" type="1" body="x"/></smses>'),
            "notandroid": write(os.path.join(d, "other.xml"), '<html><body>hi</body></html>'),
        }
        big = os.path.join(d, "bigattach.xml")
        with open(big, "w", encoding="ascii") as f:
            f.write('<smses><mms date="1" msg_box="1" address="+1555010001"><parts>'
                    '<part seq="0" ct="image/jpeg" data="')
            chunk = base64.b64encode(b"\0" * 3 * 2**20).decode()
            for _ in range(20):                   # 60 MiB decoded
                f.write(chunk)
            f.write('"/></parts></mms></smses>')
        cases["bigattach"] = big
        script = os.path.join(HERE, "memcase.py")
        for name, path in cases.items():
            with self.subTest(name):
                out = subprocess.run([sys.executable, "-I", script, path, os.path.join(d, "att-" + name)],
                                     capture_output=True, text=True, timeout=120)
                peak, outcome = out.stdout.split()
                if os.environ.get("UTBACKUP_SHOW"):
                    print(name, peak, outcome)
                self.assertTrue(outcome.startswith("AndroidError:"), outcome + out.stderr[-300:])
                self.assertLess(float(peak), 200)


if __name__ == "__main__":
    unittest.main()
