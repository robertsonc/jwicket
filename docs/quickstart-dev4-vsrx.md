# Install J-Wicket dev4 on a fresh lab vSRX

> **Pinned to `v0.1.0.dev4` and kept for history.** This page installs dev4 and links the dev4
> install guide; it is not updated for later pre-releases. The `v0.1.0.dev4` section of
> [CHANGELOG.md](../CHANGELOG.md) lists what was found after dev4 was published, among it that
> Junos 25.2R1-S1.4 rejects the status RPC dev4's installers use. To choose a method for a current
> pre-release, start at [Which install path is mine?](install.md#which-install-path-is-mine).

This procedure installs the published read-only prerelease on a **fresh, standalone lab vSRX** with a directly reachable private management IPv4 address and SSH on port 22. It is not for production, an upgrade, a centrally managed device, or a forwarded lab endpoint. For those cases, see the [full dev4 install guide](https://github.com/robertsonc/jwicket/blob/v0.1.0.dev4/docs/install.md). The published dev4 wheel does not have a `guide` command.

Have the lab console or a trusted administrator session available. Start with a vSRX that already has its management IP, hostname and SSH configured. If the vSRX is factory-default, [set up basic management first](https://github.com/robertsonc/jwicket/blob/v0.1.0.dev4/docs/install.md#a-factory-default-vsrx-and-lab-platforms). Run workstation commands in a shell such as Bash or Zsh. Keep that shell open so the variables carry across steps.

## 1. Prepare a named installer account and choose how to sign in

On the **workstation**, set these two values for your lab:

```sh
MGMT_IP=192.0.2.10     # Replace with the vSRX's private management IPv4 address.
LAB_USER=jwicket       # Replace if you use a different named account. Never use root.
```

Use a non-root Junos `super-user`. This account installs and runs J-Wicket. A dedicated account keeps it separate from your personal login, but **the Junos `super-user` class still has full configuration privileges**. Reuse a suitable account only with its owner's approval.

**Option A: SSH key.** If you don't already have a key for this account, run on the workstation:

```sh
mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
KEY="$HOME/.ssh/jwicket-dev4"
# If this file or its .pub file already exists, choose a different filename.
ssh-keygen -t ed25519 -f "$KEY" -C "J-Wicket dev4 lab"
cat "$KEY.pub"
```

Set a passphrase when prompted. Copy the full **public** line starting with `ssh-ed25519`. Keep the private file (without `.pub`) on your workstation. If you already have a suitable key, set `KEY` to that private file and use its matching `.pub` line.

**Option B: Password.** No personal SSH key is required. Use the named account's password, not the root password. Choose this option only if password-based SSH is already allowed in the lab. Do not enable it globally for the installer.

If the installer account, its chosen authentication, or the restricted test account is missing, open the **Junos CLI on the console or in a trusted administrator session**. Keep this session open. Enter:

```text
configure exclusive
run show system commit | no-more
```

Stop if a commit is pending or the candidate already contains someone else's changes. Check `show | compare | no-more` before editing. For a new account, add:

```text
set system login user jwicket class super-user
```

Use the account name you chose instead of `jwicket` if different. Add **one** authentication method (only if needed):

- **Key:** `set system login user jwicket authentication ssh-ed25519 "PASTE_THE_FULL_PUBLIC_KEY_LINE_HERE"`
- **Password:** `set system login user jwicket authentication plain-text-password`. Enter it twice at the hidden Junos prompts.

If you don't have a separate restricted test account, create one now with `set system login user jwicket-test class read-only` and `set system login user jwicket-test authentication plain-text-password`. Use a unique lab password. If the chosen name is already in use, choose another or use the approved existing account. Do not change an existing account's class or credentials without approval.

Run `show | compare | no-more` again. The diff must show only the intended login changes. If correct, use `commit confirmed 5 comment "prepare J-Wicket lab accounts"`. Test the new installer login from the workstation in step 2, then use `commit comment "verified J-Wicket lab login"` in the administrator session within five minutes. If the login fails, do not confirm; let Junos roll back.

## 2. Verify the SSH login and prepare the state directory

Obtain the vSRX's SSH **host-key fingerprint** from the lab console or a trusted administrator before connecting. The host key identifies the SRX and is required for both sign-in methods; it is not your personal login key. Do not accept an unknown or changed fingerprint blindly.

From the **workstation**, use the command for your sign-in method:

**Option A: key.** OpenSSH prompts for the key passphrase if needed.
```sh
ssh -o IdentitiesOnly=yes -i "$KEY" "$LAB_USER@$MGMT_IP"
```

**Option B: password.** Enter the named account's password at the prompt.
```sh
ssh -o PubkeyAuthentication=no -o PreferredAuthentications=keyboard-interactive,password "$LAB_USER@$MGMT_IP"
```

On the first connection, compare the presented fingerprint before accepting it. At the Junos `>` prompt, run `show cli authorization` and verify the login class is `super-user`.

If you staged new accounts in step 1, confirm that commit in the separate administrator session now. After confirmation succeeds, type `exit` in that session and check that the prompt changes from `#` to `>`. This releases the configuration lock so the installer can apply its own changes. You can leave the administrator session connected at `>`.

If you created a test account, check its login and its permitted and denied operations so you know what to expect later.

On the **vSRX**, use an existing root console or run `start shell user root` from the Junos operational prompt. Enter the root password **only in that trusted device session**, if prompted. Run `id -u` and continue only if it prints `0`. Check `ls -ld /var/db/jwicket`. If it does not exist, create it with the named installer account as owner:

```sh
mkdir -m 700 /var/db/jwicket && chown jwicket /var/db/jwicket
ls -ld /var/db/jwicket
```

Replace `jwicket` in the command if you chose another account. Continue only with a real directory (not a symlink), mode `0700`, owned by that account, and not part of an existing deployment. Do not change the owner of an existing deployment. Type `exit` to leave the root shell, then return to your workstation shell. The installer never needs the root credential.

## 3. Download and verify the workstation installer

**The workstation must be Linux or macOS.** On Windows 11, install WSL2 with Ubuntu
(`wsl --install -d Ubuntu` in an administrator PowerShell, then reboot) and run every workstation
command of this guide inside the Ubuntu shell, not in PowerShell. The installer cannot run on
native Windows: it checks the owner of its record files with a POSIX call (`os.geteuid`) that Windows
Python does not have, so it refuses to start. Python 3.9.2–3.13 has to be installed
(`sudo apt install python3 python3-venv` on Ubuntu).

Choose **one** way to download and check the two files. Both are a check independent of the release
page.

**Without a GitHub account** (no `gh`): compare the release's `SHA256SUMS` with the copy on `main`
(the release record, added by a reviewed pull request), then check the files against it.

```sh
mkdir jwicket-dev4-install && cd jwicket-dev4-install &&
base=https://github.com/robertsonc/jwicket/releases/download/v0.1.0.dev4 &&
for f in jwicket.py jwicket-install-op.py jwicket_install-0.1.0.dev4-py3-none-any.whl requirements-install.txt SHA256SUMS; do
  curl -fsSLO "$base/$f" || break
done &&
curl -fsSL https://raw.githubusercontent.com/robertsonc/jwicket/main/docs/releases/v0.1.0.dev4.sha256sums | cmp - SHA256SUMS &&
sha256sum -c SHA256SUMS
```

`cmp` prints nothing when the two are identical; every line of `sha256sum -c` must say `OK`. On
macOS use `shasum -a 256 -c SHA256SUMS`. Then skip to the `python3 -m venv` line below and run from
there.

**With the GitHub CLI.** You need a GitHub account (`gh auth status`; if not signed in,
`gh auth login --hostname github.com`) and GitHub CLI 2.93.0 or newer
([why update gh](https://github.com/cli/cli/security/advisories/GHSA-8xvp-7hj6-mcj9)). Older clients
have no `gh release verify-asset` ("unknown command"); Ubuntu's own package is one of them (2.46.0
on Ubuntu 26.04, reported by a tester on 2026-11-29). Install gh from
[GitHub's own package repository](https://github.com/cli/cli/blob/trunk/docs/install_linux.md)
instead, or use the route without an account above.

With the GitHub CLI, in the same **workstation** shell, create a new empty directory and run:

```sh
mkdir jwicket-dev4-install && cd jwicket-dev4-install
```

Stop if creating or entering the directory fails. Then run:

```sh
repo=robertsonc/jwicket
tag=v0.1.0.dev4
wheel=jwicket_install-0.1.0.dev4-py3-none-any.whl

gh release download "$tag" -R "$repo" -p "$wheel" -p requirements-install.txt &&
gh release verify-asset "$tag" "$wheel" -R "$repo" &&
gh release verify-asset "$tag" requirements-install.txt -R "$repo" &&
python3 -m venv .venv &&
.venv/bin/python -m pip install --require-hashes -r requirements-install.txt &&
.venv/bin/python -m pip install --no-deps "./$wheel" &&
.venv/bin/jwicket-install --version
```

Stop on any error or if the reported installer version is not `0.1.0.dev4`.

## 4. Run the read-only preview

**Option A: key.** Load your key into the workstation's SSH agent. If there is no agent running, start one with `eval "$(ssh-agent -s)"` first.

```sh
ssh-add "$KEY" && ssh-add -l && AUTH=agent
```

Enter the key passphrase if prompted. Continue only if `ssh-add -l` lists the key you loaded. If your lab already uses a key file without a passphrase, you can set `AUTH=keyfile` instead; keep `KEY` set to that private file.

**Option B: password.** Have the installer prompt for the named account's password.

```sh
AUTH=password
```

Back in the workstation install directory, define the following command so preview and apply use the same options:

```sh
jw_install() {
  case "$AUTH" in
    agent) ;;
    keyfile) set -- --identity-file "$KEY" "$@" ;;
    password) set -- --password-prompt "$@" ;;
    *) printf '%s\n' 'Choose an authentication method first.' >&2; return 1 ;;
  esac
  .venv/bin/jwicket-install install --release v0.1.0.dev4 \
    --host "$MGMT_IP" --user "$LAB_USER" \
    --access tls --listen-address "$MGMT_IP" "$@"
}
jw_install
```

Check the authenticated device model, planned diff, and the HTTPS listener on the intended management address at port 9443. The preview should finish with `Dry run: nothing was written`. Stop on any refusal other than the NETCONF bootstrap case below, an unexpected address, a pending commit, or unknown device identity. Do not weaken host-key or authentication checks.

If the preview specifically reports that NETCONF does not answer and prints bootstrap units, complete the source restriction in step 5 **before** using the [NETCONF bootstrap units](https://github.com/robertsonc/jwicket/blob/v0.1.0.dev4/docs/install.md#netconf-off-the-bootstrap-units). Paste only the printed units into an authenticated Junos session as the same installer account. Check that the temporary commit adds only `set system services netconf ssh`. Then run the exact generated apply command within its 10-minute window, using `.venv/bin/jwicket-install` in place of the bare executable name if needed. Preserve the printed nonce and other options. Do **not** manually confirm that temporary commit. If it expires, rerun the preview for fresh units. Do not run a second apply from step 5 after this bootstrap apply.

## 5. Restrict access, then apply

Before any apply, verify that your management ingress rule allows **TCP 9443 to the vSRX's management IP only from approved sources**. Include the installer workstation (it runs the HTTPS health check) and the approved browser host if different. Cover the same management subnet too: those hosts can bypass an upstream routed firewall.

Verify the rule before starting the listener. For example, if the enforcement point has counters or logs, record the allow and deny counts, try `nc -vz -w 3 MGMT_IP 9443` once from each source, and check that each attempt hits its expected rule. A connection failure alone proves nothing while no process is listening. Verify that your existing SSH access still works and rerun the preview if NETCONF was already enabled. Do not apply if you cannot verify the restriction. See the [dev4 management filter requirement](https://github.com/robertsonc/jwicket/blob/v0.1.0.dev4/docs/install.md#L79-L86).

If the normal preview passed and you did not already apply via the NETCONF bootstrap, run on the **workstation**:

```sh
jw_install --apply
```

Review the plan again and type the vSRX hostname when prompted. Wait for the installer to report success. Save the SHA-256 fingerprint it prints for the new HTTPS certificate. If apply fails, do not manually confirm a pending installer commit or blindly rerun it; check the reported failure and the device's commit state first.

## 6. Verify the listener and sign in

1. From an **allowed** client, run `nc -vz -w 3 MGMT_IP 9443`, replacing `MGMT_IP` with the address. The connection must succeed. Run the same command from a **denied** client that would otherwise have a path to this address. The connection must fail. If either result is wrong, do not enter credentials; correct or remove the listener.
2. From the allowed client, retrieve the presented certificate and compare its SHA-256 fingerprint with the installer output. No fingerprint or any mismatch means stop.

   ```sh
   openssl s_client -connect "${MGMT_IP}:9443" </dev/null 2>/dev/null |
     openssl x509 -noout -fingerprint -sha256
   ```

3. Open `https://MGMT_IP:9443/` in your browser, using the same address. The lab certificate is self-signed. Verify the browser is showing the same certificate before proceeding; do not disable certificate checks globally. Sign in with the **restricted Junos operator**, not root or the install account. Verify one expected allowed read and, using a restricted account with a known denied operation exposed in the UI, one expected denial. Sign out. Do not claim the denial check passed if you don't have a suitable test account or operation.

For removal, start with the [uninstall preview](https://github.com/robertsonc/jwicket/blob/v0.1.0.dev4/docs/install.md#uninstall) and verify the device returns to your baseline. The installer does not remove accounts you created in Junos.
