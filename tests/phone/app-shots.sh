#!/bin/sh
# Root, phone unlocked. Builds a fake home, runs tests/phone/shots.qml against it in the real
# session (a window shows on the phone), saves pictures in /home/phablet/.cache/lb-shots/out.
# HISTORY_RESTART=0: the real history service is never stopped. Nothing outside the fake home is written.
cd "$(dirname "$0")/../.." || exit 1
DIR=$(pwd)
W=/home/phablet/.cache/lb-shots
rm -rf $W && runuser -u phablet -- mkdir -p $W/out $W/home
runuser -u phablet -- env UTBACKUP_HOME=$W/home HISTORY_RESTART=0 UTBACKUP_APPS=notes.ubports python3 -I -c '
import os, shutil, sys
sys.path[:0] = ["'"$DIR"'", "'"$DIR"'/tests"]
from helpers import new_history_db, SAMPLE_ACCOUNT
from test_history import SAMPLE
from utbackup import api, history
h = os.environ["UTBACKUP_HOME"]
db = h + "/.local/share/history-service/history.sqlite"
os.makedirs(os.path.dirname(db)); new_history_db(db); history.merge_events(db, SAMPLE, SAMPLE_ACCOUNT)
for rel, data in [("Pictures/trip/a.jpg", b"x" * 300000), ("Music/song.mp3", b"y" * 4000000), (".local/share/notes.ubports/n.db", b"z" * 9000)]:
    os.makedirs(os.path.dirname(h + "/" + rel), exist_ok=True); open(h + "/" + rel, "wb").write(data)
b = api.backup(["messages", "files", "apps"])["out"]
shutil.rmtree(h + "/Pictures")
os.makedirs(h + "/Downloads")
shutil.copy("'"$DIR"'/tests/fixtures/android-sms.xml", h + "/Downloads/sms-20240301.xml")
shutil.copy("'"$DIR"'/tests/fixtures/contacts.vcf", h + "/Downloads/contacts.vcf")
shutil.copy("'"$DIR"'/tests/fixtures/contacts.vcf", h + "/Downloads/<b>Bold <u>tags.vcf")   # must show as plain text
open(os.environ["UTBACKUP_HOME"] + "/../paths", "w").write(h + "/Downloads/sms-20240301.xml " + b)
'
set -- $(cat $W/paths)
ENVS=$(runuser -u phablet -- env XDG_RUNTIME_DIR=/run/user/$(id -u phablet) systemctl --user show-environment | grep -E "^(MIR_|QT_|GRID_UNIT|XDG_|DBUS|LANG|WAYLAND|UBUNTU|LOMIRI)" | tr "\n" " ")
runuser -u phablet -- env $ENVS QT_QPA_PLATFORM=ubuntumirclient UTBACKUP_HOME=$W/home HISTORY_RESTART=0 UTBACKUP_APPS=notes.ubports \
  sed -e "s|@OUT@|$W/out|; s|@BACKUP@|$2|; s|@IMPORT@|$1|; s|@APP@|$DIR/app/qml|" "$DIR/tests/phone/shots.qml" > $W/shots.qml
chown phablet $W/shots.qml
runuser -u phablet -- env $ENVS QT_QPA_PLATFORM=ubuntumirclient UTBACKUP_HOME=$W/home HISTORY_RESTART=0 UTBACKUP_APPS=notes.ubports   timeout -s KILL 120 qmlscene $W/shots.qml > $W/log 2>&1
grep -E "SHOT|PHASE|IMPORTS|qml|QML|rror|arning" $W/log | grep -vE "dconf|libertine" | head -40
ls $W/out
