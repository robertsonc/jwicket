# v0.1.0.dev7, commit 19f958714d5004b5d77da0a274315b8d299fe474, payload 89ae3d36fd0953d5. Step 2: the desk script for A1 to A3.
#!/bin/bash
S=SCRATCH
OUT=$S/dev7/step2
TAG=v0.1.0.dev7
CO=$S/wt/tag7
cd $S/dev7/assets || exit 1
{
echo "desk UTC $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo '$ gh --version'; gh --version
echo '$ gh release download'; gh release download $TAG --repo robertsonc/jwicket --dir . --pattern jwicket.py --pattern jwicket-install-op.py \
  --pattern 'jwicket_install-*.whl' --pattern requirements-install.txt --pattern SHA256SUMS; echo "exit $?"
ls -l
} > $OUT/A1-download.txt 2>&1
{
echo "desk UTC $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "\$ gh release verify $TAG"; gh release verify $TAG --repo robertsonc/jwicket; echo "exit $?"
for f in jwicket.py jwicket-install-op.py jwicket_install-*.whl requirements-install.txt SHA256SUMS; do
  echo "\$ gh release verify-asset $TAG $f"; gh release verify-asset $TAG "$f" --repo robertsonc/jwicket; echo "exit $?"
done
} > $OUT/A2-verify.txt 2>&1
{
echo "desk UTC $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo '$ git clone'; git clone -q https://github.com/robertsonc/jwicket.git $CO; echo "exit $?"
echo '$ git fetch --tags origin main'; git -C $CO fetch --tags origin main; echo "exit $?"
echo "\$ git show origin/main:docs/releases/$TAG.sha256sums | cmp - SHA256SUMS (record not yet on main)"
git -C $CO show origin/main:docs/releases/$TAG.sha256sums 2>&1 | head -3; echo "pending: record not yet on main"
echo "\$ git rev-parse '$TAG^{commit}'"; git -C $CO rev-parse "$TAG^{commit}"; echo "exit $?"
echo "origin/main: $(git -C $CO rev-parse origin/main)"
echo '$ sha256sum -c SHA256SUMS'; sha256sum -c SHA256SUMS; echo "exit $?"
echo '$ cat SHA256SUMS'; cat SHA256SUMS
echo '$ sed -n 4,6p jwicket.py'; sed -n 4,6p jwicket.py
} > $OUT/A3-git-sums-header.txt 2>&1
