# v0.1.0.dev7, commit 19f958714d5004b5d77da0a274315b8d299fe474, payload 89ae3d36fd0953d5. Step 2: the desk script for C1 (the container context).
#!/bin/bash
S=SCRATCH
CO=$S/wt/tag7
{
echo "desk UTC $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo '$ git checkout --detach v0.1.0.dev7'; git -C $CO checkout --detach v0.1.0.dev7; echo "exit $?"
echo "HEAD $(git -C $CO rev-parse HEAD)"
echo '$ make container-context TAG=v0.1.0.dev7 REPO=robertsonc/jwicket'
make -C $CO container-context TAG=v0.1.0.dev7 REPO=robertsonc/jwicket PYTHON=$S/instvenv2/bin/python; echo "exit $?"
ls -la $CO/deploy/container/build
echo '$ cat build/SHA256SUMS'; cat $CO/deploy/container/build/SHA256SUMS
echo '$ compare with release SHA256SUMS lines'
grep -E 'jwicket_install-|requirements-install' $S/dev7/assets/SHA256SUMS | diff - $CO/deploy/container/build/SHA256SUMS && echo "build/SHA256SUMS equals the wheel and requirements lines of the release SHA256SUMS"
echo '$ shasum -a 256 Dockerfile entrypoint.py .dockerignore (checkout)'
(cd $CO/deploy/container && shasum -a 256 Dockerfile entrypoint.py .dockerignore)
} 2>&1 | sed "s#$S#SCRATCH#g" > $S/dev7/step2/C1-context.txt
