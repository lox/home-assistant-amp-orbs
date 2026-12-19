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
            raise SystemExit(f'Supervisor {path}: HTTP {response.status}')
        envelope = json.load(response)
        if envelope['result'] != 'ok':
            raise SystemExit(f'Supervisor rejected {path}')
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
    # Keep type bindings across pauses, independently of the single active slot.
    binding = type_file(data, orb)
    if owner:
        owner.setdefault('admin', False)
        # Preserve the active slot when upgrading from a provider without bindings.
        previous_type = type_file(data, owner['orb'])
        if not previous_type.exists():
            previous_type.write_text('ha-admin' if owner['admin'] else 'standard')
    if operation != 'spawn' and owner.get('orb') != orb:
        if operation == 'delete':
            binding.unlink(missing_ok=True)
        return  # A late pause/delete must never stop a different thread.

    provider = request('self/info')
    slug = provider['slug']
    if not slug.endswith('_orb_provider'):
        raise SystemExit('Unexpected provider slug')
    prefix = slug.removesuffix('_orb_provider')
    size = os.environ.get('ORB_TYPE') if operation == 'spawn' else None
    admin = size == 'ha-admin'
    worker = prefix + ('_orb_admin/' if admin else '_orb_worker/')
    if operation == 'spawn':
        if size not in ('standard', 'ha-admin'):
            reason = 'missing' if not size else 'unknown'
            raise SystemExit(f'ORB_TYPE {reason}; expected standard or ha-admin, no worker selected')
        print(f'spawn type={size} worker={worker.rstrip("/")}', file=sys.stderr)
        if binding.exists() and binding.read_text() != size:
            raise SystemExit('Orb type changed; refusing to switch workers before delete')
    if admin and provider['options'].get('allow_ha_admin') is not True:
        raise SystemExit('Home Assistant admin dispatch is disabled')
    release = operation != 'spawn' or (owner and owner['admin'] != admin)
    if admin or release:
        installed = {app['slug'] for app in request('')['addons']}
        if admin and any(name.endswith('_amp_runner') for name in installed):
            raise SystemExit('Retire Amp Runner and revoke its key before admin dispatch')
    if release:
        previous = prefix + ('_orb_admin' if owner['admin'] else '_orb_worker')
        if previous in installed:
            if operation == 'spawn' and request(previous + '/info')['state'] != 'stopped':
                raise SystemExit('Worker busy; pause the active orb first')
            # A pending start can still report stopped. Require Supervisor's job lock.
            request(previous + '/stop', b'')
        slot.unlink()
        if operation == 'delete':
            binding.unlink(missing_ok=True)
        if operation != 'spawn':
            return
        owner = {}

    info = request(worker + 'info')
    if not info['stdin'] or not info['protected'] or info['docker_api']:
        raise SystemExit('Expected a protected worker with stdin and no Docker API')
    if admin:
        if not info['hassio_api'] or not info['homeassistant_api'] or info['hassio_role'] != 'homeassistant':
            raise SystemExit('Expected the Home Assistant Core worker')
    elif info['hassio_api'] or info['homeassistant_api']:
        raise SystemExit('Expected the protected worker without HA API permissions')
    state = info['state']
    if state not in ('started', 'stopped', 'error'):
        raise SystemExit('Worker unavailable or transitioning')

    token = os.environ['ORB_TOKEN'].encode()
    if not token or b'\n' in token or b'\r' in token:
        raise SystemExit('Invalid bootstrap input')
    job = {'orb': orb, 'admin': admin, 'digest': hashlib.sha256(token).hexdigest()}
    if state == 'started':
        if owner.get('orb') != orb:
            raise SystemExit('Worker busy; pause the active orb first')
        if owner == job:
            return

    if not binding.exists():
        binding.write_text(size)

    # Recreate even an exited container. Never send a fresh token to an old process.
    request(worker + 'stop', b'')
    pending = data / 'slot.tmp'
    pending.write_text(json.dumps({'orb': orb, 'admin': admin}))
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
