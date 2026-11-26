"""The backup file: a plain tar with manifest.json written last.

A backup is written to "<name>.part" and renamed when the manifest is in, so a
backup cut short (battery, full disk) is never mistaken for a whole one. The
manifest lists every file with its size and SHA-256. Restoring copies only
plain files listed there, only under the chosen part's folder, never over an
existing file: a different file with the same name gets " (restored)".
"""
import datetime
import hashlib
import json
import os
import tarfile

FORMAT = 1
MANIFEST = "manifest.json"
MAX_MANIFEST = 64 * 2**20
COPY = 1024 * 1024


class ArchiveError(Exception):
    pass


class _Hashing:
    """File wrapper that hashes what tarfile reads through it."""

    def __init__(self, f):
        self.f, self.sha = f, hashlib.sha256()

    def read(self, n=-1):
        data = self.f.read(n)
        self.sha.update(data)
        return data


def safe_name(name):
    if not name or name.startswith("/") or "\\" in name or "\0" in name:
        return False
    return all(part not in ("", ".", "..") for part in name.split("/"))


class ArchiveWriter:
    def __init__(self, path):
        self.path = path
        self.files = {}
        self.done = 0               # bytes written so far
        self.on_progress = None     # called with self.done after each file
        fd = os.open(path + ".part", os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        self.raw = os.fdopen(fd, "wb")
        self.tar = tarfile.open(fileobj=self.raw, mode="w", format=tarfile.PAX_FORMAT)

    def _advance(self, n):
        self.done += n
        if self.on_progress is not None:
            self.on_progress(self.done)

    def _info(self, arcname, size):
        if not safe_name(arcname) or arcname == MANIFEST or arcname in self.files:
            raise ArchiveError("bad or repeated name in backup: %r" % arcname)
        ti = tarfile.TarInfo(arcname)
        ti.size, ti.mode = size, 0o600
        ti.mtime = int(datetime.datetime.now().timestamp())
        return ti

    def add_file(self, arcname, src_path):
        with open(src_path, "rb") as f:
            st = os.fstat(f.fileno())
            ti = self._info(arcname, st.st_size)
            ti.mtime = int(st.st_mtime)
            h = _Hashing(f)
            self.tar.addfile(ti, h)
        self.files[arcname] = {"size": ti.size, "sha256": h.sha.hexdigest()}
        self._advance(ti.size)

    def add_bytes(self, arcname, data):
        import io
        ti = self._info(arcname, len(data))
        self.tar.addfile(ti, io.BytesIO(data))
        self.files[arcname] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        self._advance(len(data))

    def close(self, info):
        import io
        manifest = {"format": FORMAT, "created": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                    "parts": info, "files": self.files}
        data = json.dumps(manifest, indent=1, sort_keys=True).encode("utf-8")
        ti = tarfile.TarInfo(MANIFEST)
        ti.size, ti.mode = len(data), 0o600
        self.tar.addfile(ti, io.BytesIO(data))
        self.tar.close()
        self.raw.close()
        os.replace(self.path + ".part", self.path)

    def abort(self):
        self.tar.close()
        self.raw.close()
        os.remove(self.path + ".part")


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(COPY), b""):
            h.update(block)
    return h.hexdigest()


def make_dirs(root, rel_parts):
    """Creates root/rel_parts... one folder at a time, refusing any that is a link or not a folder.

    Returns the folder's path, or None when the way there leaves root (a link planted on the phone)."""
    path = root
    for part in rel_parts:
        path = os.path.join(path, part)
        if os.path.islink(path):
            return None
        if not os.path.lexists(path):
            os.mkdir(path)
        elif not os.path.isdir(path):
            return None
    return path


def _candidates(path):
    yield path
    stem, ext = os.path.splitext(path)
    yield "%s (restored)%s" % (stem, ext)
    n = 2
    while True:
        yield "%s (restored %d)%s" % (stem, n, ext)
        n += 1


