#!/bin/sh
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y nano less tmux iproute2 openssh-server curl
install -m755 /tmp/queuectl /usr/local/bin/queuectl
install -m755 /tmp/advanced.sh /usr/local/bin/lab-advanced
install -m644 /tmp/lab-worker.service /tmp/lab-web.service /etc/systemd/system/
install -d /etc/lab-queue /opt/practice /opt/practice/cache /srv/lab-web
install -d -o ubuntu -g ubuntu /var/lib/lab-queue
printf 'serve\n' > /etc/lab-queue/mode
printf 'ready\n' > /opt/practice/health
install -m644 /opt/practice/health /srv/lab-web/health
install -m644 /tmp/events.log /opt/practice/events.log
dd if=/dev/zero of=/opt/practice/cache/preview.bin bs=1024 count=128 status=none
dd if=/dev/zero of=/opt/practice/cache/icon.bin bs=1024 count=4 status=none
u=/home/ubuntu
install -d -m700 -o ubuntu -g ubuntu "$u/.ssh"
key=$(cat /tmp/lab.pub)
grep -qxF "$key" "$u/.ssh/authorized_keys" || printf '%s\n' "$key" >> "$u/.ssh/authorized_keys"
chown ubuntu:ubuntu "$u/.ssh/authorized_keys"
chmod 600 "$u/.ssh/authorized_keys"
systemctl daemon-reload
/usr/local/bin/lab-advanced recover
systemctl enable --now ssh lab-worker lab-web
