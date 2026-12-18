# Changelog

## 0.1.6

- Add the `share_with_workspace` option, which starts the runner with `--share` so workspace members and shared Spaces can start threads on it. It is off by default. Use a workspace service-account key before turning it on, because other members' threads can read the Amp key.
- Start when `remote_control_terminal` is off; the app previously exited during startup unless it was on.

## 0.1.5

- Capture the full height of tall dashboards in `ha-screenshot`, which previously cut them off below the first screen.

## 0.1.4

- Add `ha-screenshot`, which renders a Home Assistant frontend page to PNG with headless Chromium, so agents can see dashboards.
- Add the optional `screenshot_token` option for the token `ha-screenshot` uses.

## 0.1.3

- Enable Home Assistant API access so the runner can read entity state instead of receiving 401 responses.
- Use the `manager` Supervisor role so the runner can create backups, which the `homeassistant` role forbids.

## 0.1.2

- Scrub credentials at the shell executable boundary after confirming Amp injects profile authentication after shell startup.

## 0.1.1

- Remove the Amp token from agent shell environments when newer Amp CLI versions load authentication from the persistent profile.

## 0.1.0

- Initial public release.
- Support Home Assistant OS on amd64 and aarch64.
- Provide guarded configuration validation, system information, and restart helpers.
- Keep Amp and Supervisor credentials out of agent command environments.
