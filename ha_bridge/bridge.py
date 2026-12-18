"""Internal HTTPS endpoint for the Wandi orb worker."""

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import ssl
import time

import aiohttp
from aiohttp import web
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
import jwt


ISSUER = 'https://ampcode.com/api/workload-identity'
TARGETS = {'set-day': 'input_number.hvac_target_temp', 'set-night': 'input_number.hvac_target_temp_night'}
VALUES = {f'{n / 2:g}'.encode(): n / 2 for n in range(36, 57)}
AC = 'climate.mitsubishi_msz_ln35'
SENSORS = {
    'temperature': 'sensor.main_house_temperature',
    'weather': 'sensor.hvac_outdoor_temperature',
}


def identity(token, keys, workspace, audience):
    kid = jwt.get_unverified_header(token).get('kid')
    if not isinstance(kid, str) or kid not in keys:
        raise web.HTTPUnauthorized()
    claims = jwt.decode(token, keys[kid], algorithms=['RS256'], issuer=ISSUER,
                        audience=audience, options={'strict_aud': True,
                        'require': ['iat', 'exp', 'sub', 'jti']})
    if (claims.get('token_use') != 'exchanged' or not claims.get('thread_id')
            or claims.get('workspace_id') != workspace
            or not 0 < claims['exp'] - claims['iat'] <= 60):
        raise web.HTTPForbidden()
    return claims


async def call(session, path, payload=None, *, optional=False):
    async with session.request('GET' if payload is None else 'POST',
                               'http://supervisor/core/api/' + path,
                               json=payload, allow_redirects=False) as response:
        if optional and response.status == 404:
            return None
        if response.status != 200:
            raise web.HTTPBadGateway()
        if payload is None:
            return await response.json()


def number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError('Invalid reading')
    return result


async def climate(session, command, target):
    if command in SENSORS:
        reading = await call(session, 'states/' + SENSORS[command])
        if reading['attributes'].get('unit_of_measurement') != '°C':
            raise web.HTTPBadGateway()
        return {'temperature_c': number(reading['state']), 'updated': reading['last_updated']}

    if target is not None:
        entity = TARGETS[command]
        setting = await call(session, 'states/' + entity)
        attrs = setting['attributes']
        if (attrs.get('unit_of_measurement') != '°C' or attrs.get('step') != 0.5
                or not number(attrs['min']) <= target <= number(attrs['max'])):
            raise web.HTTPConflict()
        if number(setting['state']) != target:
            await call(session, 'services/input_number/set_value', {'entity_id': entity, 'value': target})
            if number((await call(session, 'states/' + entity))['state']) != target:
                raise web.HTTPBadGateway()
        return {command[4:] + '_target_c': target}

    ac = await call(session, 'states/' + AC, optional=True)
    readings = {}
    for key, entity in [('day_target_c', TARGETS['set-day']), ('night_target_c', TARGETS['set-night']),
                        ('control_c', 'sensor.hvac_control_temperature'),
                        ('heat_below_c', 'sensor.hvac_heating_threshold'),
                        ('cool_above_c', 'sensor.hvac_cooling_threshold')]:
        state = await call(session, 'states/' + entity, optional=True)
        available = (state is not None and state['state'] not in ('unknown', 'unavailable')
                     and state['attributes'].get('unit_of_measurement') == '°C')
        readings[key] = number(state['state']) if available else None
    if ac is None:
        return {**readings, 'mode': None, 'action': None, 'updated': None}
    mode = ac['state']
    action = ac['attributes'].get('hvac_action')
    return {**readings,
            'mode': mode if mode in ('auto', 'off', 'heat', 'cool', 'dry', 'fan_only', 'heat_cool') else None,
            'action': action if action in ('heating', 'cooling', 'drying', 'idle', 'off', 'fan') else None,
            'updated': ac['last_updated']}


async def signing_keys():
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as client:
        async with client.get(ISSUER + '/jwks.json', allow_redirects=False) as response:
            if response.status != 200:
                raise aiohttp.ClientError('Signing keys unavailable')
            jwks = jwt.PyJWKSet.from_dict(await response.json())
            return {k.key_id: k.key for k in jwks.keys if k.algorithm_name == 'RS256'}


