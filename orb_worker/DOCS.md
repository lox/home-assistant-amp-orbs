# Amp Orb Worker (experimental)

Install this alongside **Amp Orb Provider** from the same repository. Keep protection mode on, leave watchdog off and let the provider start and stop it. Do not enter credentials here. The worker waits up to 90 seconds for a thread token on stdin.

Jobs have sudo inside the container and can reach the LAN. Use trusted test jobs only. There is no live `/config` mount. Pausing discards the container. Anything a job puts in the worker's private `/data` can remain until the next start, when the worker clears everything except Supervisor's `options.json`. Do not use this app for storage.

See the provider's Documentation tab for setup, tests and removal.
