"""Import from Android: the XML files of "SMS Backup & Restore".

One file holds SMS and MMS (<smses>), another the call log (<calls>). All the
data is in attributes, so the file is streamed with expat and nothing but the
current element is kept. The files come from another device, so they are
treated as hostile: no DOCTYPE or entities at all, a size cap per element,
per message and per attachment, and attachment file names made up here.
"""
import base64
import datetime
import hashlib
import os
import xml.parsers.expat

from utbackup.history import clean_number, number_key

MAX_BODY = 2**20                       # one message's text
MAX_ATTACHMENT = 50 * 2**20            # one decoded attachment
MAX_EVENTS = 1_000_000
MAX_ELEMENT = MAX_ATTACHMENT * 4 // 3 + 2**20   # bytes of one tag (base64 attachment + attributes)
CHUNK = 64 * 1024
MAX_MS = 4_102_444_800_000             # 2100-01-01

EXTENSIONS = {"image/jpeg": "jpg", "image/jpg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp",
              "image/heic": "heic", "audio/amr": "amr", "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/ogg": "ogg",
              "audio/aac": "aac", "video/mp4": "mp4", "video/3gpp": "3gp", "video/webm": "webm"}
MEDIA = ("image/", "audio/", "video/")

SMS_SENT = {"2": 4, "4": 3, "5": 3, "6": 3}     # sent: Accepted; outbox, failed, queued: never left the phone
MISSED_CALLS = {"3", "5", "6"}                   # missed, rejected, blocked
OUTGOING_CALL = "2"
MMS_FROM = "137"


class AndroidError(Exception):
    pass


def _null(v):
    return None if v in (None, "null") else v


