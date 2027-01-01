#!/bin/sh
# Gives the data folder to an ordinary user and goes on as that user. An older volume, and the disk of a hosting service,
# belong to root. A container that was started as an ordinary user already (docker run --user) goes straight on.
set -e
if [ "$(id -u)" = 0 ]; then
  [ "$(stat -c %u /data)" = 1000 ] || chown -R 1000:1000 /data
  chmod 700 /data
  exec setpriv --reuid=1000 --regid=1000 --clear-groups "$@"
fi
exec "$@"
