# Amp Orb Provider (experimental)

Test [self-hosted orbs](https://ampcode.com/docs/orbs/self-hosted) on a spare Home Assistant OS system first. This provider runs one trusted job at a time using Supervisor's app Unix socket. Home Assistant builds each app locally on installation.

## Before installing

- If Amp Runner is installed, [retire it](https://github.com/lox/home-assistant-amp-orbs/blob/main/README.md#retire-amp-runner) before starting this provider, even for standard orbs.
- Use a recent Supervisor with `SUPERVISOR_SOCKET` and `supervisor_api_tcp` support. Keep protection mode on. Allow outbound HTTPS and WebSockets to Amp.
- The provider has Supervisor `manager` access. Treat it as an administrator. Trust every app with manager access: managers can control other apps. Only trusted Home Assistant administrators should have access to the setup UI: replacing the token can connect this machine to another Amp provider.
- The worker has no `/config` mapping, Home Assistant API permission or Supervisor manager role. It does have passwordless sudo inside its container, normal app networking (including LAN reachability), and its own Supervisor socket with basic app access. This is not a sandbox for untrusted workloads. Check Amp secrets, repository setup and integrations before choosing a provider. A workspace provider is available to workspace members.

## Orb types and upgrades

From provider 0.0.3, add `standard` as the default orb type in Amp Settings → Orbs → Edit provider, even for standard-only installations. Configure it before upgrading. A missing or unknown type stops the spawn instead of starting the ordinary worker.

Provider 0.0.4 replaces stdin setup with an admin-only Home Assistant ingress page. Let active jobs finish before updating. Older versions kept the token in memory, so enter it once in step 3 after the upgrade. Check **Start on boot** on existing installations: Home Assistant may retain the previous manual setting.

The provider logs the requested supported type and target worker, and rejects a type change for the same orb ID until Amp sends `delete`. Pausing or archiving keeps that binding. Older paused orbs have no saved type: their first accepted spawn after upgrade establishes it. For a mismatch, check the thread's type in Amp and the spawn output. Start a fresh thread with the intended type if needed. Never make `ha-admin` the default.

## Optional Home Assistant access

Leave `allow_ha_admin` off for ordinary use. Only the `ha-admin` orb type with this option enabled can start the separate [admin worker](https://github.com/lox/home-assistant-amp-orbs/blob/main/orb_admin/DOCS.md). Follow its migration instructions before enabling it. Both workers share one slot. Disabling the option blocks future admin starts, but does not stop an active worker.

## Smoke test

1. Install **Amp Orb Worker** and **Amp Orb Provider** from the same repository in Settings → Apps. Enable **Start on boot** for the provider. Keep workers on manual start with watchdog off. Do not start them yourself.
2. In [Amp Settings → Orbs](https://ampcode.com/settings/orbs), add a personal provider for the first test. Set its default type to `standard` and keep built-in orbs as your account default. For a shared Space later, use a workspace provider instead. Run only one provider per token.
3. Start the provider. As a Home Assistant administrator over a trusted HTTPS connection, select **Open Web UI**, paste the provider token (`aop_live_…`) and choose **Save and connect**. Never paste an account key or put a token in options, automations or chat. Wait for **Connected to Amp**, then restart the idle provider and verify it reconnects without another prompt.
4. Start one projectless thread on that provider. Run `id -un; uname -m; test ! -e /config && echo no-config`. Expect `user`, `aarch64` on Green and `no-config`. Check the worker started and watch available memory, disk and Core responsiveness. There is no hard resource limit. Stop if Core suffers.
5. Create a marker in the worker home, pause the orb and verify the worker stops. Resume and confirm the marker is gone. Delete the test thread and verify the worker stops again. A second concurrent orb should fail as busy.

## Managing the connection

The provider stores the token unencrypted in its private `/data/provider-token` (mode `0600`), outside `/config`. Host administrators can still access it. Supervisor backups exclude the token and temporary files. Keep a separate copy in a password manager for restores. Remove the token before downgrading to versions without this exclusion.

**Connected to Amp** means the CLI reports ready, not that a worker is running. If the CLI exits, the app retries after 30 seconds. If it stays disconnected, check outbound connectivity and the token in Amp. **Replace and reconnect** overwrites the saved token before Amp validates it. **Remove token** disconnects the provider and deletes the local copy. Neither action revokes the old token in Amp or stops an active worker. Drain jobs first and revoke retired tokens separately.

The hook sends only the short-lived orb token to worker stdin. The provider remembers the orb ID and token digest for retries. A fresh spawn rebuilds the worker container from its installed image. Snapshots, disk resume, alternate images and custom Amp servers are unsupported. Save work outside the worker before pausing. Do not put secrets in `/data`: the worker excludes it from Supervisor backups but only clears it at next start, not on delete.

To roll back, delete the test thread while the provider is online, stop both apps, revoke the provider in Amp and uninstall both apps including their private data. Stopping the provider alone does not stop an active worker. If a job was interrupted, stop the worker manually before trying again.

## Offline checks

Run `python3 -B -m unittest -v test_orbs` from the repository root for fake Supervisor lifecycle tests. Run `.buildkite/test-orbs` with Docker to build all three images and exercise both workers with a fake Amp executable and no network. Neither test requires Amp credentials.
