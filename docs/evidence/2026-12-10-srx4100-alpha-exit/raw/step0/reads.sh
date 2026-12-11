# v0.1.0.dev7, commit 19f958714d5004b5d77da0a274315b8d299fe474, payload 89ae3d36fd0953d5. Step 0 item 1: the read script (step 1 ran the same script, writing to its own directory).
#!/bin/bash
# Step 0 item 1: read-only device reads as jwicket by key. One file per read in raw/.
D=SCRATCH/dev7/step0/raw
s(){ # name cmd
  { echo "# desk UTC $(date -u +%FT%TZ)"; echo "# cmd: $2"
    ssh -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=10 -i $HOME/.ssh/jwicket-lab-srx jwicket@LAB_MGMT_IP "$2"
    echo "# exit $?"; } > "$D/$1.txt" 2>&1
}
s 01-show-system-commit 'show system commit | no-more'
s 02-cfg-system-scripts 'show configuration system scripts | display set | no-more'
s 03-cfg-system-extensions 'show configuration system extensions | display set | no-more'
s 04-cfg-system-services 'show configuration system services | display set | no-more'
s 05-cfg-login-class 'show configuration system login | display set | match class | no-more'
s 06-file-list-jet 'file list detail /var/db/scripts/jet/'
s 07-file-list-jwicket 'file list detail /var/db/jwicket/'
s 08-ext-status-jwicket 'show extension-service status jwicket.py | no-more'
s 09-log-listening 'file show /var/db/jwicket/jwicket.log | match "listening on" | no-more'
s 10-veriexec 'start shell command "sysctl security.mac.veriexec.state"'
s 11-show-version 'show version | no-more'
s 12-chassis-cluster 'show chassis cluster status | no-more'
s 13-chassis-hardware 'show chassis hardware | no-more'
s 14-system-alarms 'show system alarms | no-more'
s 15-system-users 'show system users | no-more'
s 16-system-connections 'show system connections | no-more'
s 17-cfg-mgmt-instance 'show configuration system management-instance | display set | no-more'
s 18-show-device-time 'show system uptime | no-more'
s 19-tls-crt 'file show /var/db/jwicket/tls.crt'
