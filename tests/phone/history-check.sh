#!/bin/sh
# Root, on the phone, from the engine's folder under /home/phablet (e.g. /home/phablet/utb-test).
# Builds a messages database from the Android test files and reads every event back
# through a throwaway lomiri-history-daemon on a private bus; then lists anything left running.
cd "$(dirname "$0")/../.."
runuser -u phablet -- env -u DBUS_SESSION_BUS_ADDRESS -u XDG_RUNTIME_DIR timeout -s KILL 300 \
  setsid python3 -I tests/phone/isolated.py --history -- python3 -I tests/phone/history-inner.py 2>&1 \
  | grep -E "^(import|in the file|daemon read|history-check|isolation|exit|Traceback|  File|[A-Za-z.]*Error)"
left=0
for p in $(pgrep -u phablet); do
  tr "\0" "\n" < /proc/$p/environ 2>/dev/null | grep -q "utb-iso\." && { echo "leftover $p $(cat /proc/$p/comm)"; left=$((left+1)); }
done
echo "leftovers $left"
echo "telepathy-ofono processes: $(pgrep -c telepathy-ofono)"
