"""Q-REL-01 capture on the lab SRX4100: J-Wicket's own requests, built by PyEZ exactly as the daemon
calls them (dev.rpc.<name>(**params), dev.rpc.get_config(filter_xml=..., options=CONFIG_OPTIONS)),
sent over NETCONF as the lab key account; each whole <rpc-reply> is kept. Read-only RPCs only."""
import os, sys, time
sys.path.insert(0, "~/Code/jwicket/src")
from pathlib import Path
from lxml import etree
from jnpr.junos import Device
from ncclient.operations import RaiseMode
from jwicket.junos.session import ALLOWED_RPCS, CONFIG_OPTIONS, INVENTORY_FILTER, INVENTORY_FILTER_MINIMAL, check_rpc
from jwicket.junos.logs import REPORT_TYPES

out = Path(sys.argv[1])
dev = Device(host="LAB_MGMT_IP", user="jwicket", port=22, ssh_private_key_file=os.path.expanduser("~/.ssh/jwicket-lab-srx"),
             ssh_config="/dev/null", gather_facts=False)
dev.open()
dev._conn.raise_mode = RaiseMode.NONE
sent = {}

def execute(rpc_cmd, **kw):
    sent["req"] = etree.tostring(rpc_cmd).decode()
    reply = dev._conn.rpc(rpc_cmd)
    raw = getattr(reply, "_NCElement__result", reply)
    sent["raw"] = raw.xml
    return rpc_cmd

dev.execute = execute
index = []
def cap(fname, fn, note=""):
    t0 = time.time()
    fn()
    dt = time.time() - t0
    (out / fname).write_text(sent["raw"])
    index.append((fname, sent["req"], f"{dt:.2f}s", len(sent["raw"]), note))
    print(f"{fname}: {len(sent['raw'])} bytes, {dt:.2f} s, request {sent['req'][:160]}")

cap("get-configuration-inventory.xml", lambda: dev.rpc.get_config(filter_xml=INVENTORY_FILTER, options=dict(CONFIG_OPTIONS)))
cap("get-configuration-inventory-minimal.xml", lambda: dev.rpc.get_config(filter_xml=INVENTORY_FILTER_MINIMAL, options=dict(CONFIG_OPTIONS)))
check_rpc("get-log")
cap("get-log-messages.xml", lambda: dev.rpc.get_log(filename="messages"))
for t in REPORT_TYPES:
    name = f"get-sec-log-report-detail-{t}"
    check_rpc(name)
    cap(f"{name}.xml", lambda: getattr(dev.rpc, name.replace("-", "_"))(count="5", descending=True))
dev.close()
(out / "INDEX.tsv").write_text("".join("\t".join(map(str, row)) + "\n" for row in index))
print(sorted(ALLOWED_RPCS))