def application(workspace, audience, socket_path):
    if not isinstance(workspace, str) or not workspace.strip():
        raise ValueError('Set workspace_id before starting the bridge')
    app = web.Application(client_max_size=256)
    keys = {}
    refresh = 0
    used = {}
    demo = {'day_target_c': 23, 'night_target_c': 20.5}
    key_lock = asyncio.Lock()
    write_lock = asyncio.Lock()
    reads = asyncio.Semaphore(4)

    async def handle(request):
        nonlocal keys, refresh
        command = request.path[1:]
        writing = command in TARGETS
        if request.raw_path != request.path or (not writing and request.can_read_body):
            raise web.HTTPBadRequest()
        auth = request.headers.get('Authorization', '')
        if not auth.startswith('Bearer '):
            raise web.HTTPUnauthorized()
        target = None
        if writing:
            try:
                raw = await asyncio.wait_for(request.read(), timeout=3)
            except TimeoutError:
                raise web.HTTPRequestTimeout() from None
            if raw not in VALUES:
                raise web.HTTPBadRequest()
            target = VALUES[raw]
        async with key_lock:
            if time.monotonic() >= refresh:
                try:
                    keys = await signing_keys()
                except (aiohttp.ClientError, TimeoutError, ValueError, jwt.PyJWTError):
                    keys = {}
                refresh = time.monotonic() + (300 if keys else 5)
            if not keys:
                raise web.HTTPServiceUnavailable()
        try:
            value = f'{target:g}' if writing else ''
            if writing and socket_path:
                value += ':live'
            claims = identity(auth[7:], keys, workspace, f'{audience}:{command}:{value}')
        except (jwt.PyJWTError, ValueError, TypeError, OverflowError):
            raise web.HTTPUnauthorized() from None
        limit = write_lock if writing else reads
        if limit.locked():
            raise web.HTTPTooManyRequests()
        async with limit:
            if writing:
                now = time.time()
                for key in [k for k, expiry in used.items() if expiry <= now]:
                    del used[key]
                if claims['jti'] in used:
                    raise web.HTTPConflict()
                used[claims['jti']] = claims['exp']
            audit = {'thread': claims['thread_id'], 'operation': command, 'live': bool(socket_path)}
            if socket_path:
                try:
                    async with asyncio.timeout(12), aiohttp.ClientSession(
                            connector=aiohttp.UnixConnector(path=socket_path),
                            timeout=aiohttp.ClientTimeout(total=4)) as session:
                        result = await climate(session, command, target)
                except web.HTTPException as error:
                    print(json.dumps({**audit, 'status': error.status}))
                    raise
                except (aiohttp.ClientError, TimeoutError, KeyError, TypeError, ValueError):
                    print(json.dumps({**audit, 'status': 502}))
                    raise web.HTTPBadGateway() from None
            elif command in SENSORS:
                result = {'temperature_c': 21 if command == 'temperature' else 13}
            elif writing:
                result = {command[4:] + '_target_c': target}
                demo.update(result)
            else:
                result = {**demo, 'mode': 'off', 'action': 'off'}
            print(json.dumps({**audit, 'status': 200}))
            return web.json_response({'live': bool(socket_path), **result}, headers={'Cache-Control': 'no-store'})

    for name in (*SENSORS, 'hvac'):
        app.router.add_get('/' + name, handle, allow_head=False)
    for name in TARGETS:
        app.router.add_post('/' + name, handle)
    return app


def tls(data):
    keyfile = data / 'bridge.key'
    if not keyfile.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        with keyfile.open('xb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    key = serialization.load_pem_private_key(keyfile.read_bytes(), password=None)
    public = key.public_key()
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    pin = 'sha256//' + base64.b64encode(hashlib.sha256(der).digest()).decode()
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'Amp HA Bridge')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(public)
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(days=365)).sign(key, hashes.SHA256()))
    certfile = data / 'bridge.crt'
    certfile.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile, keyfile)
    return context, pin


if __name__ == '__main__':
    data = Path('/data')
    options = json.loads((data / 'options.json').read_text())
    context, pin = tls(data)
    print('Public bridge_pin:', pin)
    socket_path = os.environ['SUPERVISOR_SOCKET'] if options['live'] is True else None
    web.run_app(application(options['workspace_id'], 'urn:amp-ha:' + pin, socket_path),
                port=8443, ssl_context=context, access_log=None)
