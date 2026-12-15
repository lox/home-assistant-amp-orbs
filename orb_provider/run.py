import os
from pathlib import Path
import sys

if not Path(os.environ.get('SUPERVISOR_SOCKET', '')).is_socket():
    raise SystemExit('This prototype needs Supervisor Unix socket support')

print('Waiting for the provider token on stdin', flush=True)
token = sys.stdin.readline().rstrip('\r\n')
if not token.startswith('aop_live_') or not token.isprintable():
    raise SystemExit('Expected an Amp orb provider token, not an account key')

os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
os.environ['AMP_ORB_PROVIDER_TOKEN'] = token
os.execvp('amp', ['amp', 'orb', 'provider', '/opt/provider/dispatch.py'])