class Archive:
    def __init__(self, path):
        self.path = path
        self.refused = []
        self.tar = None
        try:
            self.tar = tarfile.open(path, "r:")
            self.members = {}
            for m in self.tar.getmembers():
                self.members.setdefault(m.name, m)
        except (tarfile.TarError, EOFError, OSError) as e:
            if getattr(self, "tar", None) is not None:
                self.tar.close()
            raise ArchiveError("incomplete backup (%s)" % e)
        try:
            self._load_manifest()
        except BaseException:
            self.tar.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _load_manifest(self):
        m = self.members.get(MANIFEST)
        if m is None or not m.isreg():
            raise ArchiveError("incomplete backup (no manifest)")
        if m.size > MAX_MANIFEST:
            raise ArchiveError("not a backup (manifest too large)")
        try:
            self.manifest = json.loads(self.tar.extractfile(m).read())
            files = self.manifest["files"]
            if self.manifest.get("format") != FORMAT or not isinstance(files, dict):
                raise ValueError("format")
        except (ValueError, KeyError, TypeError, tarfile.TarError, EOFError) as e:
            raise ArchiveError("not a backup this version can read (%s)" % e)

    def close(self):
        self.tar.close()

    def _member_ok(self, name):
        m = self.members.get(name)
        meta = self.manifest["files"].get(name)
        return m is not None and m.isreg() and isinstance(meta, dict) and m.size == meta.get("size")

    def verify(self):
        bad = []
        for name, meta in sorted(self.manifest["files"].items()):
            if not self._member_ok(name):
                bad.append(name)
                continue
            h = hashlib.sha256()
            f = self.tar.extractfile(self.members[name])
            for block in iter(lambda: f.read(COPY), b""):
                h.update(block)
            if h.hexdigest() != meta.get("sha256"):
                bad.append(name)
        return bad

    def names(self, part):
        return sorted(n for n in self.manifest["files"] if n.startswith(part + "/"))

    def read_bytes(self, name, limit):
        if not self._member_ok(name) or self.members[name].size > limit:
            raise ArchiveError("%s is missing or too large" % name)
        data = self.tar.extractfile(self.members[name]).read()
        if hashlib.sha256(data).hexdigest() != self.manifest["files"][name].get("sha256"):
            raise ArchiveError("%s is damaged" % name)
        return data

    def extract_one(self, name, out_path):
        """Writes one listed member to out_path (which must not exist), checking its SHA-256."""
        if not safe_name(name) or not self._member_ok(name):
            raise ArchiveError("%s is missing from the backup" % name)
        h = hashlib.sha256()
        src = self.tar.extractfile(self.members[name])
        with open(out_path, "xb") as f:
            for block in iter(lambda: src.read(COPY), b""):
                h.update(block)
                f.write(block)
        if h.hexdigest() != self.manifest["files"][name].get("sha256"):
            os.remove(out_path)
            raise ArchiveError("%s is damaged" % name)

    def extract(self, part, dest_dir):
        """Copies the part's files into dest_dir; returns the paths written.

        Members that aren't safe plain files are skipped and listed in self.refused.
        """
        prefix = part + "/"
        root = os.path.realpath(dest_dir)
        written = []
        names = sorted(set(self.manifest["files"]) | set(self.members))
        for name in names:
            if not (name.startswith(prefix) or name.startswith("/" + prefix)):
                continue
            meta = self.manifest["files"].get(name)
            if not safe_name(name) or not self._member_ok(name):
                self.refused.append(name)
                continue
            rel = name[len(prefix):].split("/")
            os.makedirs(root, exist_ok=True)
            parent = make_dirs(root, rel[:-1])
            if parent is None:
                self.refused.append(name)
                continue
            target = os.path.join(parent, rel[-1])
            out = None
            for cand in _candidates(target):
                if not os.path.lexists(cand):
                    out = cand
                    break
                if os.path.isfile(cand) and not os.path.islink(cand) and _sha256_file(cand) == meta["sha256"]:
                    break          # already there
            if out is None:
                continue
            h = hashlib.sha256()
            src = self.tar.extractfile(self.members[name])
            with open(out, "xb") as f:
                for block in iter(lambda: src.read(COPY), b""):
                    h.update(block)
                    f.write(block)
            if h.hexdigest() != meta["sha256"]:
                os.remove(out)
                self.refused.append(name)
                continue
            written.append(out)
        return written


def open_archive(path):
    return Archive(path)
