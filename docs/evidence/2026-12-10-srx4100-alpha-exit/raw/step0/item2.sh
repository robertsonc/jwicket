# v0.1.0.dev7, commit 19f958714d5004b5d77da0a274315b8d299fe474, payload 89ae3d36fd0953d5. Step 0 item 2: the script run on the lab server (receipt listing, image inspect, a one-key agent and the dev6 image's status, without -it).
#!/bin/bash
# Step 0 item 2, run on the lab server (piped to bash -s). Read-only.
echo "### lab UTC $(date -u +%FT%TZ) host $(hostname)"
echo "### ls -l ~/jwicket-qa/state"; ls -l ~/jwicket-qa/state
echo "### sha256sum of receipt files"; sha256sum ~/jwicket-qa/state/*.json 2>&1 | sed "s#$HOME#~#"
echo "### known_hosts: line count and key types"; wc -l < ~/jwicket-qa/known_hosts; awk '{print $1, $2}' ~/jwicket-qa/known_hosts
echo "### docker image inspect jwicket-install:0.1.0.dev6 (Id, Created, RepoTags)"
docker image inspect --format '{{.Id}} {{.Created}} {{.RepoTags}}' jwicket-install:0.1.0.dev6; echo "inspect exit $?"
echo "### agent: ssh-agent -a ~/jwicket-qa/agent/agent.sock -t 2h (no -c)"
unset DISPLAY SSH_ASKPASS
rm -f ~/jwicket-qa/agent/agent.sock 2>/dev/null
eval "$(ssh-agent -s -a "$HOME/jwicket-qa/agent/agent.sock" -t 2h)" >/dev/null
trap 'ssh-agent -k >/dev/null 2>&1; echo "### trap: agent stopped"' EXIT
echo "agent pid $SSH_AGENT_PID sock ${SSH_AUTH_SOCK/#$HOME/~}"
ssh-add ~/jwicket-qa/id_ed25519 </dev/null 2>&1 | sed "s#$HOME#~#"; rc=${PIPESTATUS[0]}
echo "ssh-add exit $rc"
if [ "$rc" != 0 ]; then echo "STOP: ssh-add failed (passphrase or other); status not run"; exit 3; fi
ssh-add -l | sed "s#$HOME#~#"
echo "### docker run --rm (no -it: no tty on this ssh session) jwicket-install:0.1.0.dev6 status --host LAB_MGMT_IP --user jwicket"
echo "### start lab UTC $(date -u +%FT%TZ)"
docker run --rm \
  --user "$(id -u):$(id -g)" \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  -v "$HOME/jwicket-qa/state:/state" \
  -v "$HOME/jwicket-qa/known_hosts:/home/app/.ssh/known_hosts:ro" \
  -v "$SSH_AUTH_SOCK:/ssh-agent" -e SSH_AUTH_SOCK=/ssh-agent \
  jwicket-install:0.1.0.dev6 status --host LAB_MGMT_IP --user jwicket </dev/null 2>&1
st=$?
echo "### status exit $st, end lab UTC $(date -u +%FT%TZ)"
ssh-agent -k
trap - EXIT
echo "### agent stopped; socket present after: $(ls ~/jwicket-qa/agent/ | wc -l) entries"
exit $st
