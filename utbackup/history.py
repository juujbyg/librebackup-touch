"""Messages and calls: read and merge the history-service database.

Works on the database file with the same SQL the history service runs; its
triggers keep the conversation counts. Only schema version 21 (Ubuntu Touch
24.04) is accepted. Merging only adds: events already present (same person,
sender, second and text or call length) are skipped, so importing twice adds
nothing. After writing to the live database the service must be restarted
(live.restart_history), because it caches conversations.
"""
import collections
import hashlib
import re
import sqlite3

SCHEMA_VERSION = 21
DEFAULT_ACCOUNT = "ofono/ofono/ril_0"
TEXT, VOICE = 0, 1
CONTACT_CHAT = 1
INFORMATION = 2        # messageType of service notices ("x joined"), not messages

MergeResult = collections.namedtuple("MergeResult", "threads texts calls skipped added")


class HistoryError(Exception):
    pass


_PHONE = re.compile(r"^\+?[0-9 ()./-]+$")


def clean_number(s):
    """'+1 555-010 001' -> '+1555010001'; anything that isn't a number stays as it is."""
    s = (s or "").strip()
    if _PHONE.match(s) and any(ch.isdigit() for ch in s):
        return ("+" if s.startswith("+") else "") + re.sub(r"[^0-9]", "", s)
    return s


def number_key(s):
    """Key that matches one person written in different ways: the last 9 digits."""
    s = (s or "").strip()
    if _PHONE.match(s) and any(ch.isdigit() for ch in s):
        return re.sub(r"[^0-9]", "", s)[-9:]
    return s.lower()


def _sender_key(sender):
    return "self" if sender == "self" else number_key(sender)


def _identity(kind, thread, sender, timestamp, payload):
    return (kind, number_key(thread), _sender_key(sender), (timestamp or "")[:19], payload)


def _connect(db_path, readonly=False):
    if readonly:
        conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
    else:
        conn = sqlite3.connect(db_path, isolation_level=None)
    conn.execute("PRAGMA busy_timeout = 10000")
    try:
        conn.execute("PRAGMA trusted_schema = OFF")     # SQL stored in a database file runs with no extra powers
    except sqlite3.Error:
        pass
    return conn


TABLES = ("schema_version", "threads", "thread_participants", "text_events", "voice_events", "text_event_attachments")


def check_schema(conn):
    """Refuses anything but the history service's own layout (a backup's database may come from anywhere)."""
    kinds = dict(conn.execute("SELECT name, type FROM sqlite_master WHERE name IN (%s)" % ",".join("?" * len(TABLES)), TABLES))
    if any(kinds.get(t) != "table" for t in TABLES):
        raise HistoryError("not a history database (tables missing or replaced)")
    try:
        version = conn.execute("SELECT version FROM schema_version").fetchone()
    except sqlite3.Error as e:
        raise HistoryError("not a history database: %s" % e)
    if not version or version[0] != SCHEMA_VERSION:
        raise HistoryError("unsupported history database version %s" % (version[0] if version else "none"))


def read_events(db_path):
    """Every message and call in the database, as event dicts."""
    conn = _connect(db_path, readonly=True)
    try:
        check_schema(conn)
        attachments = collections.defaultdict(list)
        for thread, event_id, att_id, ctype, path in conn.execute(
                "SELECT threadId, eventId, attachmentId, contentType, filePath FROM text_event_attachments"):
            attachments[(thread, event_id)].append({"id": att_id, "content_type": ctype, "file": path})
        for thread, event_id, sender, ts, message, status, read_ts, subject in conn.execute(
                "SELECT threadId, eventId, senderId, timestamp, message, messageStatus, readTimestamp, subject "
                "FROM text_events WHERE messageType != ?", (INFORMATION,)):
            yield {"kind": "text", "thread": thread, "event_id": event_id, "sender": sender, "timestamp": ts,
                   "read_timestamp": read_ts, "message": message, "status": status, "subject": subject,
                   "attachments": attachments.get((thread, event_id), [])}
        for thread, event_id, sender, ts, duration, missed in conn.execute(
                "SELECT threadId, eventId, senderId, timestamp, duration, missed FROM voice_events"):
            yield {"kind": "call", "thread": thread, "event_id": event_id, "sender": sender, "timestamp": ts,
                   "duration": int(duration or 0), "missed": bool(missed)}
    finally:
        conn.close()


def group_threads(db_path):
    """Conversations that aren't with one person (group MMS, chat rooms): merge_events can't recreate them."""
    conn = _connect(db_path, readonly=True)
    try:
        return {r[0] for r in conn.execute("SELECT DISTINCT threadId FROM threads WHERE chatType != ?", (CONTACT_CHAT,))}
    finally:
        conn.close()


def phone_account(db_path):
    conn = _connect(db_path, readonly=True)
    try:
        row = conn.execute("SELECT accountId FROM threads GROUP BY accountId ORDER BY count(*) DESC LIMIT 1").fetchone()
        return row[0] if row else DEFAULT_ACCOUNT
    finally:
        conn.close()


def _update_last_event(conn, account, thread, ttype):
    table = "text_events" if ttype == TEXT else "voice_events"
    row = conn.execute("SELECT eventId, timestamp FROM %s WHERE accountId = ? AND threadId = ? "
                       "ORDER BY timestamp DESC LIMIT 1" % table, (account, thread)).fetchone()
    conn.execute("UPDATE threads SET lastEventId = ?, lastEventTimestamp = ? "
                 "WHERE accountId = ? AND threadId = ? AND type = ?",
                 (row[0] if row else None, row[1] if row else None, account, thread, ttype))


