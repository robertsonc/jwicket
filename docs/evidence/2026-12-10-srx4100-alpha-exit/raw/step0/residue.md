# v0.1.0.dev7, commit 19f958714d5004b5d77da0a274315b8d299fe474, payload 89ae3d36fd0953d5. Step 0 item 4: the residue list as sent to the owner (redacted copy: account names are the record's placeholders).
# Step 0, item 4: residue list (dev7 run, pre-flight 2026-12-10)

Secrets, keys and password hashes are shown as `<redacted>`. This copy uses the record's placeholders for
account names and addresses, so the names and the bracketed pseudonyms coincide.

## No reference

The reference of item 3 has rotated out. `show system commit` (raw/01-show-system-commit.txt) holds
50 entries, 0 to 49; the oldest, 49, is 2026-12-06 17:02:19 CST ("lab Q-LOAD-04 phase 0
cpu_source_probe delete run 2"). No entry from 2026-11-24 or earlier remains, so no
`private/reference.conf` was saved and no diff against the state before J-Wicket was possible.

The only older saved configuration the device lists is the **rescue configuration**, 2025-11-12
23:46:23 CST by root via netconf (last line of the commit list). It was not read. Whether it, or
another configuration saved before 2026-11-24, serves as the reference is the owner's choice.

So, as the plan says for this case, the list below is J-Wicket's own lines in the current
configuration (`private/current.conf`, `private/current.set`, read 2026-12-10T23:12Z desk time;
extract in raw/23-jwicket-lines-redacted.txt), plus one item outside the plan's list. As
supplementary history, `show system rollback compare 49 0` (raw/22-rollback-compare-49-0.txt)
shows what changed from 2026-12-06 to now.

dev6's three `jwicket*.py` application entries (checksum `53f46d2a7776…`, `daemonize`,
`respawn-on-normal-exit`, `username jwicket`) are excluded, as the plan says.

## Items

| # | Current lines (set form) | Plan's expected item | Notes from the history |
| --- | --- | --- | --- |
| R1 | `set system scripts language python3` | Yes: first expected item (J-Wicket's by the receipt; expected to stay at step 6, known risk 1) | Removed by the QA sweep's commit 14/13 (2026-12-07 18:37 CST, "remove the J-Wicket 9443 lab filter and language python3") and re-added later by the M3 install; present at both 49 and 0. Whether the state before J-Wicket had it is unknown without a reference. |
| R2 | The `system extensions extension-service application` container | Yes: second expected item (expected to stay empty at step 6, known risk 2) | It now holds only dev6's three entries. Whether it existed before J-Wicket is unknown without a reference. |
| R3 | `set system login user ACCOUNT_TEMP full-name "Temporary Q-LOAD-03 account, remove after the run"`, `uid 2022`, `class CLASS_RW` (no authentication) | Yes: `ACCOUNT_TEMP` | Commit 2, 2026-12-08 07:33:27 CST by jwicket ("Q-LOAD-03: temporary account ACCOUNT_TEMP, no password set here"); raw/22-rollback-compare-3-2.txt. |
| R4a | `set system login class CLASS_RW permissions [configure security-control view view-configuration]` | Yes: `CLASS_RW` | Added after 2026-12-06 (compare 49 0). |
| R4b | `user ACCOUNT_RO` uid 2019, class `read-only`, `encrypted-password "<redacted>"` | Yes: `ACCOUNT_RO` (the sign-in matrix's `ro`) | Commits 26/25, 2026-12-07 14:30 CST by root ("password-only J-Wicket lab accounts"). Also step 5's restricted operator candidate: it stays until step 5 is done. |
| R4c | `user ACCOUNT_ROOT` uid 2020, class `super-user`, `encrypted-password "<redacted>"` | Yes: `ACCOUNT_ROOT` (the sign-in matrix's `root`, super-user with a password) | Commits 26/25. |
| R4d | `user ACCOUNT_RW` uid 2021, class `ACCOUNT_RW`, `encrypted-password "<redacted>"` | Yes: `ACCOUNT_RW` | Commits 26/25. |
| R4e | `user ACCOUNT_RO2` uid 2016, class `read-only`, `ssh-ed25519 "<redacted>"` | Yes: `ACCOUNT_RO2` | Commits 40/39, 2026-12-07 13:50 CST by root ("key-only J-Wicket lab operators"). |
| R4f | `user ACCOUNT_ROOT2` uid 2017, class `super-user`, `ssh-ed25519 "<redacted>"` | Yes: `ACCOUNT_ROOT2` | Commits 40/39. |
| R4g | `user ACCOUNT_RW2` uid 2018, class `ACCOUNT_RW`, `ssh-ed25519 "<redacted>"` | Yes: `ACCOUNT_RW2` | Commits 40/39. |
| R5a | `user jwicket` uid 2014, class `super-user`, two `ssh-ed25519 "<redacted>"` keys | Yes: the account `jwicket` and its keys (the uninstaller removes neither) | The second key is the QA sweep's container key, commits 12/11, 2026-12-07 18:46 CST. The first predates entry 49. This is also the installer and daemon account for steps 1 to 6. |
| R5b | `set system services netconf ssh rate-limit 32`, `set system services netconf rfc-compliant` | Yes: `system services netconf ssh`, "if the reference lacks it" | Unchanged across 49..0. Without a reference, whether it predates J-Wicket cannot be shown here (the plan says it was present before the QA sweep's install). |
| R6 | `set security log report` | **No: not in the plan's expected list** | Commits 1/0, 2026-12-08 11:21:32 and 11:22:33 CST by jwicket, "on-box security log report for report-entry parsing (finding 1)" (raw/22-rollback-compare-2-0.txt). A lab change made for J-Wicket's testing, after the dev6 upgrade. It is the newest commit on the device. |

## Expected items not present

- Lab filter on port 9443 (`JWICKET-9443-LAB` on fxp0): absent. The QA sweep's commit 14/13 removed
  it; compare 49 0 shows the removal, and the current configuration has no `firewall` stanza.

## Related observations (not residue items)

- `system root-authentication encrypted-password "<redacted>"` is present, as expected on any Junos
  device; it is not a J-Wicket line and cannot be compared without a reference.
- Known risk 5 applies now: commits 2, 1 and 0 (by other means) are newer than the dev6 installer's
  commits 3 to 6. The dev6 image's `status` printed "Commit history and the workstation receipt
  disagree about what this installer added." (raw/30-lab-item2.txt).
