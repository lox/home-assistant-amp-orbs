"""Exercise signed requests over HTTPS and observe the Supervisor socket."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt

from ha_bridge import bridge


class Bridge(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    async def asyncSetUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        self.socket = str(self.data / 'ha.sock')
        self.calls = []
        self.errors = {}
        self.delay = None
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.targets = {'input_number.hvac_target_temp': 23, 'input_number.hvac_target_temp_night': 20.5}
        self.stuck = False
        self.enterContext(patch.object(bridge, 'signing_keys', return_value={'test': self.key.public_key()}))
        ha = web.Application()
        ha.router.add_route('*', '/{path:.*}', self.supervisor)
        runner = web.AppRunner(ha)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.UnixSite(runner, self.socket).start()
        self.client = await self.start(self.socket)

    async def start(self, socket):
        context, pin = bridge.tls(self.data)
        self.aud = 'urn:amp-ha:' + pin
        server = TestServer(bridge.application('family', self.aud, socket))
        await server.start_server(ssl=context)
        client = TestClient(server)
        self.addAsyncCleanup(client.close)
        return client

    async def supervisor(self, request):
        body = await request.json() if request.can_read_body else None
        self.calls.append((request.method, request.path, body))
        if request.path == self.delay:
            self.entered.set()
            await self.release.wait()
        if body:
            if not self.stuck:
                self.targets[body['entity_id']] = body['value']
            return web.json_response(['private service response'])
        values = {'sensor.main_house_temperature': '21.2', 'sensor.hvac_outdoor_temperature': '9.8',
                  'sensor.hvac_control_temperature': '22.1', 'sensor.hvac_heating_threshold': '22',
                  'sensor.hvac_cooling_threshold': '24', **self.targets, 'climate.mitsubishi_msz_ln35': 'cool'}
        entity = request.path.split('/')[-1]
        if entity in self.errors:
            return web.Response(status=self.errors[entity])
        return web.json_response({'state': values[entity], 'last_updated': '2026-12-18T02:00:00Z',
                                  'attributes': {'unit_of_measurement': '°C', 'min': 18, 'max': 28, 'step': 0.5,
                                                 'private': 'hidden'}})

    def auth(self, command='hvac', value='', **changes):
        now = int(time.time())
        if command.startswith('set-') and changes.pop('live', True):
            value = f'{value}:live'
        claims = dict(iss='https://ampcode.com/api/workload-identity', aud=f'{self.aud}:{command}:{value}',
                      iat=now, exp=now + 60, sub='thread', jti=str(uuid4()), token_use='exchanged',
                      thread_id='T-one', workspace_id='family')
        claims.update(changes)
        token = jwt.encode(claims, self.key, algorithm='RS256', headers={'kid': 'test'})
        return {'Authorization': 'Bearer ' + token}

    async def test_workspace_reads(self):
        for command, thread, expected in [('weather', 'T-one', 9.8), ('temperature', 'T-two', 21.2)]:
            r = await self.client.get('/' + command, ssl=False, headers=self.auth(command, thread_id=thread))
            self.assertEqual(await r.json(), {'live': True, 'temperature_c': expected, 'updated': '2026-12-18T02:00:00Z'})
        r = await self.client.get('/hvac', ssl=False, headers=self.auth())
        self.assertEqual(await r.json(), {'live': True, 'mode': 'cool', 'action': None,
                                         'day_target_c': 23, 'night_target_c': 20.5, 'control_c': 22.1,
                                         'heat_below_c': 22, 'cool_above_c': 24, 'updated': '2026-12-18T02:00:00Z'})

    async def test_missing_summary_entities(self):
        self.errors['sensor.hvac_heating_threshold'] = 404
        r = await self.client.get('/hvac', ssl=False, headers=self.auth())
        result = await r.json()
        self.assertIsNone(result['heat_below_c'])
        self.assertEqual(result['mode'], 'cool')
        self.errors.update({'climate.mitsubishi_msz_ln35': 404, 'input_number.hvac_target_temp': 404})
        result = await (await self.client.get('/hvac', ssl=False, headers=self.auth())).json()
        self.assertIsNone(result['mode'])
        self.assertIsNone(result['day_target_c'])
        self.assertEqual(result['night_target_c'], 20.5)
        r = await self.client.post('/set-day', data='22', headers=self.auth('set-day', 22), ssl=False)
        self.assertEqual(r.status, 502)
        self.assertFalse(any(method == 'POST' for method, _, _ in self.calls))
        self.errors['sensor.hvac_heating_threshold'] = 503
        self.assertEqual((await self.client.get('/hvac', ssl=False, headers=self.auth())).status, 502)

    async def test_slow_read_does_not_block_other_commands(self):
        self.delay = '/core/api/states/sensor.hvac_control_temperature'
        slow = asyncio.create_task(self.client.get('/hvac', ssl=False, headers=self.auth()))
        try:
            await asyncio.wait_for(self.entered.wait(), 2)
            r = await self.client.get('/weather', ssl=False, headers=self.auth('weather'))
            self.assertEqual(r.status, 200)
            r = await self.client.post('/set-day', data='22', headers=self.auth('set-day', 22), ssl=False)
            self.assertEqual(r.status, 200)
        finally:
            self.release.set()
            await slow
        self.assertEqual(slow.result().status, 200)

    async def test_key_outage_shares_retry_deadline(self):
        with patch.object(bridge, 'signing_keys', side_effect=TimeoutError) as fetch:
            responses = await asyncio.gather(*(
                self.client.get('/hvac', ssl=False, headers=self.auth()) for _ in range(6)))
            self.assertEqual([r.status for r in responses], [503] * 6)
            fetch.assert_awaited_once()
        self.assertEqual(self.calls, [])

    async def test_access_boundary(self):
        now = int(time.time())
        for changes in [dict(live=False), dict(workspace_id='other'), dict(workspace_id=None), dict(thread_id=None),
                        dict(iss='other'), dict(aud='other'), dict(token_use='setup'),
                        dict(exp=now - 1, iat=now - 61), dict(exp=now + 120)]:
            r = await self.client.post('/set-day', data='23', ssl=False,
                                       headers=self.auth('set-day', 23, **changes))
            self.assertIn(r.status, (401, 403), changes)
        bad = self.auth()
        bad['Authorization'] = bad['Authorization'][:-10] + '0000000000'
        for headers in ({}, bad):
            self.assertEqual((await self.client.get('/hvac', ssl=False, headers=headers)).status, 401)
        for route in ('/states', '/hvac?entity_id=other', '/services/homeassistant/restart'):
            r = await self.client.get(route, ssl=False, headers=self.auth())
            self.assertIn(r.status, (400, 404))
        for value in ('17.5', '28.5', '21.3', '22\n', '{"entity_id":"other"}'):
            r = await self.client.post('/set-day', data=value, ssl=False, headers=self.auth('set-day', value))
            self.assertEqual(r.status, 400)
        self.assertEqual(self.calls, [])

    async def test_control_and_readback(self):
        for value, thread, period, entity in [(18, 'T-one', 'day', 'input_number.hvac_target_temp'),
                                               (28, 'T-two', 'night', 'input_number.hvac_target_temp_night')]:
            auth = self.auth('set-' + period, value, thread_id=thread)
            async def submit(target):
                return await self.client.post('/set-' + period, data=str(target), headers=auth, ssl=False)
            self.assertEqual((await submit(24)).status, 401)
            self.assertEqual(await (await submit(value)).json(), {'live': True, period + '_target_c': value})
            self.assertEqual((await submit(value)).status, 409)
            read = ('GET', '/core/api/states/' + entity, None)
            self.assertEqual(self.calls, [read, ('POST', '/core/api/services/input_number/set_value',
                                                {'entity_id': entity, 'value': value}), read])
            self.calls.clear()
        self.stuck = True
        r = await self.client.post('/set-day', data='22', headers=self.auth('set-day', 22), ssl=False)
        self.assertEqual(r.status, 502)

    async def test_simulation_never_contacts_ha(self):
        client = await self.start(None)
        r = await client.post('/set-night', data='21.5', headers=self.auth('set-night', 21.5, live=False), ssl=False)
        self.assertEqual(r.status, 200)
        result = await (await client.get('/hvac', headers=self.auth(), ssl=False)).json()
        self.assertEqual(result, {'live': False, 'day_target_c': 23, 'night_target_c': 21.5, 'mode': 'off', 'action': 'off'})
        self.assertEqual(self.calls, [])
