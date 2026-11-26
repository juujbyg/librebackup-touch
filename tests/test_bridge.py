import importlib.util
import os
import sys
import threading
import types
import unittest

from helpers import HERE

SENT = []
ARRIVED = threading.Event()


def fake_send(*args):
    SENT.append(args)
    if args[0] == "reply":
        ARRIVED.set()


sys.modules["pyotherside"] = types.SimpleNamespace(send=fake_send)
spec = importlib.util.spec_from_file_location("bridge", os.path.join(os.path.dirname(HERE), "app", "src", "bridge.py"))
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def call(name, args):
    SENT.clear()
    ARRIVED.clear()
    bridge.run(7, name, args)
    assert ARRIVED.wait(10), "no reply"
    return [s for s in SENT if s[0] == "reply"][0]


class BridgeTest(unittest.TestCase):
    def test_ok_reply(self):
        _, request, reply = call("messages_open", [])
        self.assertEqual((request, reply), (7, {"ok": True, "result": False}))

    def test_error_reply(self):
        _, _, reply = call("undo", ["../../etc"])
        self.assertFalse(reply["ok"])
        self.assertIn("bad import id", reply["error"])

    def test_unknown_name_refused(self):
        _, _, reply = call("__import__", ["os"])
        self.assertEqual(reply, {"ok": False, "error": "unknown call"})

    def test_progress_throttled(self):
        sent = []
        report = bridge.throttled(lambda *a: sent.append(a), every=10)
        for i in range(1, 101):
            report(i, 100)
        self.assertEqual(sent[0], ("progress", 1, 100))
        self.assertEqual(sent[-1], ("progress", 100, 100))     # the last one always goes out
        self.assertLess(len(sent), 5)


if __name__ == "__main__":
    unittest.main()
