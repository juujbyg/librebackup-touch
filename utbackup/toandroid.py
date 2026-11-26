"""Export to Android: the XML files of "SMS Backup & Restore".

The reverse of android.py: messages go to one file (<smses>, SMS and picture
messages as MMS), calls to another (<calls>), in the format that app restores
on any Android phone. Pictures are only read from the messages' own
attachments folder, and both files are readable by the owner only.
"""
import base64
import datetime
import os
import re

from utbackup.android import MAX_ATTACHMENT, MEDIA

_BAD_XML = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")
_ESCAPE = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "\n": "&#10;", "\r": "&#13;", "\t": "&#9;"}
_ESCAPED = re.compile('[&<>"\n\r\t]')

SENT, FAILED = "2", "5"                 # SMS types
INBOX, SENT_BOX = "1", "2"              # MMS boxes
CALL_IN, CALL_OUT, CALL_MISSED = "1", "2", "3"
FAILED_STATUS = {2, 3}                  # history-service: temporarily / permanently failed


def _attr(value):
    if value is None:
        return "null"
    return _ESCAPED.sub(lambda m: _ESCAPE[m.group(0)], _BAD_XML.sub("", str(value)))


def _tag(name, attrs, close=True):
    return "<%s %s%s>" % (name, " ".join('%s="%s"' % (k, _attr(v)) for k, v in attrs), " /" if close else "")


def _ms(ts):
    """history-service time text -> milliseconds since 1970, or None."""
    try:
        t = datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=datetime.timezone.utc)
    return int(t.timestamp() * 1000)


def _readable(ms):
    return datetime.datetime.fromtimestamp(ms / 1000).strftime("%d %b %Y %H:%M:%S")


def _inside(path, root):
    try:
        real, base = os.path.realpath(path), os.path.realpath(root)
    except (TypeError, ValueError):
        return False
    return real.startswith(base + os.sep) and os.path.isfile(real) and not os.path.islink(path)


class _File:
    """Writes path.part (owner only) and renames it into place when closed cleanly."""

    def __init__(self, path):
        self.path = path
        fd = os.open(path + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        self.f = os.fdopen(fd, "w", encoding="utf-8", newline="\n")

    def __enter__(self):
        return self.f

    def __exit__(self, kind, *rest):
        self.f.close()
        if kind is None:
            os.replace(self.path + ".part", self.path)
        else:
            os.remove(self.path + ".part")


def _picture_parts(ev, attach_root, stats):
    parts = []
    for a in ev["attachments"]:
        ctype = (a.get("content_type") or "").lower()
        if not ctype.startswith(MEDIA):
            continue
        path = a.get("file") or ""
        if not _inside(path, attach_root) or os.path.getsize(path) > MAX_ATTACHMENT:
            stats["attachments_missing"] += 1
            continue
        with open(path, "rb") as f:
            parts.append((ctype, os.path.basename(path), base64.b64encode(f.read()).decode("ascii")))
    return parts


def _sms(ev, ms):
    outgoing = ev["sender"] == "self"
    kind = (FAILED if ev["status"] in FAILED_STATUS else SENT) if outgoing else "1"
    read = "1" if outgoing or ev["read_timestamp"] is not None else "0"
    return _tag("sms", [("protocol", "0"), ("address", ev["thread"]), ("date", ms), ("type", kind),
                        ("subject", ev["subject"]), ("body", ev["message"] or ""), ("toa", None), ("sc_toa", None),
                        ("service_center", None), ("read", read), ("status", "-1"), ("locked", "0"),
                        ("date_sent", "0"), ("readable_date", _readable(ms)), ("contact_name", "(Unknown)")])


def _mms(ev, ms, pictures):
    outgoing = ev["sender"] == "self"
    read = "1" if outgoing or ev["read_timestamp"] is not None else "0"
    out = [_tag("mms", [("date", ms), ("ct_t", "application/vnd.wap.multipart.related"),
                        ("msg_box", SENT_BOX if outgoing else INBOX), ("address", ev["thread"]), ("read", read),
                        ("seen", "1"), ("sub", ev["subject"]), ("m_type", "128" if outgoing else "132"),
                        ("text_only", "0"), ("date_sent", "0"), ("locked", "0"), ("m_id", None),
                        ("readable_date", _readable(ms)), ("contact_name", "(Unknown)")], close=False), "<parts>"]
    seq = 0
    if ev["message"]:
        out.append(_tag("part", [("seq", seq), ("ct", "text/plain"), ("name", None), ("chset", "106"),
                                 ("cl", "text0.txt"), ("text", ev["message"])]))
        seq += 1
    for ctype, name, data in pictures:
        out.append(_tag("part", [("seq", seq), ("ct", ctype), ("name", name), ("chset", None), ("cl", name),
                                 ("text", None), ("data", data)]))
        seq += 1
    me, them = "insert-address-token", ev["thread"]
    sender, to = (me, them) if outgoing else (them, me)
    out += ["</parts>", "<addrs>",
            _tag("addr", [("address", sender), ("type", "137"), ("charset", "106")]),
            _tag("addr", [("address", to), ("type", "151"), ("charset", "106")]), "</addrs>", "</mms>"]
    return "".join(out)


def _call(ev, ms):
    if ev["sender"] == "self":
        kind = CALL_OUT
    else:
        kind = CALL_MISSED if ev["missed"] else CALL_IN
    return _tag("call", [("number", ev["thread"]), ("duration", int(ev["duration"] or 0)), ("date", ms),
                         ("type", kind), ("presentation", "1"), ("readable_date", _readable(ms)),
                         ("contact_name", "(Unknown)")])


def write_android(events, sms_path, calls_path, attach_root, groups=frozenset()):
    """Writes the two files; returns counts. Group conversations are counted and left out."""
    stats = {"texts": 0, "calls": 0, "skipped": 0, "group_skipped": 0, "attachments_missing": 0}
    texts, calls = [], []
    for ev in events:
        if ev["thread"] in groups:
            stats["group_skipped"] += 1
            continue
        ms = _ms(ev["timestamp"])
        if ms is None or ms < 0:
            stats["skipped"] += 1
            continue
        (texts if ev["kind"] == "text" else calls).append((ms, ev))
    texts.sort(key=lambda x: x[0])
    calls.sort(key=lambda x: x[0])
    head = "<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>\n"
    with _File(sms_path) as f:
        f.write(head + '<smses count="%d" backup_set="librebackup">\n' % len(texts))
        for ms, ev in texts:
            pictures = _picture_parts(ev, attach_root, stats) if ev["attachments"] else []
            f.write((_mms(ev, ms, pictures) if pictures else _sms(ev, ms)) + "\n")
        f.write("</smses>\n")
    with _File(calls_path) as f:
        f.write(head + '<calls count="%d" backup_set="librebackup">\n' % len(calls))
        for ms, ev in calls:
            f.write(_call(ev, ms) + "\n")
        f.write("</calls>\n")
    stats["texts"], stats["calls"] = len(texts), len(calls)
    return stats
