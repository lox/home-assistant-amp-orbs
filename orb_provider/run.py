import json
import os
from pathlib import Path

token = json.loads(Path('/data/options.json').read_text())['provider_token']
if not token.startswith('aop_live_'):
    raise SystemExit('Configure an Amp orb provider token, not an account key')
if not Path(os.environ.get('SUPERVISOR_SOCKET', '')).is_socket():
    raise SystemExit('This prototype needs Supervisor Unix socket support')

os.environ['AMP_ORB_PROVIDER_TOKEN'] = token
os.execvp('amp', ['amp', 'orb', 'provider', '/opt/provider/dispatch.py'])
