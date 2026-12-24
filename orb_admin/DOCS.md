# Amp Home Assistant Admin Worker (experimental)

Every job can control Home Assistant and write live `/config`, including secrets. Jobs have passwordless sudo, LAN access, the Core API and Supervisor’s `homeassistant` role. The worker has no Docker socket or manager role. The separate provider holds the provider token and sends only a short-lived thread credential to this worker.

Follow the [provider setup and upgrade guide](https://github.com/lox/home-assistant-amp-orbs/blob/main/orb_provider/DOCS.md). Keep protection enabled and watchdog off. Leave this app stopped. The provider starts it on demand and stops it on pause. Save work outside the disposable home directory. Do not put secrets in `/data`: the worker clears it except for `options.json` on the next start, not on delete.

Read `/config/AGENTS.md` first if present. Use absolute paths for live files and `sudo` for protected files. `ha-api /path` reads Core REST endpoints relative to `/api`. A second argument posts JSON (use `-` for stdin). Only call services with approval. `ha-restart --confirm` checks the configuration before restarting Core. The helpers cannot enforce approval or prevent direct API calls.
