# Amp HA Bridge (experimental)

Every Amp thread in the configured workspace that can reach the bridge gets the same climate reads and writes, including multiplayer threads and threads outside the Wandi Space. Only enable this for a trusted workspace. The bridge checks thread identity, not who typed a message. It cannot enforce human approval. Get approval before changing the house.

## Test with simulated temperatures first

1. Install **Amp HA Bridge** from `lox/home-assistant-amp-runner` and update **Amp Orb Worker** to 0.0.2 while the worker is stopped. The worker uses this repository's internal hostname `ab052016-ha-bridge:8443`. No host port is published. Leave protection on.
2. Set `workspace_id` to the exact Amp workspace ID, not its name. In a trusted orb in the intended workspace, this prints only the ID from the [Amp identity](https://ampcode.com/docs/orbs/handling-secrets), never the token. Check that it matches your intended workspace before saving.

   ```bash
   set +x
   amp orb id-token --audience urn:amp-ha:setup --ttl-seconds 60 | jq -Re 'split(".")[1] | gsub("-"; "+") | gsub("_"; "/") | @base64d | fromjson | .workspace_id'
   ```

3. Keep `live` off. Start the bridge. Copy the **public** `sha256//…` pin from its startup output to the worker's `bridge_pin` option. Never copy a private key or token. The bridge grants no access without a signed token. The pin authenticates the server, not the client.
4. Launch a new workspace orb on the Green. Run `ha set-night 21.5` then `ha hvac`. Expect `live: false`, day 23 and night 21.5. The simulated targets reset when the bridge restarts. The app has a Home Assistant API grant even in simulation, but the handler does not open the Supervisor socket in that mode.

## Live targets affect both heating and cooling

After approval, enable `live` and restart **only the bridge**. Confirm `ha hvac` says `live: true` and compare the readings with the dashboard before any change. These commands run inside the orb, not in Home Assistant's admin terminal.

| Command | Effect |
| --- | --- |
| `ha temperature` | Main house average, not necessarily Auto's control temperature |
| `ha weather` | Outdoor temperature selected by the HVAC automation |
| `ha hvac` | AC mode and action, control temperature, heating and cooling thresholds, day and night targets. Unknown readings are null. |
| `ha set-day 23 --live` | Set `input_number.hvac_target_temp` and read it back |
| `ha set-night 20.5 --live` | Set `input_number.hvac_target_temp_night` and read it back |

Use 18–28 °C in half-degree steps, e.g. `22` or `22.5`. Only writes require `--live` in live mode. A mode mismatch fails authentication. These helpers move both Auto thresholds and can trigger heating or cooling at a later evaluation. They do not immediately switch on the AC, change mode or control the flat. A failed or timed-out write may have reached HA. Check `ha hvac` before retrying.

## Trust and rollback

The worker pins the bridge TLS public key and asks Amp for a 60-second signed token scoped to the pin, command and write value/mode. The bridge checks Amp's RS256 signature, issuer, audience, lifetime, workspace and thread. It rejects repeated write token IDs in memory until expiry or restart. Signing keys refresh after five minutes on demand. Only the bridge can call the Core proxy through its Supervisor socket in this pair. Treat the bridge as privileged: its HA grant is broader than the commands. It has no manager role or configuration mount. The worker still has sudo and LAN access.

Stop the bridge to revoke access. Clearing the worker pin alone does not revoke access. Restore previous targets from the dashboard if needed. Reinstalling the bridge without its private data or restoring a backup generates a new key: replace the worker pin before its next launch.

For offline tests install `ha_bridge/requirements.txt` in Python 3.13 and run `python -B -m unittest -v test_bridge` at the repository root. These tests use local signing keys, HTTPS and a fake Supervisor socket.
