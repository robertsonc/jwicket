# v0.1.0.dev7, commit 19f958714d5004b5d77da0a274315b8d299fe474, payload 89ae3d36fd0953d5. Step 2: the lab-server script for C2a and the build.
cd ~/jwicket-qa/build-dev7 || exit 1
echo "LAB_SERVER UTC $(date -u +%Y-%m-%dT%H:%M:%SZ), in ~/jwicket-qa/build-dev7"
echo '$ (cd build && sha256sum -c SHA256SUMS)'; (cd build && sha256sum -c SHA256SUMS); echo "exit $?"
echo '$ sha256sum Dockerfile entrypoint.py .dockerignore'; sha256sum Dockerfile entrypoint.py .dockerignore
test -e ~/jwicket-qa/build-dev7.log && { echo "log exists, stop"; exit 1; }
echo "Docker Engine $(docker version --format '{{.Server.Version}}')"
echo '$ docker build --tag jwicket-install:0.1.0.dev7 .  (log: ~/jwicket-qa/build-dev7.log)'
nohup bash -c 'cd ~/jwicket-qa/build-dev7 && docker build --progress=plain --tag jwicket-install:0.1.0.dev7 . ; echo "build exit $?"; date -u +%Y-%m-%dT%H:%M:%SZ' > ~/jwicket-qa/build-dev7.log 2>&1 < /dev/null &
echo started
