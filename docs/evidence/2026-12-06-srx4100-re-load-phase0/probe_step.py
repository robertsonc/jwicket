"""Q-LOAD-04 phase 0 probe step on the lab SRX4100 (owner approved, 2026-11-30 and 2026-12-06).

Copies tools/lab/cpu_source_probe.py, commits one application statement with 'commit confirmed 5',
starts it once, deletes the statement (that commit also confirms), deletes the file, and shows
'show | compare rollback' after each commit. Prints everything; stops on the first failure, and a
failure before the delete commit leaves Junos to roll back within 5 minutes.
"""
import hashlib, subprocess, sys, time
from jnpr.junos import Device
from jnpr.junos.utils.config import Config
from lxml import etree

HOST, USER, KEY, SRC = sys.argv[1:5]
NAME = "cpu_source_probe.py"
DEST = "/var/db/scripts/jet/" + NAME
STANZA = "system extensions extension-service application file " + NAME
digest = hashlib.sha256(open(SRC, "rb").read()).hexdigest()

def say(*a): print(*a, flush=True)
def text(reply): return "".join(reply.itertext()) if reply is not None else ""

dev = Device(host=HOST, user=USER, ssh_private_key_file=KEY, port=830, gather_facts=False); dev.open(); dev.timeout = 60
pre = text(dev.rpc.get_configuration({"format": "text"}, filter_xml=etree.XML("<configuration><system><extensions/></system></configuration>")))
say("## before: extension-service stanza\n" + pre)
if NAME in pre:
    say("REFUSE: a cpu_source_probe.py statement is already committed"); sys.exit(2)
say(f"## copy {SRC} -> {DEST} (sha256 {digest})")
subprocess.run(["scp", "-O", "-q", "-i", KEY, "-o", "BatchMode=yes", SRC, f"{USER}@{HOST}:{DEST}"], check=True)
listed = text(dev.rpc.file_list(detail=True, path=DEST)); say(listed)
cu = Config(dev, mode="exclusive")
with cu:
    cu.load(f"set {STANZA} username {USER}\nset {STANZA} checksum sha-256 {digest}", format="set")
    say("## show | compare (before commit)\n" + (cu.diff() or ""))
    cu.commit(confirm=5, comment="lab Q-LOAD-04 phase 0 cpu_source_probe add")
    say("## committed confirmed 5; show | compare rollback 1\n" + (cu.diff(rb_id=1) or "(empty)"))
    t = time.monotonic()
    out = dev.rpc.cli(f"request extension-service start {NAME}", format="text")
    say(f"## request extension-service start {NAME} ({time.monotonic()-t:.1f} s)\n" + text(out))
    cu.load(f"delete {STANZA}", format="set")
    say("## show | compare (delete)\n" + (cu.diff() or ""))
    cu.commit(comment="lab Q-LOAD-04 phase 0 cpu_source_probe delete")
    say("## committed; show | compare rollback 1\n" + (cu.diff(rb_id=1) or "(empty)"))
    say("## show | compare rollback 2 (net change of both commits)\n" + (cu.diff(rb_id=2) or "(empty: none)"))
dev.rpc.file_delete(path=DEST)
say("## after: file list\n" + text(dev.rpc.file_list(path="/var/db/scripts/jet/")))
say("## after: extension-service stanza\n" + text(dev.rpc.get_configuration({"format": "text"}, filter_xml=etree.XML("<configuration><system><extensions/></system></configuration>"))))
dev.close()
