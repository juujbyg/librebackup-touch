"""Runs a command against throwaway phone services. Run as phablet, under setsid.

    python3 -I isolated.py --services AddressBook10,Calendar8,Sources5 [--history] -- cmd args...

A private D-Bus session bus whose service folder holds only the named
evolution-data-server services (and lomiri-history-daemon with --history),
so nothing else (telephony, the real modem) can be started on it. The bus
and every service it starts get a throwaway HOME and XDG folders: services
inherit the bus's environment, not the caller's. At the end the whole process
group is killed. The real address book, calendar and messages database must
keep their modification times; the script exits 3 if one changed.
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

REAL = ["~/.local/share/evolution/addressbook/system/contacts.db",
        "~/.local/share/evolution/calendar/system/calendar.ics",
        "~/.local/share/history-service/history.sqlite"]
SERVICES = "/usr/share/dbus-1/services"


def stamps():
    out = {}
    for p in REAL:
        p = os.path.expanduser(p)
        out[p] = os.stat(p).st_mtime_ns if os.path.exists(p) else None
    return out


def main():
    args = sys.argv[1:]
    sep = args.index("--")
    opts, cmd = args[:sep], args[sep + 1:]
    names = opts[opts.index("--services") + 1].split(",") if "--services" in opts else []
    before = stamps()
    t = tempfile.mkdtemp(prefix="utb-iso.")
    home = os.path.join(t, "home")
    env = dict(os.environ, HOME=home, XDG_DATA_HOME=home + "/.local/share", XDG_CONFIG_HOME=home + "/.config",
               XDG_CACHE_HOME=home + "/.cache", XDG_RUNTIME_DIR=t + "/run", UTBACKUP_HOME=home, HISTORY_RESTART="0",
               DBUS_SESSION_BUS_ADDRESS="unix:path=%s/bus" % t)
    for d in ("services", "run", "home/.local/share", "home/.config", "home/.cache"):
        os.makedirs(os.path.join(t, d), mode=0o700, exist_ok=True)
    for n in names:
        shutil.copy(os.path.join(SERVICES, "org.gnome.evolution.dataserver.%s.service" % n), t + "/services/")
    if "--history" in opts:
        with open(t + "/services/com.lomiri.HistoryService.service", "w") as f:
            f.write("[D-BUS Service]\nName=com.lomiri.HistoryService\nExec=/usr/libexec/lomiri-history-daemon\n")
    with open(t + "/bus.conf", "w") as f:
        f.write('<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" '
                '"http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd"><busconfig><type>session</type>'
                '<listen>unix:path=%s/bus</listen><servicedir>%s/services</servicedir>'
                '<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/>'
                '<allow own="*"/></policy></busconfig>' % (t, t))
    code = 1
    try:
        subprocess.Popen(["dbus-daemon", "--config-file=" + t + "/bus.conf", "--nofork"], env=env)
        for _ in range(50):
            if os.path.exists(t + "/bus"):
                break
            time.sleep(0.1)
        code = subprocess.run(cmd, env=env, timeout=600).returncode
    finally:
        after = stamps()
        changed = [p for p in REAL if before[os.path.expanduser(p)] != after[os.path.expanduser(p)]]
        print("isolation:", "REAL DATA CHANGED " + ",".join(os.path.basename(c) for c in changed) if changed else "real data untouched",
              flush=True)
        sys.stdout.flush()
        shutil.rmtree(t, ignore_errors=True)
        if changed:
            code = 3
        sys.stdout.write("exit %d\n" % code)
        sys.stdout.flush()
        os.killpg(0, signal.SIGKILL)


if __name__ == "__main__":
    main()
