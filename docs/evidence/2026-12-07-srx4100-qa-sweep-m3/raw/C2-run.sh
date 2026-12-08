#!/bin/bash
# QA sweep Part C: the container guide's docker run, with this run's state, known_hosts and one-key agent.
# -e USER=app: workaround for finding F2 (no passwd entry for the --user uid; paramiko calls getpass.getuser()).
exec docker run --rm -it \
  --user "$(id -u):$(id -g)" \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  -v "$HOME/jwicket-qa/state:/state" \
  -v "$HOME/jwicket-qa/known_hosts:/home/app/.ssh/known_hosts:ro" \
  -v "$HOME/jwicket-qa/agent/agent.sock:/ssh-agent" -e SSH_AUTH_SOCK=/ssh-agent \
  -e USER=app \
  jwicket-install:0.1.0.dev5 "$@"
