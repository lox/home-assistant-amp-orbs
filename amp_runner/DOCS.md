# Amp Runner

Amp Runner runs the Amp CLI on Home Assistant OS and registers it as a remote runner with `/config` as its working directory.

## Configuration

- `amp_api_key`: An Amp access token from [Amp security settings](https://ampcode.com/settings/security).
- `runner_id`: The runner name shown in Amp. Defaults to `homeassistant`.
- `remote_control_terminal`: Exposes terminal access through Amp remote control. Disabled by default.
- `share_with_workspace`: Shares the runner with your Amp workspace, as `amp --no-tui --share` does, so every workspace member, and Spaces shared with the workspace, can start threads on it. Disabled by default. Before turning it on, set `amp_api_key` to a full-access key of a dedicated workspace service account, never a personal access token, because other members' threads can read the key. The workspace must allow members to share runners, or the app fails to start. See the security model.
- `screenshot_token`: Optional. A Home Assistant long-lived access token that `ha-screenshot` uses to open the frontend. Create it for a dedicated non-administrator user, because the token can do anything that user can do in Home Assistant.

## Security model

- The app makes outbound connections to Amp and exposes no inbound network ports.
- The Amp token is a password option. At startup it is written to Amp's private persistent profile rather than exported to the runner process.
- The container's Bash launcher removes Amp and Supervisor credentials before agent shell commands execute.
- The runner remains a trusted root process inside the app container, not a security sandbox. It can access its own options and private profile.
- `/config` is mounted read/write. Startup verifies access with a temporary file before registering the runner.
- The app installs conservative agent guidance as `/config/AGENTS.md` only when that file does not already exist.
- The `manager` Supervisor role supports `ha-check`, `ha-info`, and guarded `ha-restart --confirm` commands, and lets the runner create backups. It also allows managing other apps, the host, and the app store, so treat the runner as an administrator of the Home Assistant installation.
- Home Assistant API access lets the runner read entity state and call services through `http://supervisor/core/api/` with the token in `/run/amp-runner/supervisor-token`.
- With `share_with_workspace` on, threads that other workspace members start get the same access as yours: read/write `/config`, including `secrets.yaml` and the credentials integrations store in `.storage`, the Supervisor `manager` role, and the Home Assistant API. They run as the same container user as the runner, so they can also read `amp_api_key` from the app options and Amp's profile, and act as that Amp account. This is why sharing needs a service-account key. Their threads are visible to the whole workspace. Turn the option off and restart the app to stop sharing; this does not undo changes those threads already made or revoke credentials they copied, so rotate the Amp key and any exposed Home Assistant or integration credentials if that matters.

## Operation

Use `ha-check` after configuration changes. Do not restart Home Assistant unless necessary and explicitly intended. The restart helper refuses to run without `--confirm`.

`ha-screenshot <path> <output.png>` renders a frontend page, such as `/lovelace/0`, with headless Chromium and writes a PNG, so agents can review dashboards after changing them. Chromium starts for one capture and exits afterwards; it is controlled over a pipe and opens no network port. By default the capture is 1280 pixels wide and as tall as the page; run `ha-screenshot --help` for options. JavaScript errors from the page are printed to standard error.
