#!/usr/bin/env bash
set -euo pipefail

if (( EUID == 0 )); then
    [[ $0 == /usr/local/bin/orb-admin && -f /data/options.json ]]
    [[ -S ${SUPERVISOR_SOCKET:?} && -f /config/configuration.yaml && -w /config ]]
    find /data -mindepth 1 -maxdepth 1 ! -name options.json -exec rm -rf -- {} +
    ln -sfn "$SUPERVISOR_SOCKET" /run/amp-supervisor.sock
    exec setpriv --reuid=user --regid=user --init-groups --reset-env "$0"
fi

IFS= read -r -t 90 ORB_TOKEN
[[ -n $ORB_TOKEN ]]
export ORB_TOKEN
exec /usr/local/bin/amp orb bootstrap </dev/null
