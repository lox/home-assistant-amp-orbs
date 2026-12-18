#!/usr/bin/env bash
set -euo pipefail

if (( EUID == 0 )); then
    # Supervisor recreates the container but keeps this app's private /data volume.
    [[ $0 == /usr/local/bin/orb-worker ]]
    test -f /data/options.json
    find /data -mindepth 1 -maxdepth 1 ! -name options.json -exec rm -rf -- {} +
    jq -r '.bridge_pin // ""' /data/options.json > /etc/amp-bridge-pin
    exec setpriv --reuid=user --regid=user --init-groups --reset-env "$0"
fi

IFS= read -r -t 90 ORB_TOKEN
[[ -n "$ORB_TOKEN" ]]
export ORB_TOKEN
exec /usr/local/bin/amp orb bootstrap </dev/null
