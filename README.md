# Amp Orbs for Home Assistant

Run one disposable [self-hosted Amp orb](https://ampcode.com/docs/orbs/self-hosted) at a time on Home Assistant OS. These experimental apps build locally on installation and need no Amp account key.

## New installations

1. In Home Assistant, open **Settings → Apps → App store**.
2. Add `https://github.com/lox/home-assistant-amp-orbs` as a repository.
3. Install **Amp Orb Provider** and [Amp Orb Worker](orb_worker/DOCS.md). Leave the worker stopped. Follow the [provider setup and smoke test](orb_provider/DOCS.md) to connect Amp. Re-enter the provider token after each provider restart.

The ordinary worker can reach the LAN but has no live configuration mount. The optional [Home Assistant admin worker](orb_admin/DOCS.md) gives everyone who can select it control of Core and write access to `/config`, including secrets. Admin dispatch is off by default.

## Existing installations

If you installed the orb apps from `lox/home-assistant-amp-runner`, **keep the original repository entry**. GitHub redirects Git fetches. Home Assistant derives app IDs from the configured URL, so adding the new URL creates a separate set of apps. Install all workers and the provider from the same entry.

The legacy Amp Runner app is retired. If you still use it, follow the [migration steps](orb_admin/DOCS.md) before enabling admin access.
