#!/bin/sh
# Runs inside isolated.py (throwaway address book and calendar). Prints one result line.
cd "$(dirname "$0")/../.."
U="python3 -I bin/utbackup"
F=tests/fixtures
n() { python3 -I -c 'import json,sys; d=json.loads(sys.stdin.read().strip().splitlines()[-1]); print(eval(sys.argv[1], {}, d))' "$1"; }
c1=$($U import-contacts $F/contacts.vcf --yes | n items)
c2=$($U import-contacts $F/contacts.vcf --yes | n items)
e1=$($U import-calendar $F/calendar.ics --yes | n items)
e2=$($U import-calendar $F/calendar.ics --yes | n items)
$U backup --out "$HOME/b.tar" --parts contacts,calendar > "$HOME/b.json"
cb=$(n 'parts["contacts"]["items"]' < "$HOME/b.json")
eb=$(n 'parts["calendar"]["items"]' < "$HOME/b.json")
echo "imported contacts $c1 then $c2, events $e1 then $e2; backup has contacts $cb, events $eb"
[ "$c1 $c2 $e1 $e2 $cb $eb" = "3 0 2 0 3 2" ] && echo "eds-check: PASS" || echo "eds-check: FAIL"
