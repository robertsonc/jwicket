import sys
sys.path.insert(0, "~/Code/jwicket/src")
from xml.sax.saxutils import escape
from jwicket.junos.session import ALLOWED_RPCS, CONFIG_OPTIONS, INVENTORY_FILTER, INVENTORY_FILTER_MINIMAL, LOGS_FILTER
from jwicket.junos.logs import REPORT_TYPES
EOM = "]]>]]>"
attrs = " ".join(f'{k}="{v}"' for k, v in CONFIG_OPTIONS.items())
def f(x):
    return x if isinstance(x, str) else __import__("lxml.etree", fromlist=["tostring"]).tostring(x).decode()
reqs = [
    ("config-inventory", f"<get-configuration {attrs}>{f(INVENTORY_FILTER)}</get-configuration>"),
    ("config-inventory-minimal", f"<get-configuration {attrs}>{f(INVENTORY_FILTER_MINIMAL)}</get-configuration>"),
    ("config-logs", f"<get-configuration {attrs}>{f(LOGS_FILTER)}</get-configuration>"),
    ("get-log-messages", "<get-log><filename>messages</filename></get-log>"),
    ("get-security-log-information", "<get-security-log-information/>"),
    ("get-software-information", "<get-software-information/>"),
    ("get-chassis-cluster-status", "<get-chassis-cluster-status/>"),
    ("get-flow-session-information-summary", "<get-flow-session-information><summary/></get-flow-session-information>"),
    ("get-route-engine-information", "<get-route-engine-information/>"),
    ("get-performance-summary-information", "<get-performance-summary-information/>"),
] + [(f"get-sec-log-report-detail-{t}", f"<get-sec-log-report-detail-{t}><count>5</count><descending/></get-sec-log-report-detail-{t}>") for t in REPORT_TYPES]
covered = {n for n, _ in reqs} | {"get-flow-session-information", "get-log"}
missing = [r for r in ALLOWED_RPCS if r not in covered]
print("missing:", missing, file=sys.stderr)
out = ['<hello xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"><capabilities><capability>urn:ietf:params:netconf:base:1.0</capability></capabilities></hello>' + EOM]
for i, (name, body) in enumerate(reqs, 1):
    out.append(f'<rpc message-id="{i}-{name}">{body}</rpc>{EOM}')
out.append(f'<rpc message-id="close"><close-session/></rpc>{EOM}')
sys.stdout.write("\n".join(out) + "\n")
