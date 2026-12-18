# Amp Home Assistant Admin Worker (experimental)

Treat everyone who can choose this provider as a house administrator. A workspace provider gives every workspace member that choice. Orb types select workers, not people. Jobs have passwordless sudo, writable live `/config` (including secrets), LAN access, the Home Assistant API and Supervisor's `homeassistant` role. They can leave persistent changes and control devices. There is no Docker socket or manager role in this worker. The helpers are conveniences, not security boundaries.

The separate provider holds the provider token and passes only a short-lived thread credential to the worker. Check Amp's injected secrets, tools and project setup separately. Never supply an Amp account key to these apps. Test on a spare system first.

## Replace an existing runner

1. Make a verified backup and confirm independent access to the HA admin UI and a trusted terminal. Inventory runner-dependent schedules and instructions. Plan downtime for those jobs. Dashboard screenshots requiring the old runner's long-lived token are not available here.
2. Follow the [provider setup](../orb_provider/DOCS.md) with provider 0.0.2 or newer and the ordinary worker. Install **Amp Home Assistant Admin Worker** from the same repository. Leave workers stopped with protection on and watchdog off. In Amp Settings → Orbs → Edit provider, add `standard` (default) and `ha-admin`. Keep the workspace default unchanged. Never make `ha-admin` the default: Amp sends the default type even if nobody explicitly picked it.
3. Drain jobs and pause dependent schedules. Stop and uninstall Amp Runner including its data, revoke its Amp key and retire any dedicated screenshot credential. Protect backups containing old credentials. The provider rejects installed `*_amp_runner` apps even when stopped. It cannot verify revocation.
4. Set `allow_ha_admin: true` on the provider, restart it and re-enter its provider token via stdin as in the provider setup. Repeat token entry after every provider restart, including a host reboot. Confirm it is online before relying on scheduled jobs.
5. Start a projectless thread on this provider with type `ha-admin`. Read `/config/AGENTS.md` if present and follow the site's approval rules. Use `sudo` for protected files. Do not work from a stale Git checkout in `/config`.

   ```bash
   id -un
   sudo -n test -w /config
   ha-info | jq .result
   ha-api / | jq .message
   ha-check
   ```

   Expect `user`, a successful write permission check, `ok`, `API running.` and a successful configuration check. With approval, create and remove a harmless marker under `/config`. Pause and resume: the worker home should reset while live configuration persists. Delete the orb and confirm the worker stops. On `standard`, verify `/config` and `ha-api` are absent.
6. Compare `ha-api '/history/period/START?filter_entity_id=ENTITY&end_time=END&minimal_response&no_attributes'` with known history before moving schedules. Substitute ISO timestamps with URL-encoded offsets. Update routing, instructions and schedules to select the provider and `ha-admin` explicitly, then verify a fresh scheduled run.

`ha-api /path` reads Core REST endpoints relative to `/api`. A second argument posts JSON (use `-` for stdin). Only call services with approval. `ha-restart --confirm` checks the configuration before restarting Core. It cannot enforce approval or prevent direct API calls.

## Roll back

Pause dependent schedules. Delete the admin orb while the provider is online and verify the worker stopped, or stop it manually. Disable `allow_ha_admin`, restart the provider and re-enter its token for ordinary use. Remove the admin worker. Restore changed configuration separately if needed. If returning to Amp Runner, stop the provider and workers first, revoke the provider token, reinstall the runner with a new dedicated key and restore routing only after verifying access. Never reactivate an old key from a backup.
