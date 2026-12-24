# Amp Orbs for Home Assistant

Run one disposable [self-hosted Amp orb](https://ampcode.com/docs/orbs/self-hosted) at a time on Home Assistant OS. These experimental apps build locally on installation and need no Amp account key.

**Everyone who can select this provider can control Home Assistant and write to live `/config`, including secrets.** Use a personal provider unless you trust the whole workspace with that access. Keep your usual default orb elsewhere.

## New installations

1. In Home Assistant, open **Settings → Apps → App store**.
2. Add `https://github.com/lox/home-assistant-amp-orbs` as a repository.
3. Install **Amp Orb Provider** and [Amp Home Assistant Admin Worker](orb_admin/DOCS.md). Leave the worker stopped. Follow the [provider setup and smoke test](orb_provider/DOCS.md) to connect a dedicated provider with no orb types and enable `admin_only`.

## Existing installations

Provider 0.0.5 retires the standard worker. [Follow the migration guide](orb_provider/DOCS.md#upgrade-from-a-typed-provider) before updating. The old `allow_ha_admin` option does not enable the new provider.

**Keep the original repository entry** if you installed from `lox/home-assistant-amp-runner`. GitHub redirects fetches to the renamed repository. Home Assistant derives app IDs from the configured URL, so adding another URL creates a separate set of apps. Install both apps from the same entry.

### Retire Amp Runner

Removing the old app from the store does not uninstall it. The runner can still start at boot with an Amp account key, Supervisor manager access and writable `/config`.

1. Verify a backup and independent admin access. Pause dependent schedules, let active jobs finish and save any work you need.
2. Stop and uninstall **Amp Runner** including its data. Revoke its dedicated Amp and screenshot credentials. If a key was shared, move other consumers to replacement credentials before revoking it. Protect backups containing old credentials.
3. Follow the [provider setup](orb_provider/DOCS.md). Update job routing and verify access before resuming schedules.