def merge_events(db_path, events, account):
    """Adds the events that aren't there yet, in one transaction."""
    conn = _connect(db_path)
    try:
        check_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        threads = {}       # (type, number key) -> threadId
        for thread, ttype in conn.execute("SELECT threadId, type FROM threads WHERE accountId = ?", (account,)):
            threads.setdefault((ttype, number_key(thread)), thread)
        seen, ids = set(), set()
        for thread, event_id, sender, ts, message in conn.execute(
                "SELECT threadId, eventId, senderId, timestamp, message FROM text_events WHERE accountId = ?", (account,)):
            seen.add(_identity("text", thread, sender, ts, message))
            ids.add((TEXT, thread, event_id))
        for thread, event_id, sender, ts, duration, missed in conn.execute(
                "SELECT threadId, eventId, senderId, timestamp, duration, missed FROM voice_events WHERE accountId = ?", (account,)):
            seen.add(_identity("call", thread, sender, ts, (int(duration or 0), bool(missed))))
            ids.add((VOICE, thread, event_id))

        new_threads = texts = calls = skipped = 0
        added, touched = [], set()
        for ev in events:
            kind = ev["kind"]
            ttype = TEXT if kind == "text" else VOICE
            payload = ev["message"] if kind == "text" else (int(ev["duration"]), bool(ev["missed"]))
            ident = _identity(kind, ev["thread"], ev["sender"], ev["timestamp"], payload)
            if ident in seen:
                skipped += 1
                continue
            seen.add(ident)
            key = (ttype, number_key(ev["thread"]))
            thread = threads.get(key)
            if thread is None:
                thread = clean_number(ev["thread"])
                conn.execute("INSERT INTO threads (accountId, threadId, type, lastEventId, lastEventTimestamp, "
                             "count, unreadCount, chatType) VALUES (?, ?, ?, NULL, NULL, 0, 0, ?)",
                             (account, thread, ttype, CONTACT_CHAT))
                conn.execute("INSERT INTO thread_participants (accountId, threadId, type, participantId, "
                             "normalizedId, alias, state, roles) VALUES (?, ?, ?, ?, ?, NULL, 0, 0)",
                             (account, thread, ttype, thread, thread))
                threads[key] = thread
                new_threads += 1
            event_id = ev["event_id"]
            if not event_id or (ttype, thread, event_id) in ids:
                event_id = "utbackup-" + hashlib.sha1(repr(ident).encode("utf-8")).hexdigest()[:16]
            ids.add((ttype, thread, event_id))
            sender = ev["sender"] if ev["sender"] == "self" else clean_number(ev["sender"])
            if kind == "text":
                attachments = ev.get("attachments") or []
                conn.execute("INSERT INTO text_events (accountId, threadId, eventId, senderId, timestamp, newEvent, "
                             "message, messageType, messageStatus, readTimestamp, subject, informationType, sentTime) "
                             "VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, 0, ?)",
                             (account, thread, event_id, sender, ev["timestamp"], ev["message"],
                              1 if attachments else 0, int(ev.get("status") or 0), ev.get("read_timestamp"),
                              ev.get("subject"), ev["timestamp"]))
                for att in attachments:
                    conn.execute("INSERT INTO text_event_attachments (accountId, threadId, eventId, attachmentId, "
                                 "contentType, filePath, status) VALUES (?, ?, ?, ?, ?, ?, 0)",
                                 (account, thread, event_id, att["id"], att["content_type"], att["file"]))
                texts += 1
            else:
                conn.execute("INSERT INTO voice_events (accountId, threadId, eventId, senderId, timestamp, newEvent, "
                             "duration, missed, remoteParticipant) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)",
                             (account, thread, event_id, sender, ev["timestamp"], int(ev["duration"]),
                              1 if ev["missed"] else 0, thread))
                calls += 1
            added.append((kind, thread, event_id))
            touched.add((thread, ttype))
        for thread, ttype in touched:
            _update_last_event(conn, account, thread, ttype)
        conn.execute("COMMIT")
        return MergeResult(new_threads, texts, calls, skipped, added)
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def remove_events(db_path, account, added):
    """Undoes a merge: deletes exactly the listed events, and conversations left empty."""
    conn = _connect(db_path)
    try:
        check_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        removed, touched = 0, set()
        for kind, thread, event_id in added:
            if kind == "text":
                conn.execute("DELETE FROM text_event_attachments WHERE accountId = ? AND threadId = ? AND eventId = ?",
                             (account, thread, event_id))
                cur = conn.execute("DELETE FROM text_events WHERE accountId = ? AND threadId = ? AND eventId = ?",
                                   (account, thread, event_id))
                touched.add((thread, TEXT))
            else:
                cur = conn.execute("DELETE FROM voice_events WHERE accountId = ? AND threadId = ? AND eventId = ?",
                                   (account, thread, event_id))
                touched.add((thread, VOICE))
            removed += cur.rowcount
        for thread, ttype in touched:
            table = "text_events" if ttype == TEXT else "voice_events"
            left = conn.execute("SELECT count(*) FROM %s WHERE accountId = ? AND threadId = ?" % table,
                                (account, thread)).fetchone()[0]
            if left == 0:
                conn.execute("DELETE FROM threads WHERE accountId = ? AND threadId = ? AND type = ?",
                             (account, thread, ttype))
            else:
                _update_last_event(conn, account, thread, ttype)
        conn.execute("COMMIT")
        return removed
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
