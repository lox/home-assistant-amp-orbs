# Amp Runner for Home Assistant

Run an [Amp](https://ampcode.com) runner directly on Home Assistant OS with controlled read/write access to the live Home Assistant configuration.

## Installation

1. In Home Assistant, open **Settings → Apps → App store**.
2. Add `https://github.com/lox/home-assistant-amp-runner` as a repository.
3. Install **Amp Runner**.
4. Add an Amp access token from [Amp security settings](https://ampcode.com/settings/security) to the app configuration.
5. Start the app and select its runner ID when creating an Amp thread.

See [the app documentation](amp_runner/DOCS.md) for the security model and operating guidance.

## Experimental self-hosted orbs

The [provider](orb_provider/DOCS.md) runs one disposable orb at a time without an Amp account key. The ordinary worker has no live configuration mount. To replace Amp Runner, the optional [Home Assistant admin worker](orb_admin/DOCS.md) gives trusted workspace members write access to `/config` and control of Core. Admin dispatch is off by default.
