#!/bin/sh
# Assembles the click tree in build/librebackup (engine included) and packs it on the phone:
#   app/build.sh PHONE-IP   -> /home/phablet/librebackup.juujbyg_<version>_all.click on the phone
# Needs root over SSH on the phone; PHONE_KEY picks the SSH key (default: ssh's own choice).
set -e
cd "$(dirname "$0")/.."
IP=${1:-${PHONE_IP:?usage: app/build.sh PHONE-IP}}
KEY="${PHONE_KEY:+-i $PHONE_KEY -o IdentitiesOnly=yes}"
rm -rf build/librebackup && mkdir -p build/librebackup/utbackup
cp app/manifest.json app/librebackup.apparmor app/librebackup.desktop build/librebackup/
cp -r app/qml app/src app/assets build/librebackup/
cp utbackup/*.py build/librebackup/utbackup/
cp LICENSE build/librebackup/ 2>/dev/null || true
find build/librebackup -name __pycache__ -prune -exec rm -rf {} +
find build/librebackup -type f \( -name "*.py" -o -name "*.qml" -o -name "*.js" -o -name "*.json" -o -name "*.desktop" -o -name "*.apparmor" -o -name "*.svg" \) -exec sed -i 's/\r$//' {} +
tar -C build -cf build/librebackup.tar librebackup
scp -q $KEY build/librebackup.tar root@$IP:/tmp/librebackup.tar
ssh -n $KEY root@$IP 'set -e; cd /home/phablet; rm -rf librebackup-src; runuser -u phablet -- mkdir librebackup-src; runuser -u phablet -- tar -C librebackup-src -xf /tmp/librebackup.tar; rm /tmp/librebackup.tar; cd librebackup-src; runuser -u phablet -- click build librebackup 2>&1 | tail -1; mv *.click /home/phablet/ 2>/dev/null; ls -la /home/phablet/librebackup.juujbyg_*_all.click'
