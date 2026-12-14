# ADR 0018: The state directory in the daemon account's home, made by the installer

Status: Accepted (2026-12-13, owner decision; confirmed by the merge of its pull request,
[PR 139](https://github.com/robertsonc/jwicket/pull/139)). Written by a contributor at the owner's
request in chat the same day ("Yes make a proposal and run the test"), after the owner asked whether
moving the state directory could avoid the root requirement altogether. It moves where J-Wicket's TLS key,
settings and audit trail live and changes the rules that protect them, so it is a security-relevant
change for the review queue of
[governance 2.6](../governance.md#26-interim-sole-maintainer), and the security reviewer (D1,
unnamed) has not reviewed it, so this acceptance counts toward no gate. Nothing here is built: today's
installers and daemon still use `/var/db/jwicket` and root's one-time step until it is implemented.

It supersedes [ADR 0011](0011-owner-decisions-lab-gated-install.md) decision 4 item 2
and [ADR 0012](0012-installer-design.md) decision 4 for new installs: the default state directory
moves, and the installer makes it. It reopens and answers
[Spec 006 open question 28](../specs/006-installation.md#21-open-questions-owner-decisions). It
extends [ADR 0015](0015-verified-installer-profiles.md)'s State row, which already accepts an
account-owned directory, but only as an alternative offered when `/var/db/jwicket` is not available.

## Context

J-Wicket keeps its settings, TLS certificate and key, log and audit trail in `/var/db/jwicket`. The
directory must be owned by the account the daemon runs as, with mode 0700. That account cannot create
it: on the lab SRX4100 (Junos 25.2R1-S1.4) both `mkdir` and `file make-directory` under `/var/db`
are refused with `Permission denied` (verified on 2026-11-25, and again on 2026-12-13). So every
first install needs root once, in the shell, outside Juniper support (Spec 006 section 9.3). The
installers print that step and refuse (R-STATEDIR) until it is done. It is the one manual step on
the way to a working install, and the one that asks for root, which the project otherwise never
uses. The uninstaller cannot remove the directory either, so every removal leaves it behind
([dev7 Alpha Exit run](../evidence/2026-12-10-srx4100-alpha-exit/README.md), step 6).

Junos gives each login account a home directory, `/var/home/<user>`, owned by the account. On the
lab SRX4100, as `jwicket` and without root
([device record](../evidence/2026-12-13-srx4100-home-state-dir/README.md), verified):
- `file make-directory /var/home/jwicket/.jwicket-probe` made the directory, mode 755;
  `file change-permission ... permission 700` made it 700; `file delete-directory` removed it;
- the shell's `mkdir -m 700` gave 700 directly, and a mode-0600 file could be made inside it;
- `/var/home` is root:wheel 755 and `/var/home/jwicket` is jwicket's, 755, on the same filesystem as
  `/var/db`.

The RPCs behind those CLI commands are `make-directory`, `file-change-permission` (already in the
installers' RPC list, `transport.py`) and `delete-directory`.

## Decision

1. **Default path.** For a new install, the state directory is `<home>/.jwicket`, where `<home>` is
   the home of the account J-Wicket runs as (`--user`). On the lab SRX4100 that is
   `/var/home/jwicket/.jwicket`.
2. **The installer makes it, with the Junos file RPCs only (no shell).** In the runtime stage's file
   step, before any file is copied in: `make-directory`, then `file-change-permission` to 700, then
   a `file-list detail` read that must show a directory, not a link, owned by `<u>`, mode 0700. A
   failed check removes the empty directory with `delete-directory` and stops the run before any
   file is written. Between the first two RPCs the empty directory is 755 for a moment. No file is
   written until the 700 check passes.
3. **The trust rule extends to the parents.** The directory passes the same check as today (a
   directory, not a symbolic link, owned by `<u>`, mode 0700, not group- or other-writable). Its parent
   `<home>` must be a real directory owned by `<u>` or root and not group- or other-writable, and
   `/var/home` must be owned by root and not group- or other-writable. Otherwise R-STATEDIR refuses,
   naming the failing path. The daemon applies the same rule at startup (`settings.py`). There is no
   fallback to a temporary directory.
4. **How the daemon finds it.** The daemon reads its settings from `<home>/.jwicket/jwicket.ini`,
   where `<home>` comes from `pwd.getpwuid(os.getuid()).pw_dir` and not from `HOME`. An existing
   install keeps `/var/db/jwicket` (decision 6). So at startup the daemon uses `/var/db/jwicket/jwicket.ini`
   when that file exists and passes the trust rule, and the home path otherwise. Which of the two it used is
   logged on the start line. That `pw_dir` names `/var/home/<u>` for a daemon started by
   `extension-service` is inferred, and is checked before any code relies on it (see "Would be
   proven wrong by").
5. **Uninstall removes it.** After the files are deleted, the uninstaller removes the now-empty
   `<home>/.jwicket` with `delete-directory`. `/var/db/jwicket` is still never removed by a tool.
6. **No silent move.** An upgrade keeps the directory its receipt names. Moving an existing install
   from `/var/db/jwicket` to the home is a separate, explicit step (uninstall, then install), never
   an upgrade side effect. Root's step for `/var/db/jwicket` stays documented for those installs.
7. **The other methods.** M4 and M4U (the op script) make the directory with the same RPCs through
   on-box PyEZ. M6 renders `file make-directory` and `file change-permission` as its first unit, in
   place of root's step. M2 (Ansible) follows M1.

## Consequences

- **No root on a first install.** No installer step and no printed step asks for root or the
  shell, and a removal leaves nothing behind in the state directory.
- **New write RPCs.** `make-directory` and `delete-directory` join the installers' fixed RPC list,
  sent only for this one fixed name under the account's own home, after the lab gate, inside the
  confirmed runtime stage. Under [ADR 0017](0017-sole-maintainer-interim.md) amendment 1 an installer
  write RPC needs its form and effect recorded on the owner's lab hardware (the CLI form is recorded,
  the NETCONF form is not yet) and joins the review queue.
- **The account's lifecycle becomes J-Wicket's.** If Junos deletes a home with its account, deleting
  `<u>` also deletes J-Wicket's key, settings and audit trail (unknown, not tested). The daemon
  already stops working without its account, so this ties two things that already fail together.
  The audit trail goes with them.
- **A shared space.** Files an operator copies to `<u>`'s home with `scp` or `file copy` land beside
  `.jwicket`. The directory's own 0700 mode and the trust rule are unchanged. The account that owns
  `/var/db/jwicket` today can already change it, so no new principal gains access (inferred).
- **Two locations for a while.** The daemon, `status`, upgrade and uninstall must handle both the
  old and the new path, and the receipt records which one. `/var/db/jwicket` is used in about 100 files
  (code, tests, Ansible, docs), and each one is changed or kept on purpose.
- **Same disk.** On the SRX4100 the home and `/var/db` share one filesystem, so space is unchanged
  there (verified). Other models are not checked.

## Would be proven wrong by

- **The daemon cannot use the path:** a lab run in which the daemon, started by `extension-service`,
  gets a `pw_dir` other than `/var/home/<u>`, or cannot open files there (Q-INST-06; the first
  install that uses it).
- **Junos removes or rewrites the home** of an account that still exists: after a commit that
  changes the account, a Junos upgrade or `request system storage cleanup` (a lab test before the
  first release that ships this).
- **The NETCONF RPCs differ from the CLI:** `make-directory` or `delete-directory` over PyEZ refused
  or different from the CLI record (Q-INST-01).
- **Q-SEC-01:** the security review finds that a state directory in the account's home weakens what
  ADR 0012 decision 4 protects.
