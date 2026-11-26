import os
import sqlite3
import tempfile
import unittest

from helpers import SAMPLE_ACCOUNT, new_history_db
from utbackup import history

ACC = SAMPLE_ACCOUNT


def text(thread, event_id, sender, ts, message, read_ts=None, status=0):
    return {"kind": "text", "thread": thread, "event_id": event_id, "sender": sender, "timestamp": ts,
            "read_timestamp": read_ts, "message": message, "status": status, "subject": None, "attachments": []}


def call(thread, event_id, sender, ts, duration, missed):
    return {"kind": "call", "thread": thread, "event_id": event_id, "sender": sender, "timestamp": ts,
            "duration": duration, "missed": missed}


SAMPLE = [
    text("+1555010001", "e1", "+1555010001", "2024-03-01T10:00:00.000Z", "Hello", "2024-03-01T10:01:00.000Z"),
    text("+1555010001", "e2", "self", "2024-03-01T10:02:00.000Z", "Ça va", None, 4),
    call("+1555010002", "c1", "+1555010002", "2024-03-01T11:00:00.000Z", 0, True),
]


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = new_history_db(os.path.join(self.tmp.name, "history.sqlite"))

    def tearDown(self):
        self.tmp.cleanup()

    def q(self, sql, *args):
        c = sqlite3.connect(self.db)
        try:
            return c.execute(sql, args).fetchall()
        finally:
            c.close()

    def test_round_trip(self):
        r = history.merge_events(self.db, SAMPLE, ACC)
        self.assertEqual((r.threads, r.texts, r.calls, r.skipped), (2, 2, 1, 0))
        got = sorted(history.read_events(self.db), key=lambda e: e["event_id"])
        want = sorted(SAMPLE, key=lambda e: e["event_id"])
        self.assertEqual(got, want)
        self.assertEqual(self.q("select threadId, type, count, chatType from threads order by type"),
                         [("+1555010001", 0, 2, 1), ("+1555010002", 1, 1, 1)])
        self.assertEqual(self.q("select count(*) from thread_participants where participantId = threadId and normalizedId = threadId"), [(2,)])
        self.assertEqual(self.q("select lastEventId, lastEventTimestamp from threads where type = 0"),
                         [("e2", "2024-03-01T10:02:00.000Z")])

    def test_merge_twice_adds_nothing(self):
        history.merge_events(self.db, SAMPLE, ACC)
        r = history.merge_events(self.db, SAMPLE, ACC)
        self.assertEqual((r.threads, r.texts, r.calls, r.skipped), (0, 0, 0, 3))
        self.assertEqual(self.q("select count(*) from text_events"), [(2,)])

    def test_same_person_different_format(self):
        history.merge_events(self.db, [text("555010001", "a", "555010001", "2024-01-01T00:00:00.000Z", "old")], ACC)
        r = history.merge_events(self.db, [text("+1 555 010 001", "b", "+1 555 010 001", "2024-03-01T10:00:00.000Z", "new")], ACC)
        self.assertEqual((r.threads, r.texts), (0, 1))
        self.assertEqual(self.q("select threadId from threads where type = 0"), [("555010001",)])
        self.assertEqual(self.q("select threadId from text_events order by timestamp"), [("555010001",), ("555010001",)])

    def test_duplicate_without_event_id(self):
        a = text("+1555010001", "android-1", "+1555010001", "2024-03-01T10:00:00.000Z", "Hello")
        b = dict(a, event_id="android-2")
        r = history.merge_events(self.db, [a, b], ACC)
        self.assertEqual((r.texts, r.skipped), (1, 1))

    def test_unsupported_schema(self):
        c = sqlite3.connect(self.db)
        c.execute("update schema_version set version = 20")
        c.commit()
        c.close()
        with self.assertRaises(history.HistoryError):
            history.merge_events(self.db, SAMPLE, ACC)

    def test_remove_undoes_merge(self):
        r = history.merge_events(self.db, SAMPLE, ACC)
        self.assertEqual(history.remove_events(self.db, ACC, r.added), 3)
        self.assertEqual(self.q("select count(*) from text_events"), [(0,)])
        self.assertEqual(self.q("select count(*) from voice_events"), [(0,)])
        self.assertEqual(self.q("select count(*) from threads"), [(0,)])          # threads it created go too
        self.assertEqual(self.q("select count(*) from thread_participants"), [(0,)])

    def test_number_key(self):
        self.assertEqual(history.number_key("+1 555 010 001"), "555010001")
        self.assertEqual(history.number_key("001555010001"), "555010001")
        self.assertEqual(history.number_key("InfoSMS"), "infosms")

    def test_phone_account(self):
        self.assertEqual(history.phone_account(self.db), "ofono/ofono/ril_0")
        history.merge_events(self.db, SAMPLE, "ofono/ofono/ril_1")
        self.assertEqual(history.phone_account(self.db), "ofono/ofono/ril_1")


if __name__ == "__main__":
    unittest.main()
