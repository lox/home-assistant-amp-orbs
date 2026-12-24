"""Exercise the dispatch hook over a local Supervisor socket without Amp or HA."""

from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler
import hashlib
import json
from pathlib import Path
from socketserver import UnixStreamServer
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch

from orb_provider import run


class SupervisorHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def ok(self, data=None):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({'result': 'ok', 'data': data}).encode())

    def do_GET(self):
        if self.path == '/addons/self/info':
            self.ok({'slug': 'local_orb_provider', 'options': self.server.options})
        elif self.path == '/addons':
            self.ok({'addons': self.server.installed})
        elif self.path == '/addons/local_orb_admin/info':
            self.ok(self.server.admin)
        elif self.path == '/addons/local_orb_worker/info':
            self.ok(self.server.worker)
        else:
            self.send_error(404)

    def do_POST(self):
        _, _, slug, action = self.path.split('/')
        worker = {'local_orb_worker': self.server.worker, 'local_orb_admin': self.server.admin}[slug]
        self.server.destinations.append(slug)
        body = self.rfile.read(int(self.headers['Content-Length']))
        self.server.posts.append((action, body))
        if action == 'stop' and self.server.stop_locked:
            self.send_error(409)
            return
        if action == 'stdin' and self.server.fail_stdin:
            self.send_error(503)
            return
        if action == 'start' and self.server.lose_start_response:
            worker['state'] = 'started'
            self.send_error(504)
            return
        if action == 'stop' and self.server.lose_start_response and worker['state'] == 'started':
            self.server.lose_start_response = False
            self.send_error(409)
            return
        if action in ('start', 'stop'):
            worker['state'] = 'started' if action == 'start' else 'stopped'
        self.ok()


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.server = UnixStreamServer(str(self.data / 'socket'), SupervisorHandler)
        self.server.worker = dict(state='stopped', stdin=True, protected=True, docker_api=False,
                                  hassio_api=False, homeassistant_api=False)
        self.server.admin = dict(self.server.worker, hassio_api=True, homeassistant_api=True,
                                 hassio_role='homeassistant')
        self.server.options = {'admin_only': True}
        self.server.installed = [{'slug': 'local_orb_admin'}]
        self.server.stop_locked = False
        self.server.destinations = []
        self.server.posts = []
        self.server.fail_stdin = False
        self.server.lose_start_response = False
        self.addCleanup(self.server.server_close)
        Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def job(self, op, orb='first', token='fake-thread', size=None):
        env = dict(SUPERVISOR_SOCKET=self.server.server_address, ORB_OPERATION=op,
                   ORB_ID=orb, ORB_TOKEN=token, AMP_ORB_PROVIDER_TOKEN='fake-provider')
        if op == 'spawn' and size is not None:
            env['ORB_TYPE'] = size
        result = subprocess.run([
            sys.executable, '-B', '-c',
            'from orb_provider.dispatch import main, Path; import sys; main(Path(sys.argv[1]))',
            str(self.data),
        ], env=env, capture_output=True, text=True, timeout=5)
        for secret in ('fake-provider', token):
            self.assertNotIn(secret, result.stdout + result.stderr)
            for path in self.data.iterdir():
                if path.is_file():
                    self.assertNotIn(secret, path.read_text())
        return result

    def test_invalid_type_never_starts_worker(self):
        for size in ('standard', 'HA-ADMIN', 'fake-provider'):
            with self.subTest(size=size):
                result = self.job('spawn', size=size)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('ORB_TYPE', result.stderr)
        self.assertEqual(self.server.posts, [])

    def test_admin_resume_without_type(self):
        binding = self.data / ('type-' + hashlib.sha256(b'first').hexdigest())
        binding.write_text('ha-admin')
        self.job('spawn', size='ha-admin').check_returncode()
        self.job('pause').check_returncode()
        self.job('spawn').check_returncode()
        self.assertEqual(self.server.destinations, ['local_orb_admin'] * 7)
        self.assertEqual(self.server.admin['state'], 'started')

    def test_never_promote_paused_standard_orb(self):
        binding = self.data / ('type-' + hashlib.sha256(b'first').hexdigest())
        binding.write_text('standard')
        for size in (None, '', 'ha-admin'):
            self.assertIn('Refusing', self.job('spawn', size=size).stderr)
            self.job('delete').check_returncode()
        self.assertEqual(self.server.posts, [])

    def test_admin_requires_opt_in_and_retirement(self):
        self.server.options = {'allow_ha_admin': True}
        self.assertIn('disabled', self.job('spawn').stderr)
        self.server.options = {'admin_only': True}
        self.server.installed.append({'slug': 'local_orb_worker'})
        self.assertIn('Retire', self.job('spawn').stderr)
        self.server.installed = [{'slug': 'ab052016_amp_runner', 'state': 'stopped'}]
        self.assertIn('Retire', self.job('spawn', size='ha-admin').stderr)
        self.server.installed = []
        for key, value in [('hassio_role', 'manager'), ('protected', False), ('docker_api', True),
                           ('homeassistant_api', False), ('hassio_api', False)]:
            original = self.server.admin[key]
            self.server.admin[key] = value
            self.assertNotEqual(self.job('spawn', size='ha-admin').returncode, 0)
            self.server.admin[key] = original
        self.assertEqual(self.server.posts, [])

    def test_admin_slot_survives_option_change(self):
        self.job('spawn').check_returncode()
        self.assertIn('busy', self.job('spawn', 'second', size='ha-admin').stderr)
        self.job('pause').check_returncode()
        self.job('spawn', 'second', size='ha-admin').check_returncode()
        self.assertIn('busy', self.job('spawn').stderr)
        self.job('delete').check_returncode()
        self.server.options.clear()
        self.job('pause', 'second').check_returncode()
        self.assertEqual(self.server.destinations, ['local_orb_admin'] * 8)
        self.assertEqual(self.server.admin['state'], 'stopped')

    def test_upgrade_legacy_slot_can_only_stop(self):
        slot = self.data / 'slot.json'
        slot.write_text('{"orb":"first"}')
        self.server.installed.append({'slug': 'local_orb_worker'})
        self.server.worker['state'] = 'started'
        self.job('pause').check_returncode()
        self.assertEqual(self.server.destinations, ['local_orb_worker'])
        self.assertEqual(self.server.worker['state'], 'stopped')
        self.server.installed.pop()
        self.assertIn('Refusing', self.job('spawn').stderr)
        self.assertEqual(self.server.posts, [('stop', b'')])

    def test_handoff_requires_acknowledged_stop(self):
        slot = self.data / 'slot.json'
        slot.write_text('{"orb":"first","admin":true}')
        self.server.stop_locked = True
        self.assertIn('409', self.job('spawn', 'second').stderr)
        self.assertEqual(json.loads(slot.read_text())['orb'], 'first')
        self.server.stop_locked = False
        self.job('spawn', 'second').check_returncode()
        self.assertIn('busy', self.job('spawn', 'first').stderr)
        self.assertEqual(self.server.destinations, ['local_orb_admin'] * 4)

    def test_uninstalled_admin_allows_cleanup(self):
        self.server.installed = []
        slot = self.data / 'slot.json'
        slot.write_text('{"orb":"first","admin":true}')
        self.job('delete').check_returncode()
        self.assertFalse(slot.exists())
        self.assertEqual(self.server.posts, [])

    def test_busy_rollback_keeps_original_error(self):
        self.server.lose_start_response = True
        self.assertIn('504', self.job('spawn').stderr)
        self.assertEqual(self.server.admin['state'], 'stopped')
        self.assertEqual([action for action, _ in self.server.posts], ['stop', 'start', 'stop', 'stop'])

    def test_cold_resume_and_late_delete(self):
        for op in ('spawn', 'spawn', 'pause', 'pause', 'spawn', 'delete', 'delete'):
            self.job(op).check_returncode()
        cycle = [('stop', b''), ('start', b''), ('stdin', b'fake-thread'), ('stop', b'')]
        self.assertEqual(self.server.posts, cycle * 2)
        self.job('spawn', 'second').check_returncode()
        self.job('delete').check_returncode()
        self.assertEqual(self.server.admin['state'], 'started')

    def test_parallel_spawns(self):
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda orb: self.job('spawn', orb), ['a', 'b']))
        self.assertEqual(sorted(r.returncode for r in results), [0, 1])
        self.assertIn('Worker busy', ''.join(r.stderr for r in results))
        self.assertEqual(self.server.posts, [('stop', b''), ('start', b''), ('stdin', b'fake-thread')])

    def test_failed_handoff_and_replacement(self):
        self.server.fail_stdin = True
        self.assertIn('503', self.job('spawn').stderr)
        self.assertEqual(self.server.admin['state'], 'stopped')
        self.server.fail_stdin = False
        self.job('spawn').check_returncode()
        self.job('spawn', token='replacement').check_returncode()
        self.assertEqual(self.server.posts[-3:], [('stop', b''), ('start', b''), ('stdin', b'replacement')])

    def test_reject_unsafe_worker(self):
        self.job('spawn').check_returncode()
        self.server.posts.clear()
        self.server.admin['stdin'] = False
        self.assertNotEqual(self.job('spawn').returncode, 0)
        self.assertEqual(self.server.posts, [])
        self.job('delete').check_returncode()
        self.assertEqual(self.server.posts, [('stop', b'')])


