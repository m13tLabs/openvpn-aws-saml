#!/usr/bin/env python3
"""OpenVPN --up script: use the DNS servers the VPN pushes.

/etc/resolv.conf is shared with every container in this network namespace, so it is rewritten in
place (a rename would detach it).
"""

import itertools
import os

servers, domains = [], []
for i in itertools.count(1):
    option = os.environ.get(f"foreign_option_{i}")
    if option is None:
        break
    parts = option.split()
    if len(parts) == 3 and parts[0] == "dhcp-option":
        if parts[1] == "DNS":
            servers.append(parts[2])
        elif parts[1] in ("DOMAIN", "DOMAIN-SEARCH"):
            domains.append(parts[2])

if servers:
    with open("/etc/resolv.conf", "w") as resolv:
        if domains:
            resolv.write(f"search {' '.join(domains)}\n")
        resolv.writelines(f"nameserver {server}\n" for server in servers)
