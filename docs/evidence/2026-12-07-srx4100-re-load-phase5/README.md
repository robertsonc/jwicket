# SRX4100 routing-engine load, phase 5: recovery and cleanup, 2026-12-07

**Result: the device's configuration is back to the last commit before the load rig, the session table is back to its idle size, and the canary was clean for 10 minutes. Owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)). Nothing passes.** This is phase 5 of the [routing-engine load plan](../../test-plans/srx4100-re-load.md), after [phase 2](../2026-12-07-srx4100-re-load-phase2/README.md). Phases 3 and 4 have not run; phase 4 needs section 5.8 of Spec 004 built.

## Go

The owner approved phase 5 in chat on 2026-12-07, to run once the phase 2 record and the cap change had merged ([#45](https://github.com/robertsonc/jwicket/pull/45) and [#46](https://github.com/robertsonc/jwicket/pull/46)). Claude Code ran it.

## Steps (UTC)

1. **Generator off.** It had been at 0 since the end of phase 2 (06:36:13). At 13:17:29 `srxload status` read target 0, and the device held 49 valid sessions.
2. **Nobody signed out:** no one signed in to J-Wicket during phases 2 and 5, because the reads were emulated.
3. **Configuration check.** Before any change, `show | compare rollback 2` against the commit before the rig (2026-12-06, the phase 0 probe removal) showed only the rig's additions:
   - global address-book entries `LAB-LOAD-GEN` and `LAB-LOAD-SINK`;
   - policy `LAB-LOAD-GEN-to-SINK` (from zone `inet-sim-1` to zone `inet-sim-2`).
4. **Removal.** In `configure private` the three were deleted, after which `show | compare rollback 2` was empty and `commit check` succeeded. Committed with `commit confirmed 5` at 13:17:5x.
5. **Checks inside the 5 minutes:**
   - the ping lost 0 of 5;
   - Security Director Cloud's `outbound-ssh` stayed established;
   - J-Wicket answered 200 over TLS on its port;
   - five-second idle was 74;
   - no `LAB-LOAD` line remained in the configuration.
6. **Confirmed** with `commit` at 13:18:10. Afterwards `show | compare rollback 4`, against the same pre-rig commit, was empty.
7. **Canary for 10 minutes** (13:18:24 to 13:28:24): a ping every second, and every minute a timed `show version`, routing-engine idle, the session count, the Security Director Cloud connection and the alarm count.

## Results

- **Ping:** 0 of 600 lost; average 3.26 ms, max 38.5 ms.
- **`show version`:** 1.06 to 1.32 s, every run answered. Phase 2's run before the load was 1.24 s.
- **Five-second idle:** 61 to 78, median 75.
- **Valid sessions:** 19 to 64, the device's own traffic with no load.
- **`outbound-ssh`:** up at every check.
- **Alarms:**
  - The two minor alarms (Juniper AV and IDP-SIG licenses about to expire) cleared with the cleanup commit.
  - They came back at 07:52:04 device time (about 13:18:34 UTC on the desk, since the device clock runs about 33.5 minutes fast), 24 s after the confirming commit.
  - The same two had appeared about 13 s after the rig's own commit on 2026-12-06.
  - So they look like a license re-check run on commit, not something the load or the cleanup caused (**inferred**). They are the same baseline as before phase 2.

## Left in place (not on the device)

- The load host's generator and sink containers, and their Docker networks on the lab server, belong to the rig. They are idle (target 0), and the SRX no longer permits their traffic.
- The trunk for the two load VLANs on the edge switch's lab-server port.

Both are outside the SRX's configuration, which is all this plan's cleanup row covers. Running phase 3 or 4 again needs the policy committed again, with its own go.

## Raw

- `raw/canary.txt`: the minute checks.
- `raw/ping-mgmt.raw.txt`: the ping, with times in desk local time (UTC−6). The address is redacted.
