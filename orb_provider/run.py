"""Serve setup only through Home Assistant ingress and supervise the Amp CLI."""

import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time

if __package__:
    from .dispatch import request
else:
    from dispatch import request


TOKEN = Path('/data/provider-token')
HEALTH = '127.0.0.1:8098'
PAGE = Path(__file__).with_name('index.html').read_bytes()


def save_token(token):
    # Both the temporary file and final file match the Supervisor backup exclusion.
    with tempfile.NamedTemporaryFile(dir=TOKEN.parent, prefix=TOKEN.name, delete=False) as tmp:
        try:
            tmp.write(token)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(tmp.name, TOKEN)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


class Provider(HTTPServer):
    process = None
    retry_at = 0
    timeout = 1

    def verify_request(self, request, client_address):
        return client_address[0] == '172.30.32.2'  # Supervisor ingress only

    def stop(self):
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process = None

    def reconcile(self):
        if self.process and self.process.poll() is not None:
            self.process = None
            self.retry_at = time.monotonic() + 30
            print('Amp provider exited. Retrying in 30 seconds.', flush=True)
        if not self.process and TOKEN.exists() and time.monotonic() >= self.retry_at:
            self.process = subprocess.Popen(
                ['amp', 'orb', 'provider', '--health-address', HEALTH, '/opt/provider/dispatch.py'],
                env=dict(os.environ, AMP_ORB_PROVIDER_TOKEN=TOKEN.read_text()),
                stdin=subprocess.DEVNULL,
            )

    def status(self):
        if not TOKEN.exists():
            return 'empty'
        if not self.process:
            return 'retrying'
        conn = http.client.HTTPConnection(HEALTH, timeout=1)
        try:
            conn.request('GET', '/readyz')
            if conn.getresponse().status == 200:
                return 'connected'
        except (OSError, http.client.HTTPException):
            pass  # The CLI may still be starting its health listener.
        finally:
            conn.close()
        return 'connecting'


class Setup(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass  # Never log request details.

    def reply(self, status, body=b'', content_type='text/plain'):
        self.send_response(status)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; "
                         "style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'self'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/status':
            self.reply(200, self.server.status().encode())
        elif self.path == '/':
            self.reply(200, PAGE, 'text/html')
        else:
            self.reply(404)

    def do_POST(self):
        # Cross-origin forms cannot set this header. Do not enable CORS.
        if self.headers.get('X-Amp-Setup') != '1':
            return self.reply(403)
        try:
            if self.path == '/save':
                length = self.headers.get('Content-Length', '')
                if not length.isdecimal() or len(length) > 4 or not 0 < int(length) <= 4096:
                    return self.reply(400)
                body = self.rfile.read(int(length))
                token = body.strip()
                if len(body) != int(length) or not re.fullmatch(rb'aop_live_[!-~]+', token):
                    return self.reply(400)
                # Never carry admin approval over to a different provider queue.
                try:
                    options = request('self/info', timeout=5)['options']
                except (SystemExit, http.client.HTTPException, ValueError, KeyError, TypeError):
                    return self.reply(503)
                if options.get('admin_only') is not False:
                    return self.reply(409)
                save_token(token)
            elif self.path == '/remove':
                TOKEN.unlink(missing_ok=True)
            else:
                return self.reply(404)
        except OSError:
            return self.reply(500)
        self.server.stop()
        self.server.retry_at = 0
        self.reply(204)


if __name__ == '__main__':
    if not Path(os.environ.get('SUPERVISOR_SOCKET', '')).is_socket():
        raise SystemExit('This provider needs Supervisor Unix socket support')
    with Provider(('', 8099), Setup) as server:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        try:
            while True:
                server.reconcile()
                server.handle_request()
        finally:
            server.stop()