class ProviderSetup(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        self.token = data / 'provider-token'
        self.options = {'admin_only': False}
        self.supervisor = self.enterContext(patch.object(run, 'request', return_value={'options': self.options}))
        self.enterContext(patch.object(run, 'TOKEN', self.token))
        self.enterContext(patch.dict(run.os.environ, PATH=str(data)))
        amp = data / 'amp'
        amp.write_text(f'''#!{sys.executable}
import os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
assert sys.argv[1:] == ['orb', 'provider', '--health-address', sys.argv[4], '/opt/provider/dispatch.py']
assert os.path.samefile('/dev/stdin', '/dev/null')
token = os.environ['AMP_ORB_PROVIDER_TOKEN']
assert token in ('aop_live_sentinel', 'aop_live_rotated')
class Health(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def do_GET(self):
        self.send_response(200 if self.path == '/readyz' and token == 'aop_live_sentinel' else 503)
        self.end_headers()
host, port = sys.argv[4].split(':')
HTTPServer((host, int(port)), Health).serve_forever()
''')
        amp.chmod(0o700)
        with run.HTTPServer(('127.0.0.1', 0), run.Setup) as probe:
            self.enterContext(patch.object(run, 'HEALTH', f'127.0.0.1:{probe.server_port}'))
        self.start()

    def start(self):
        self.app = self.enterContext(run.Provider(('127.0.0.1', 0), run.Setup))
        self.addCleanup(self.app.stop)
        self.app.reconcile()

    def request(self, path, body=None, header=True, expected=200):
        conn = HTTPConnection(*self.app.server_address, timeout=3)
        conn.request('GET' if body is None else 'POST', path, body,
                     {'X-Amp-Setup': '1'} if header else {})
        with patch.object(self.app, 'verify_request', return_value=True):
            self.app.handle_request()
        response = conn.getresponse()
        content = response.read().decode()
        conn.close()
        self.assertEqual(response.status, expected)
        self.assertEqual(response.getheader('Cache-Control'), 'no-store')
        self.assertNotIn('sentinel', content)
        self.assertNotIn('rotated', content)
        self.app.reconcile()
        return content

    def connected(self):
        deadline = time.monotonic() + 3
        while self.request('/status') != 'connected':
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)

    def test_ingress_only(self):
        self.assertTrue(self.app.verify_request(None, ('172.30.32.2', 1000)))
        self.assertFalse(self.app.verify_request(None, ('172.30.33.1', 1000)))
        self.request('/save', 'aop_live_sentinel', header=False, expected=403)
        self.request('/remove', '', header=False, expected=403)
        for token in ('', 'account-sentinel', 'aop_live_', 'aop_live_one\ntwo', 'aop_live_' + 'a' * 4096):
            self.request('/save', token, expected=400)
        self.assertFalse(self.token.exists())
        self.assertIsNone(self.app.process)

    def test_token_change_requires_disabling_admin(self):
        self.request('/save', 'aop_live_sentinel', expected=204)
        self.connected()
        self.token.with_name('options.json').write_text('{"admin_only":false}')
        self.options['admin_only'] = True
        self.request('/save', 'aop_live_rotated', expected=409)
        self.supervisor.assert_called_with('self/info', timeout=5)
        self.supervisor.side_effect = HTTPException('Supervisor unavailable')
        self.request('/save', 'aop_live_rotated', expected=503)
        self.supervisor.side_effect = None
        self.assertEqual(self.token.read_text(), 'aop_live_sentinel')
        self.assertEqual(self.request('/status'), 'connected')
        self.request('/remove', '', expected=204)
        self.request('/save', 'aop_live_rotated', expected=409)
        self.assertFalse(self.token.exists())
        self.assertIsNone(self.app.process)

    def test_save_restart_replace_remove(self):
        self.assertEqual(self.request('/status'), 'empty')
        self.request('/save', ' aop_live_sentinel\n', expected=204)
        self.connected()
        self.assertEqual(self.token.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.token.read_text(), 'aop_live_sentinel')
        self.assertIn('type="password"', self.request('/'))
        self.request('/provider-token', expected=404)
        self.app.stop()
        self.start()
        self.connected()
        first = self.app.process
        self.request('/save', 'account-sentinel', expected=400)
        self.assertIs(self.app.process, first)
        self.request('/save', 'aop_live_rotated', expected=204)
        self.assertIsNotNone(first.poll())
        self.assertEqual(self.token.read_text(), 'aop_live_rotated')
        self.assertEqual(self.request('/status'), 'connecting')
        self.app.process.kill()
        self.app.process.wait(timeout=3)
        self.app.reconcile()
        self.assertEqual(self.request('/status'), 'retrying')
        self.assertIsNone(self.app.process)
        with patch.object(time, 'monotonic', return_value=time.monotonic() + 31):
            self.app.reconcile()
        replacement = self.app.process
        self.assertIsNotNone(replacement)
        self.request('/remove', '', expected=204)
        self.assertIsNotNone(replacement.poll())
        self.assertFalse(self.token.exists())
        self.start()
        self.assertEqual(self.request('/status'), 'empty')
        self.assertIsNone(self.app.process)
