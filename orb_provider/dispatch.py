#!/usr/bin/env python3
"""Amp lifecycle hook. Only the sibling worker receives bootstrap input."""

import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import sys
import time


class Supervisor(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(os.environ['SUPERVISOR_SOCKET'])


def request(path, body=None, timeout=40):
    conn = Supervisor('supervisor', timeout=timeout)
    try:
        conn.request('GET' if body is None else 'POST', '/addons/' + path, body)
        response = conn.getresponse()
        if response.status != 200:
            raise SystemExit(f'Supervisor {path}: HTTP {response.status}')
        envelope = json.load(response)
        if envelope['result'] != 'ok':
            raise SystemExit(f'Supervisor rejected {path}')
        return envelope.get('data')
    finally:
        conn.close()


def dispatch(data):
    operation = os.environ['ORB_OPERATION']
    orb = os.environ['ORB_ID']
    if not orb or operation not in ('spawn', 'pause', 'delete'):
        raise SystemExit('Invalid lifecycle request')

    slot = data / 'slot.json'
    owner = json.loads(slot.read_text()) if slot.exists() else {}
    if operation != 'spawn' and owner.get('orb') != orb:
        return  # A late pause/delete must never stop a different thread.

    slug = request('self/info')['slug']
    if not slug.endswith('_orb_provider'):
        raise SystemExit('Unexpected provider slug')
    worker = slug.removesuffix('_orb_provider') + '_orb_worker/'
    if operation != 'spawn':
        # Always allow cleanup, even after a change to the worker permissions.
        request(worker + 'stop', b'')
        slot.unlink()
        return

    info = request(worker + 'info')
    if not info['stdin'] or not info['protected'] or info['hassio_api'] or info['homeassistant_api']:
        raise SystemExit('Expected the protected worker without HA API permissions')
    state = info['state']
    if state not in ('started', 'stopped', 'error'):
        raise SystemExit('Worker unavailable or transitioning')

    token = os.environ['ORB_TOKEN'].encode()
    if not token or b'\n' in token or b'\r' in token:
        raise SystemExit('Invalid bootstrap input')
    job = {'orb': orb, 'digest': hashlib.sha256(token).hexdigest()}
    if state == 'started':
        if owner.get('orb') != orb:
            raise SystemExit('Worker busy; pause the active orb first')
        if owner == job:
            return

    # Recreate even an exited container. Never send a fresh token to an old process.
    request(worker + 'stop', b'')
    pending = data / 'slot.tmp'
    pending.write_text(json.dumps({'orb': orb}))
    pending.replace(slot)
    try:
        request(worker + 'start', b'')
        request(worker + 'stdin', token)
        pending.write_text(json.dumps(job))
        pending.replace(slot)
    except BaseException:
        # Supervisor can keep the job lock after a client timeout.
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                request(worker + 'stop', b'', timeout=max(1, deadline - time.monotonic()))
                break
            except (SystemExit, OSError, http.client.HTTPException, ValueError):
                time.sleep(1)
        else:
            print('Rollback failed; check the worker manually', file=sys.stderr)
        raise


def main(data):
    with (data / 'dispatch.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        dispatch(data)


if __name__ == '__main__':
    main(Path('/data'))
