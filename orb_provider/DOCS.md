# Amp Orb Provider (experimental)

**Every job has Home Assistant admin access.** Anyone who can select this provider can control devices and write live `/config`, including secrets. A workspace provider gives every workspace member that choice. Keep your usual default orb elsewhere. Review injected credentials, project setup scripts and tools before using this provider.

Test on a spare Home Assistant OS system first. Use a recent Supervisor with `SUPERVISOR_SOCKET` and `supervisor_api_tcp` support. Allow outbound HTTPS and WebSockets to Amp. The provider uses Supervisor’s `manager` role. Trust only administrators with manager access or the setup UI: replacing the token connects the machine to a different queue.

## Upgrade from a typed provider

Version 0.0.5 retires **Amp Orb Worker** (`orb_worker`). Keep **Amp Home Assistant Admin Worker** (`orb_admin`). The old `allow_ha_admin` setting does not grant access to untyped jobs.

1. Verify a backup including the old app images and independent HA access. Pause dependent schedules, save work and let jobs finish. Check both workers are stopped. Keep the original repository entry, old Amp provider and its token securely for rollback.
2. On 0.0.4, choose **Remove token** in the provider Web UI, then stop the provider. On 0.0.3, stopping the provider clears its in-memory token. Uninstall the standard worker and update the provider. Leave `admin_only` off.
3. Follow setup below with a **new** Amp provider. Do not clear the types on the old provider: removing a type stops its threads. The hook rejects explicit `standard` or unknown types and remembers old standard bindings even after delete. An old job with neither a binding nor a type is indistinguishable from a new job. A separate queue keeps those jobs away from the admin worker.
4. Existing threads keep their provider. Save any disposable work before using **Change Orb** on each trusted admin thread to select the new provider without a type. Never move standard threads to admin access. Repeat the cold resume check on a migrated thread. Update routing and verify each attached schedule runs on the new provider before retiring the old one.

## Setup and smoke test

1. [Retire Amp Runner](https://github.com/lox/home-assistant-amp-orbs/blob/main/README.md#retire-amp-runner) if installed. Install **Amp Orb Provider** and **Amp Home Assistant Admin Worker** from the same repository. Keep protection on. Enable **Start on boot** only for the provider. Leave the worker stopped with watchdog off.
2. In [Amp Settings → Orbs](https://ampcode.com/settings/orbs), add a dedicated provider with **Orb types empty**. Prefer a personal provider unless the entire workspace is trusted. Run only one controller per token.
3. Start the provider. Over trusted HTTPS, open **Open Web UI**, paste the provider token and choose **Save and connect**. Never supply an Amp account key or put tokens in options, automations or chat. Check the provider name in Amp before enabling `admin_only` in the HA app configuration. Save and restart the provider. This allows all new untyped jobs to use the admin worker.
4. Start a projectless thread on that provider. Read `/config/AGENTS.md` first if present. Run `id -un` and `ha-api /`. Expect `user` and `{"message":"API running."}`. Check Core responsiveness and free memory: there is no hard resource limit.
5. Let the thread pause. Confirm the worker is stopped in HA, then ask the **same thread** to repeat the read. Check the worker starts and the API responds again. The worker home resets; `/config` persists. A concurrent thread should fail as busy.

## Managing the connection

The provider stores the token unencrypted in its private `/data/provider-token` (mode `0600`), outside `/config`. Host administrators can still access it. Supervisor backups exclude the token and temporary files. Keep a separate copy in a password manager for restores.

**Connected to Amp** means the CLI reports ready. Verify the actual queue with a test job. If the CLI exits, the app retries after 30 seconds. Before saving any token, drain jobs, disable `admin_only` and restart the provider. **Replace and reconnect** overwrites the saved token before validation. Verify the intended provider in Amp before re-enabling `admin_only` and restarting. **Remove token** always disconnects and deletes the local copy. Neither action revokes the old token in Amp or stops an active worker.

The hook passes only the short-lived thread credential to worker stdin. It stores the active orb ID and token digest for retries. Snapshots, disk resume, alternate images and custom Amp servers are unsupported.

## Roll back

Pause schedules and drain jobs. Verify the worker stopped, disable `admin_only`, remove the new token and stop the provider. Uninstall the upgraded provider before restoring the old apps from a backup containing their images. An in-place restore may rebuild from current sources. Reconnect the original typed provider with its own token and verify a typed job before moving trusted threads back and restoring routing. Revoke the new token in Amp. Restore live configuration separately if needed.

## Offline checks

Run `python3 -B -m unittest -v test_orbs` for lifecycle tests against a fake Supervisor. With Docker, run `.buildkite/test-orbs` to build both images and exercise the worker offline with a fake Amp executable. Neither requires Amp credentials.
