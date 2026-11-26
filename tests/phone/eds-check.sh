#!/bin/sh
# Root, on the phone, from the engine's folder under /home/phablet (e.g. /home/phablet/utb-test).
# Imports the test contacts and calendar into a throwaway address book on a private bus,
# twice, backs them up, and checks the counts; then lists anything left running.
cd "$(dirname "$0")/../.."
runuser -u phablet -- env -u DBUS_SESSION_BUS_ADDRESS -u XDG_RUNTIME_DIR timeout -s KILL 300 \
  setsid python3 -I tests/phone/isolated.py --services Sources5,AddressBook10,Calendar8 -- sh tests/phone/eds-inner.sh 2>&1 \
  | grep -E "^(imported|eds-check|isolation|exit)"
left=0
for p in $(pgrep -u phablet); do
  tr "\0" "\n" < /proc/$p/environ 2>/dev/null | grep -q "utb-iso\." && { echo "leftover $p $(cat /proc/$p/comm)"; left=$((left+1)); }
done
echo "leftovers $left"
