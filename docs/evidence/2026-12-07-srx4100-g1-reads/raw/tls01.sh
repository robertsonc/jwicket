#!/bin/bash
# Q-TLS-01 reads against J-Wicket dev6 on the lab SRX4100, from the lab server. Read-only.
H=LAB_MGMT_IP:9443
echo "lab server UTC $(date -u +%FT%TZ); $(openssl version); $(curl --version | head -1)"
for v in tls1_3 tls1_2; do
  echo "### openssl s_client -$v"
  openssl s_client -connect $H -$v </dev/null 2>/dev/null | grep -E "^New,|Protocol *:|Cipher *:|Compression|Expansion|Server Temp Key|Peer signature type|Verify return code"
done
echo "### openssl s_client -tls1_2 -comp (offer compression)"
openssl s_client -connect $H -tls1_2 -comp </dev/null 2>&1 | grep -E "Compression|Expansion|comp|unknown option" | head -5
for v in tls1 tls1_1; do
  echo "### openssl s_client -$v -cipher DEFAULT:@SECLEVEL=0 (expected refused)"
  openssl s_client -connect $H -$v -cipher 'DEFAULT:@SECLEVEL=0' </dev/null 2>&1 | grep -E "alert|error|Protocol *:|Cipher *:|no protocols" | head -4
done
echo "### HSTS on /api/session"
curl -sk -D - -o /dev/null https://$H/api/session | grep -i -E "^HTTP|strict-transport"
for v in 1.3 1.2; do
  echo "### handshake time, TLS $v, 30 new connections to /api/session (time_connect time_appconnect, s)"
  if [ $v = 1.3 ]; then opt="--tlsv1.3"; else opt="--tlsv1.2 --tls-max 1.2"; fi
  for i in $(seq 30); do curl -sk $opt -o /dev/null -w '%{time_connect} %{time_appconnect}\n' https://$H/api/session; sleep 0.5; done
done
