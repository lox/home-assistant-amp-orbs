"""Exercise the dispatch hook over a local Supervisor socket without Amp or HA."""

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
from socketserver import UnixStreamServer
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest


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
            self.server.worker['state'] = 'started'
            self.send_error(504)
            return
        if action == 'stop' and self.server.lose_start_response and self.server.worker['state'] == 'started':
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
        self.server.options = {}
        self.server.installed = [{'slug': 'local_orb_worker'}, {'slug': 'local_orb_admin'}]
        self.server.stop_locked = False
        self.server.destinations = []
        self.server.posts = []
        self.server.fail_stdin = False
        self.server.lose_start_response = False
        self.addCleanup(self.server.server_close)
        Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def job(self, op, orb='first', token='fake-thread', size='standard'):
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
        for size in (None, '', 'HA-ADMIN', 'fake-provider'):
            with self.subTest(size=size):
                result = self.job('spawn', size=size)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('ORB_TYPE', result.stderr)
        self.assertEqual(self.server.posts, [])

    def test_resume_requires_original_type_until_delete(self):
        self.server.options['allow_ha_admin'] = True
        for orb, size, worker in [('first', 'ha-admin', 'orb_admin'), ('second', 'standard', 'orb_worker')]:
            result = self.job('spawn', orb, size=size)
            result.check_returncode()
            self.assertIn(f'type={size} worker=local_{worker}', result.stderr)
            self.job('pause', orb).check_returncode()
        self.server.posts.clear()
        for orb, changed in [('first', 'standard'), ('second', 'ha-admin')]:
            result = self.job('spawn', orb, size=changed)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('type changed', result.stderr)
        self.assertEqual(self.server.posts, [])
        self.job('spawn', size='ha-admin').check_returncode()
        self.assertEqual(self.server.admin['state'], 'started')
        self.job('delete', 'second').check_returncode()
        self.assertEqual(self.server.admin['state'], 'started')
        self.job('delete').check_returncode()
        self.job('spawn', 'second', size='ha-admin').check_returncode()
        self.job('delete', 'second').check_returncode()
        self.job('spawn').check_returncode()

    def test_admin_requires_opt_in_and_retirement(self):
        self.assertIn('disabled', self.job('spawn', size='ha-admin').stderr)
        self.server.options['allow_ha_admin'] = True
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
        self.server.options['allow_ha_admin'] = True
        self.job('spawn').check_returncode()
        self.assertIn('busy', self.job('spawn', 'second', size='ha-admin').stderr)
        self.job('pause').check_returncode()
        self.job('spawn', 'second', size='ha-admin').check_returncode()
        self.assertIn('busy', self.job('spawn').stderr)
        self.job('delete').check_returncode()
        self.server.options.clear()
        self.job('pause', 'second').check_returncode()
        self.assertEqual(self.server.destinations, ['local_orb_worker'] * 4 + ['local_orb_admin'] * 4)
        self.assertEqual(self.server.admin['state'], 'stopped')

    def test_upgrade_retry_keeps_running_worker(self):
        self.job('spawn').check_returncode()
        slot = self.data / 'slot.json'
        old = json.loads(slot.read_text())
        del old['admin']
        slot.write_text(json.dumps(old))
        self.server.posts.clear()
        self.job('spawn').check_returncode()
        self.assertEqual(self.server.posts, [])

    def test_handoff_requires_acknowledged_stop(self):
        slot = self.data / 'slot.json'
        slot.write_text('{"orb":"first","admin":true}')
        self.server.stop_locked = True
        self.assertIn('409', self.job('spawn', 'second').stderr)
        self.assertEqual(json.loads(slot.read_text())['orb'], 'first')
        self.server.stop_locked = False
        self.job('spawn', 'second').check_returncode()
        self.assertIn('type changed', self.job('spawn', 'first').stderr)
        self.assertEqual(self.server.destinations, ['local_orb_admin'] * 2 + ['local_orb_worker'] * 3)

    def test_uninstalled_admin_allows_cleanup_and_handoff(self):
        self.server.installed = [{'slug': 'local_orb_worker'}]
        slot = self.data / 'slot.json'
        slot.write_text('{"orb":"first","admin":true}')
        self.assertIn('type changed', self.job('spawn').stderr)
        self.assertEqual(self.server.posts, [])
        self.job('delete').check_returncode()
        self.assertFalse(slot.exists())
        slot.write_text('{"orb":"first","admin":true}')
        self.job('spawn', 'second').check_returncode()
        self.assertEqual(self.server.destinations, ['local_orb_worker'] * 3)

    def test_provider_stdin(self):
        amp = self.data / 'amp'
        amp.write_text('''#!/bin/sh
test "$*" = 'orb provider /opt/provider/dispatch.py' || exit 2
test "$AMP_ORB_PROVIDER_TOKEN" = aop_live_sentinel || exit 3
test /dev/stdin -ef /dev/null || exit 4
echo connected
''')
        amp.chmod(0o700)
        for token in ('', 'account-sentinel', 'aop_live_sentinel'):
            result = subprocess.run([sys.executable, 'orb_provider/run.py'],
                                    env=dict(SUPERVISOR_SOCKET=self.server.server_address, PATH=str(self.data)),
                                    input=token + '\n', capture_output=True, text=True, timeout=5)
            self.assertNotIn('sentinel', result.stdout + result.stderr)
            self.assertEqual(result.returncode, 0 if token == 'aop_live_sentinel' else 1)
        self.assertIn('connected', result.stdout)

    def test_busy_rollback_keeps_original_error(self):
        self.server.lose_start_response = True
        self.assertIn('504', self.job('spawn').stderr)
        self.assertEqual(self.server.worker['state'], 'stopped')
        self.assertEqual([action for action, _ in self.server.posts], ['stop', 'start', 'stop', 'stop'])

    def test_cold_resume_and_late_delete(self):
        for op in ('spawn', 'spawn', 'pause', 'pause', 'spawn', 'delete', 'delete'):
            self.job(op).check_returncode()
        cycle = [('stop', b''), ('start', b''), ('stdin', b'fake-thread'), ('stop', b'')]
        self.assertEqual(self.server.posts, cycle * 2)
        self.job('spawn', 'second').check_returncode()
        self.job('delete').check_returncode()
        self.assertEqual(self.server.worker['state'], 'started')

    def test_parallel_spawns(self):
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda orb: self.job('spawn', orb), ['a', 'b']))
        self.assertEqual(sorted(r.returncode for r in results), [0, 1])
        self.assertIn('Worker busy', ''.join(r.stderr for r in results))
        self.assertEqual(self.server.posts, [('stop', b''), ('start', b''), ('stdin', b'fake-thread')])

    def test_failed_handoff_and_replacement(self):
        self.server.fail_stdin = True
        self.assertIn('503', self.job('spawn').stderr)
        self.assertEqual(self.server.worker['state'], 'stopped')
        self.server.fail_stdin = False
        self.job('spawn').check_returncode()
        self.job('spawn', token='replacement').check_returncode()
        self.assertEqual(self.server.posts[-3:], [('stop', b''), ('start', b''), ('stdin', b'replacement')])

    def test_reject_unsafe_worker(self):
        self.job('spawn').check_returncode()
        self.server.posts.clear()
        self.server.worker['hassio_api'] = True
        self.assertNotEqual(self.job('spawn').returncode, 0)
        self.assertEqual(self.server.posts, [])
        self.job('delete').check_returncode()
        self.assertEqual(self.server.posts, [('stop', b'')])
