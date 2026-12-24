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
        conn.request('GET' if body is None else 'POST', '/addons/' + path if path else '/addons', body)
        response = conn.getresponse()
        if response.status != 200:
            raise http.client.HTTPException(f'Supervisor {path}: HTTP {response.status}')
        envelope = json.load(response)
        if envelope['result'] != 'ok':
            raise http.client.HTTPException(f'Supervisor rejected {path}')
        return envelope.get('data')
    finally:
        conn.close()


def type_file(data, orb):
    return data / ('type-' + hashlib.sha256(orb.encode()).hexdigest())


def dispatch(data):
    operation = os.environ['ORB_OPERATION']
    orb = os.environ['ORB_ID']
    if not orb or operation not in ('spawn', 'pause', 'delete'):
        raise SystemExit('Invalid lifecycle request')

    slot = data / 'slot.json'
    owner = json.loads(slot.read_text()) if slot.exists() else {}
    # Pre-binding versions recorded only the active slot. Never promote that orb,
    # even after pause or idle cleanup (the same ID can come back after delete).
    if owner and owner.get('admin') is not True:
        type_file(data, owner['orb']).write_text('standard')
    if operation != 'spawn' and owner.get('orb') != orb:
        return  # A late pause/delete must never stop a different thread.

    provider = request('self/info')
    slug = provider['slug']
    if not slug.endswith('_orb_provider'):
        raise SystemExit('Unexpected provider slug')
    prefix = slug.removesuffix('_orb_provider')
    installed = {app['slug'] for app in request('')['addons']}
    if operation != 'spawn':
        previous = prefix + ('_orb_admin' if owner.get('admin') is True else '_orb_worker')
        if previous in installed:
            request(previous + '/stop', b'')
        slot.unlink()
        return

    if provider['options'].get('admin_only') is not True:
        raise SystemExit('Admin-only dispatch disabled; follow the provider migration guide')
    if os.environ.get('ORB_TYPE') not in (None, '', 'ha-admin'):
        raise SystemExit('Unsupported ORB_TYPE; use a dedicated provider without orb types')
    binding = type_file(data, orb)
    if binding.exists() and binding.read_text() != 'ha-admin':
        raise SystemExit('Refusing to promote a legacy worker to admin')
    if any(name.endswith('_amp_runner') for name in installed):
        raise SystemExit('Retire Amp Runner and revoke its key before admin dispatch')
    if prefix + '_orb_worker' in installed:
        raise SystemExit('Retire the standard worker before admin-only dispatch')

    worker = prefix + '_orb_admin/'
    info = request(worker + 'info')
    if not info['stdin'] or not info['protected'] or info['docker_api']:
        raise SystemExit('Expected a protected worker with stdin and no Docker API')
    if not info['hassio_api'] or not info['homeassistant_api'] or info['hassio_role'] != 'homeassistant':
        raise SystemExit('Expected the Home Assistant Core worker')
    state = info['state']
    if state not in ('started', 'stopped', 'error'):
        raise SystemExit('Worker unavailable or transitioning')

    token = os.environ['ORB_TOKEN'].encode()
    if not token or b'\n' in token or b'\r' in token:
        raise SystemExit('Invalid bootstrap input')
    job = {'orb': orb, 'admin': True, 'digest': hashlib.sha256(token).hexdigest()}
    if state == 'started':
        if owner.get('orb') != orb:
            raise SystemExit('Worker busy; pause the active orb first')
        if owner == job:
            return

    print(f'spawn worker={worker.rstrip("/")}', file=sys.stderr)
    # Recreate even an exited container. Never send a fresh token to an old process.
    request(worker + 'stop', b'')
    pending = data / 'slot.tmp'
    pending.write_text(json.dumps({'orb': orb, 'admin': True}))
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
            except (OSError, http.client.HTTPException, ValueError):
                time.sleep(1)
        else:
            print('Rollback failed; check the worker manually', file=sys.stderr)
        raise


def main(data):
    with (data / 'dispatch.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        dispatch(data)


if __name__ == '__main__':
    try:
        main(Path('/data'))
    except http.client.HTTPException as error:
        raise SystemExit(str(error)) from None
