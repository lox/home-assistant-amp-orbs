"""Run only inside a disposable admin image, with no volumes or network."""

from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
from socketserver import UnixStreamServer
import subprocess
from threading import Thread


class Supervisor(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        assert 'Authorization' not in self.headers
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        calls.append((self.command, self.path, body))
        result = {'result': 'ok', 'data': {}}
        status = 200
        if self.path == '/core/check' and sum(path == '/core/check' for _, path, _ in calls) == 1:
            status = 400
            result = {'result': 'error', 'message': 'Invalid configuration at line 42'}
        if self.path.startswith('/core/api/history/'):
            result = [[{'state': '37'}]]
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())

    do_POST = do_GET


calls = []
Path('/config').mkdir()
Path('/config/configuration.yaml').touch()
Path('/data').mkdir()
Path('/data/options.json').write_text('{}')
Path('/data/.previous').touch()
amp = Path('/usr/local/bin/amp')
amp.unlink()
amp.write_text('''#!/bin/bash
set -euo pipefail
[[ $* == 'orb bootstrap' && $USER == user && $EUID != 0 && $ORB_TOKEN == fake-thread ]]
[[ ! -e /data/.previous && -f /data/options.json && -z ${SUPERVISOR_TOKEN-}${AMP_API_KEY-}${AMP_ORB_PROVIDER_TOKEN-} ]]
sudo -n touch /config/admin-test
ha-info
ha-api '/history/period?filter_entity_id=sensor.soil' | jq -e '.[0][0].state == "37"'
echo '{}' | ha-api /services/test/example -
if ha-restart; then exit 1; fi
if reason=$(ha-restart --confirm 2>&1 >/dev/null); then exit 1; fi
[[ $reason == *'Invalid configuration at line 42'* ]]
ha-restart --confirm
''')
amp.chmod(0o755)
with UnixStreamServer('/run/fake-supervisor.sock', Supervisor) as server:
    Thread(target=server.serve_forever, daemon=True).start()
    subprocess.run(['/usr/local/bin/orb-admin'], input=b'fake-thread\n', timeout=20, check=True,
                   env=dict(os.environ, SUPERVISOR_SOCKET=server.server_address, AMP_API_KEY='fake',
                            SUPERVISOR_TOKEN='fake', AMP_ORB_PROVIDER_TOKEN='fake'))
    server.shutdown()
assert Path('/config/admin-test').exists()
assert calls == [('GET', '/core/info', b''), ('GET', '/core/api/history/period?filter_entity_id=sensor.soil', b''),
                 ('POST', '/core/api/services/test/example', b'{}\n'), ('POST', '/core/check', b''),
                 ('POST', '/core/check', b''), ('POST', '/core/restart', b'{}')], calls
print('Admin worker startup, configuration, history, service and restart checks passed')
