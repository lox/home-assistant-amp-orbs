# Amp Orb Provider (experimental)

Test [self-hosted orbs](https://ampcode.com/docs/orbs/self-hosted) on a spare Home Assistant OS system first. This provider runs one trusted job at a time using Supervisor's app Unix socket. Home Assistant builds each app locally on installation.

## Before installing

- If Amp Runner is installed, [retire it](https://github.com/lox/home-assistant-amp-orbs/blob/main/README.md#retire-amp-runner) before starting this provider, even for standard orbs.
- Use a recent Supervisor with `SUPERVISOR_SOCKET` and `supervisor_api_tcp` support. Keep protection mode on. Allow outbound HTTPS and WebSockets to Amp.
- The provider holds a long-lived provider token in memory and has Supervisor `manager` access. Treat it as an administrator. Trust every app with manager access: managers can control other apps.
- The worker has no `/config` mapping, Home Assistant API permission or Supervisor manager role. It does have passwordless sudo inside its container, normal app networking (including LAN reachability), and its own Supervisor socket with basic app access. This is not a sandbox for untrusted workloads. Check Amp secrets, repository setup and integrations before choosing a provider. A workspace provider is available to workspace members.

## Orb types and upgrades

From provider 0.0.3, add `standard` as the default orb type in Amp Settings → Orbs → Edit provider, even for standard-only installations. Configure it before upgrading. A missing or unknown type now stops the spawn instead of starting the ordinary worker. After upgrading, supply the provider token again as in step 3 below.

The provider logs the requested supported type and target worker, and rejects a type change for the same orb ID until Amp sends `delete`. Pausing or archiving keeps that binding. Older paused orbs have no saved type: their first accepted spawn after upgrade establishes it. For a mismatch, check the thread's type in Amp and the spawn output. Start a fresh thread with the intended type if needed. Never make `ha-admin` the default.

## Optional Home Assistant access

Leave `allow_ha_admin` off for ordinary use. Only the `ha-admin` orb type with this option enabled can start the separate [admin worker](https://github.com/lox/home-assistant-amp-orbs/blob/main/orb_admin/DOCS.md). Follow its migration instructions before enabling it. Both workers share one slot. Disabling the option blocks future admin starts, but does not stop an active worker.

## Smoke test

1. Install **Amp Orb Worker** and **Amp Orb Provider** from the same repository in Settings → Apps. Leave both on manual start, with watchdog off. Do not start the worker yourself.
2. In [Amp Settings → Orbs](https://ampcode.com/settings/orbs), add a personal provider for the first test. Set its default type to `standard` and keep built-in orbs as your account default. For a shared Space later, use a workspace provider instead. Run only one provider per token.
3. Start the provider. Wait for `Waiting for the provider token on stdin` in its log. From a trusted admin terminal app with Bash, curl, manager access and `SUPERVISOR_SOCKET`, run the following after replacing `REPO_orb_provider` with the provider's exact slug from its app URL. Enter the provider token (`aop_live_…`) at the hidden prompt. Never use an account key or paste a token into app options, automations or chat. Supervisor can log options even for password fields.

   ```bash
   (
     set +x
     read -rs -p 'Provider token: ' token || exit 1
     echo
     printf '%s' "$token" | curl -q -fsS --unix-socket "${SUPERVISOR_SOCKET:?}" \
       --data-binary @- http://supervisor/addons/REPO_orb_provider/stdin
   )
   ```

   Confirm Amp shows the provider online. Repeat this step after each provider restart. If you tested an earlier build with a token in options, revoke that token and reinstall the provider with clean data first.

4. Start one projectless thread on that provider. Run `id -un; uname -m; test ! -e /config && echo no-config`. Expect `user`, `aarch64` on Green and `no-config`. Check the worker started and watch available memory, disk and Core responsiveness. There is no hard resource limit. Stop if Core suffers.
5. Create a marker in the worker home, pause the orb and verify the worker stops. Resume and confirm the marker is gone. Delete the test thread and verify the worker stops again. A second concurrent orb should fail as busy. A successful stdin write alone does not prove Amp connected.

The hook sends only the short-lived orb token to worker stdin. The provider remembers the orb ID and token digest for retries. A fresh spawn rebuilds the worker container from its installed image. Snapshots, disk resume, alternate images and custom Amp servers are unsupported. Save work outside the worker before pausing. Do not put secrets in `/data`: the worker excludes it from Supervisor backups but only clears it at next start, not on delete.

To roll back, delete the test thread while the provider is online, stop both apps, revoke the provider in Amp and uninstall both apps including their private data. Stopping the provider alone does not stop an active worker. If a job was interrupted, stop the worker manually before trying again.

## Offline checks

Run `python3 -B -m unittest -v test_orbs` from the repository root for fake Supervisor lifecycle tests. Run `.buildkite/test-orbs` with Docker to build all three images and exercise both workers with a fake Amp executable and no network. Neither test requires Amp credentials.
