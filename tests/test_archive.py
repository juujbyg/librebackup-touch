import hashlib
import io
import json
import os
import tarfile
import tempfile
import unittest

import helpers  # noqa: F401  (puts utbackup on the path)
from utbackup import archive


def read(path):
    with open(path, "rb") as f:
        return f.read()


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)        # cleanups run last-in first-out: archives close first
        self.d = self.tmp.name
        self.src = os.path.join(self.d, "photo.jpg")
        with open(self.src, "wb") as f:
            f.write(os.urandom(300_000))
        self.addCleanup(self.close_all)
        self.opened = []

    def open(self, path):
        a = archive.open_archive(path)
        self.opened.append(a)
        return a

    def close_all(self):
        for a in self.opened:
            a.close()

    def build(self):
        path = os.path.join(self.d, "backup.tar")
        w = archive.ArchiveWriter(path)
        w.add_file("files/Pictures/photo.jpg", self.src)
        w.add_bytes("messages/history.sqlite", b"sqlite bytes")
        w.close({"messages": {"texts": 2}})
        return path

    def test_round_trip(self):
        path = self.build()
        self.assertFalse(os.path.exists(path + ".part"))
        a = self.open(path)
        self.assertEqual(a.manifest["format"], 1)
        self.assertEqual(a.manifest["parts"], {"messages": {"texts": 2}})
        self.assertEqual(a.manifest["files"]["files/Pictures/photo.jpg"]["size"], 300_000)
        self.assertEqual(a.verify(), [])
        dest = os.path.join(self.d, "home")
        written = a.extract("files", dest)
        out = os.path.join(dest, "Pictures", "photo.jpg")
        self.assertEqual(written, [out])
        self.assertEqual(read(out), read(self.src))

    def test_interrupted_before_manifest(self):
        path = self.build()
        with tarfile.open(path) as t:
            offset = t.getmember("manifest.json").offset
        with open(path, "r+b") as f:
            f.truncate(offset)
        with self.assertRaisesRegex(archive.ArchiveError, "incomplete backup"):
            archive.open_archive(path)

    def test_cut_in_the_middle(self):
        path = self.build()
        with open(path, "r+b") as f:
            f.truncate(100_000)
        with self.assertRaisesRegex(archive.ArchiveError, "incomplete backup"):
            archive.open_archive(path)

    def test_verify_reports_changed_member(self):
        path = self.build()
        data = bytearray(read(path))
        data[data.index(b"sqlite bytes")] = ord("S")
        with open(path, "wb") as f:
            f.write(bytes(data))
        self.assertEqual(self.open(path).verify(), ["messages/history.sqlite"])

    def test_hostile_members(self):
        path = os.path.join(self.d, "evil.tar")
        files = {}
        with tarfile.open(path, "w", format=tarfile.PAX_FORMAT) as t:
            def add(name, data=b"x", kind=tarfile.REGTYPE, link=""):
                ti = tarfile.TarInfo(name)
                ti.type, ti.linkname, ti.size = kind, link, (len(data) if kind == tarfile.REGTYPE else 0)
                t.addfile(ti, io.BytesIO(data) if kind == tarfile.REGTYPE else None)
                files[name] = {"size": ti.size, "sha256": hashlib.sha256(data if kind == tarfile.REGTYPE else b"").hexdigest()}
            add("files/../evil.txt")
            add("/files/abs.txt")
            add("files/link", kind=tarfile.SYMTYPE, link="/etc/passwd")
            add("files/hard", kind=tarfile.LNKTYPE, link="files/ok.txt")
            add("files/ok.txt", b"fine")
            add("messages/other.txt")
            m = json.dumps({"format": 1, "created": "x", "parts": {}, "files": files}).encode()
            ti = tarfile.TarInfo("manifest.json")
            ti.size = len(m)
            t.addfile(ti, io.BytesIO(m))
        dest = os.path.join(self.d, "home")
        a = self.open(path)
        written = a.extract("files", dest)
        self.assertEqual(written, [os.path.join(dest, "ok.txt")])
        self.assertEqual(sorted(a.refused), ["/files/abs.txt", "files/../evil.txt", "files/hard", "files/link"])
        self.assertFalse(os.path.exists(os.path.join(self.d, "evil.txt")))
        found = [os.path.join(r, f) for r, _, fs in os.walk(self.d) for f in fs]
        self.assertNotIn(os.path.join(self.d, "abs.txt"), found)

    def test_existing_files_kept(self):
        path = self.build()
        dest = os.path.join(self.d, "home")
        os.makedirs(os.path.join(dest, "Pictures"))
        mine = os.path.join(dest, "Pictures", "photo.jpg")
        with open(mine, "wb") as f:
            f.write(b"a different photo")
        a = self.open(path)
        written = a.extract("files", dest)
        self.assertEqual(read(mine), b"a different photo")
        self.assertEqual(written, [os.path.join(dest, "Pictures", "photo (restored).jpg")])
        self.assertEqual(a.extract("files", dest), [])          # same content already there: nothing new


if __name__ == "__main__":
    unittest.main()
