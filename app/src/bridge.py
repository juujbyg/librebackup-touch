"""Between the QML pages and the engine (pyotherside).

pyotherside runs calls one at a time, so every call runs on its own thread
and answers with a "reply" event: (request number, {"ok": True, "result": ...}
or {"ok": False, "error": "..."}). A backup also sends "progress" events
(done bytes, total bytes), at most a few per second.
"""
import os
import sys
import threading
import time

_here = os.path.dirname(os.path.abspath(__file__))
for _root in (os.path.dirname(_here), os.path.dirname(os.path.dirname(_here))):   # the click, or the repo
    if os.path.isdir(os.path.join(_root, "utbackup")) and _root not in sys.path:
        sys.path.insert(0, _root)
        break

import pyotherside  # noqa: E402

from utbackup import api  # noqa: E402


def throttled(send, every=0.25):
    """progress(done, total) that sends at most once per `every` seconds, plus the first and the last."""
    state = {"last": 0.0}

    def report(done, total):
        now = time.monotonic()
        if done >= total or now - state["last"] >= every:
            state["last"] = now
            send("progress", done, total)

    return report


def run(request, name, arguments):
    if name not in api.__all__:
        pyotherside.send("reply", request, {"ok": False, "error": "unknown call"})
        return

    def work():
        try:
            kwargs = {"progress": throttled(pyotherside.send)} if name == "backup" else {}
            reply = {"ok": True, "result": getattr(api, name)(*arguments, **kwargs)}
        except Exception as error:    # shown to the person; nothing else would reach the screen
            reply = {"ok": False, "error": str(error) or type(error).__name__}
        pyotherside.send("reply", request, reply)

    threading.Thread(target=work, daemon=True).start()