def _timestamp(ms):
    try:
        ms = int(ms)
    except (TypeError, ValueError):
        raise AndroidError("bad date %r" % (ms,)[:40])
    if not 0 <= ms < MAX_MS:
        raise AndroidError("date out of range")
    t = datetime.datetime.fromtimestamp(ms // 1000, datetime.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S") + ".%03dZ" % (ms % 1000)


def _event_id(*parts):
    return "android-" + hashlib.sha1("\x1f".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def _check_text(text):
    if text is not None and len(text.encode("utf-8")) > MAX_BODY:
        raise AndroidError("a message is larger than 1 MiB")
    return text


class _Reader:
    def __init__(self, attach_dir, stats):
        self.attach_dir = attach_dir
        self.stats = stats
        self.ready = []
        self.root = None
        self.mms = None
        self.count = 0
        self.mark = 0           # byte offset of the last tag seen
        p = self.parser = xml.parsers.expat.ParserCreate()
        p.SetParamEntityParsing(xml.parsers.expat.XML_PARAM_ENTITY_PARSING_NEVER)
        p.StartDoctypeDeclHandler = self._refuse
        p.EntityDeclHandler = self._refuse
        p.ExternalEntityRefHandler = self._refuse
        p.StartElementHandler = self._start
        p.EndElementHandler = self._end

    def _refuse(self, *args):
        raise AndroidError("the file declares a DOCTYPE or entities, which these files never do")

    def _emit(self, ev):
        self.count += 1
        if self.count > MAX_EVENTS:
            raise AndroidError("more than %d messages and calls" % MAX_EVENTS)
        self.ready.append(ev)

    def _start(self, name, a):
        self.mark = self.parser.CurrentByteIndex
        if self.root is None:
            if name not in ("smses", "calls"):
                raise AndroidError("not an SMS Backup & Restore file")
            self.root = name
        elif name == "sms":
            self._sms(a)
        elif name == "call":
            self._call(a)
        elif name == "mms":
            self._mms_start(a)
        elif name == "part" and self.mms is not None:
            self._part(a)
        elif name == "addr" and self.mms is not None:
            if a.get("type") == MMS_FROM and not self.mms["from"]:
                self.mms["from"] = a.get("address", "")

    def _end(self, name):
        self.mark = self.parser.CurrentByteIndex
        if name == "mms" and self.mms is not None:
            self._mms_end()

    def _sms(self, a):
        kind = a.get("type", "1")
        if kind == "3":
            self.stats["drafts_skipped"] = self.stats.get("drafts_skipped", 0) + 1
            return
        ts = _timestamp(a.get("date"))
        address = clean_number(a.get("address", ""))
        body = _check_text(a.get("body") or "")
        outgoing = kind in SMS_SENT
        self._emit({"kind": "text", "thread": address, "event_id": _event_id("sms", address, ts, kind, body),
                    "sender": "self" if outgoing else address, "timestamp": ts,
                    "read_timestamp": ts if (outgoing or a.get("read") == "1") else None,
                    "message": body, "status": SMS_SENT.get(kind, 0), "subject": _null(a.get("subject")),
                    "attachments": []})

    def _call(self, a):
        ts = _timestamp(a.get("date"))
        number = clean_number(a.get("number", ""))
        kind = a.get("type", "1")
        try:
            duration = max(0, int(a.get("duration") or 0))
        except ValueError:
            raise AndroidError("bad call duration")
        self._emit({"kind": "call", "thread": number, "event_id": _event_id("call", number, ts, kind, duration),
                    "sender": "self" if kind == OUTGOING_CALL else number, "timestamp": ts,
                    "duration": duration, "missed": kind in MISSED_CALLS})

    def _mms_start(self, a):
        ts = _timestamp(a.get("date"))
        address = a.get("address", "")
        group = "~" in address
        address = clean_number(address)
        self.mms = {"ts": ts, "address": address, "group": group, "outgoing": a.get("msg_box") == "2",
                    "read": a.get("read") == "1", "subject": _null(a.get("sub")), "text": [], "attachments": [],
                    "from": "", "id": _event_id("mms", address, ts, a.get("msg_box"), a.get("m_id"))}

    def _part(self, a):
        m = self.mms
        if m["group"]:
            return
        ctype = (a.get("ct") or "").lower()
        if ctype == "text/plain":
            m["text"].append(_check_text(a.get("text") or ""))
        elif ctype.startswith(MEDIA) and a.get("data"):
            data = a["data"]
            if len(data) * 3 // 4 > MAX_ATTACHMENT:
                raise AndroidError("an attachment is larger than 50 MiB")
            try:
                raw = base64.b64decode(data)
            except ValueError:
                raise AndroidError("an attachment is not valid base64")
            folder = os.path.join(self.attach_dir, m["id"])
            os.makedirs(folder, exist_ok=True)
            n = len(m["attachments"])
            path = os.path.join(folder, "%d.%s" % (n, EXTENSIONS.get(ctype, "bin")))
            with open(path, "wb") as f:
                f.write(raw)
            m["attachments"].append({"id": "part%d" % n, "content_type": ctype, "file": path})

    def _mms_end(self):
        m, self.mms = self.mms, None
        if m["group"]:
            self.stats["group_mms_skipped"] = self.stats.get("group_mms_skipped", 0) + 1
            return
        text = _check_text("\n".join(t for t in m["text"] if t))
        if not text and not m["attachments"]:
            return
        sender = "self" if m["outgoing"] else (clean_number(m["from"]) or m["address"])
        self._emit({"kind": "text", "thread": m["address"], "event_id": m["id"], "sender": sender,
                    "timestamp": m["ts"], "read_timestamp": m["ts"] if (m["outgoing"] or m["read"]) else None,
                    "message": text, "status": 4 if m["outgoing"] else 0, "subject": m["subject"],
                    "attachments": m["attachments"]})

    def run(self, f):
        fed = 0
        while True:
            chunk = f.read(CHUNK)
            try:
                self.parser.Parse(chunk, not chunk)
            except xml.parsers.expat.ExpatError as e:
                raise AndroidError("not valid XML (%s)" % xml.parsers.expat.ErrorString(e.code))
            fed += len(chunk)
            if fed - self.mark > MAX_ELEMENT:
                raise AndroidError("an element is too large")
            yield from self.ready
            self.ready.clear()
            if not chunk:
                break
        if self.root is None:
            raise AndroidError("not an SMS Backup & Restore file")


def read_android_xml(path, attach_dir, stats=None):
    """Yields event dicts (see history.py); MMS media go under attach_dir/<event_id>/."""
    reader = _Reader(attach_dir, stats if stats is not None else {})
    with open(path, "rb") as f:
        yield from reader.run(f)


def summary(events):
    texts = calls = 0
    threads = set()
    for ev in events:
        if ev["kind"] == "text":
            texts += 1
        else:
            calls += 1
        threads.add((ev["kind"], number_key(ev["thread"])))
    return {"texts": texts, "calls": calls, "threads": len(threads)}
