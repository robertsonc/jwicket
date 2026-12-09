#!/bin/bash
# dev5 -> dev6 upgrade on the lab SRX4100: the container guide's docker run, unmodified (no -e USER),
# with the QA sweep's state (the M3 install receipt), known_hosts (the SRX key only) and a one-key agent.
exec docker run --rm -it \
  --user "$(id -u):$(id -g)" \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  -v "$HOME/jwicket-qa/state:/state" \
  -v "$HOME/jwicket-qa/known_hosts:/home/app/.ssh/known_hosts:ro" \
  -v "$SSH_AUTH_SOCK:/ssh-agent" -e SSH_AUTH_SOCK=/ssh-agent \
  jwicket-install:0.1.0.dev6 "$@"
