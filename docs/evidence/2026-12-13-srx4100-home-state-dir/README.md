# SRX4100: a state directory in the daemon account's home, without root, 2026-12-13

**Owner-verified once the owner has checked it; never certified. This record passes no gate and
marks no gate or matrix cell.** It is the device evidence for
[ADR 0018](../../adr/0018-state-directory-in-the-accounts-home.md) (Proposed). The owner asked for
the test in chat on 2026-12-13: "Yes make a proposal and run the test". Claude Code ran it from the
desk as `jwicket`, using `jwicket`'s key. It made no configuration change, so the commit history is
unchanged since 2026-12-10 (`raw/01-shell.txt`, `show system commit`). Every directory it made was removed again.

## Setup

- Lab SRX4100, Junos 25.2R1-S1.4, standalone, veriexec `loaded active enforce`.
- The account `jwicket`: uid 2014, class `super-user`, groups `20`, `wheel` and `field`
  (`raw/01-shell.txt`, `id`). It is the account the installers use and the daemon runs as.
- J-Wicket was not installed at the time: `v0.1.0.dev7` was removed on 2026-12-10, and the
  `v0.1.0.dev8` install had not run.

## Results

| Read or action | Result | Raw |
| --- | --- | --- |
| Parents | `/var/home` root:wheel 755; `/var/home/jwicket` jwicket 755; `/var/db` root:wheel 755 | `01` |
| Filesystem | `/var/home/jwicket` and `/var/db` are on the same filesystem (`/dev/gpt/var`, 14G, 44% used) | `01` |
| Shell `mkdir -m 700 /var/home/jwicket/.jwicket-probe` | Made: `drwx------ jwicket 20` | `01` |
| A file inside: `touch`, `chmod 600` | `-rw------- jwicket 20` | `01` |
| `file make-directory /var/home/jwicket/.jwicket-probe` (Junos CLI, no shell) | Made, but mode 755 (`drwxr-xr-x`) | `02` |
| `file change-permission <dir> permission 700` | Mode 700 (`drwx------`) | `02` |
| `file delete-directory <dir>`, and shell `rm` and `rmdir` | Removed | `01`, `02` |
| The RPCs behind the CLI commands (`| display xml rpc`, which does not run them) | `make-directory` (`directory`), `file-change-permission` (`filename`, `permission`), `delete-directory` (`directory`) | `02` |
| Control: shell `mkdir` and `file make-directory` under `/var/db` | `Permission denied` both times, as recorded on 2026-11-25 | `01`, `02` |
| `python3 -c ...` from the shell, to read the account's home with `pwd` | Not run: `/usr/bin/python3: Operation not permitted` (veriexec refuses an interactive interpreter). The first attempt failed earlier, on the CLI's quoting | `01` |

So, on this device, `jwicket` can make, protect and remove a private directory in its own home
without root, with the Junos file commands alone (**verified**, this run). The same account cannot
make one under `/var/db` (**verified** again).

## Not shown here

- That the daemon, started by `extension-service` as `jwicket`, can find and use such a directory:
  J-Wicket was not installed, and the shell cannot run Python on this device.
- What Junos does to `/var/home/<user>` when the account is deleted or renamed, after a Junos
  upgrade, after `request system storage cleanup` or after `request system zeroize`: not tested.
- The RPCs over NETCONF or PyEZ. Only the CLI ran them; `| display xml rpc` names the RPCs, which
  is how the installers' RPC list is usually checked (inferred).
- Whether a new account's home exists before its first login. The lab accounts' homes are dated at
  the commit that created them (`raw/01-shell.txt`, last read: the homes of the accounts made on 2026-12-07 at 14:30 device time are dated 14:30), which suggests Junos makes the
  home at commit (inferred).
- A stray read-only command ran beside the test: `file show /var/home/jwicket/1 | display xml rpc`.
  It showed only the RPC, not the file (`02`).

## Files

- `raw/01-shell.txt`: `id`, the parents, `df`, the shell `mkdir`, file and removal, the
  `python3` attempts, the `/var/db` control, the commit history after the run, and the listing of `/var/home`.
- `raw/02-file-commands.txt`: the Junos file commands and their RPCs, removal, and the `/var/db`
  control.

Redactions: the management address is `LAB_MGMT_IP`. No secret, key or password was read.
