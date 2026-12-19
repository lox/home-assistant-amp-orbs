# Amp Orbs for Home Assistant

Run one disposable [self-hosted Amp orb](https://ampcode.com/docs/orbs/self-hosted) at a time on Home Assistant OS. These experimental apps build locally on installation and need no Amp account key.

## New installations

1. In Home Assistant, open **Settings → Apps → App store**.
2. Add `https://github.com/lox/home-assistant-amp-orbs` as a repository.
3. Install **Amp Orb Provider** and [Amp Orb Worker](orb_worker/DOCS.md). Leave the worker stopped. Follow the [provider setup and smoke test](orb_provider/DOCS.md) to save a provider token once via **Open Web UI**. Enable **Start on boot** only for the provider.

The ordinary worker can reach the LAN but has no live configuration mount. The optional [Home Assistant admin worker](orb_admin/DOCS.md) gives everyone who can select it control of Core and write access to `/config`, including secrets. Admin dispatch is off by default.

## Existing installations

**Keep the original repository entry** if you installed from `lox/home-assistant-amp-runner`. GitHub redirects fetches to the renamed repository. Home Assistant derives app IDs from the configured URL, so adding another URL creates a separate set of apps. Install all workers and the provider from the same entry.

### Retire Amp Runner

Removing the old app from the store does not uninstall it. Even if you only need standard orbs, the runner can still start at boot with an Amp account key, Supervisor manager access and writable `/config`.

1. Verify a backup and independent admin access. Pause dependent schedules, let active jobs finish and save any work you need.
2. Stop and uninstall **Amp Runner** including its data. Revoke its dedicated Amp and screenshot credentials. If a key was shared, move other consumers to replacement credentials before revoking it. Protect backups containing old credentials.
3. Follow the [provider setup](orb_provider/DOCS.md) and test a standard orb. Only enable the [admin worker](orb_admin/DOCS.md) for trusted users who need live HA access. Update job routing and verify access before resuming schedules.
