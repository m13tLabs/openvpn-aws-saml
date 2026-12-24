#!/usr/bin/env python3
"""Connect to an AWS Client VPN with SAML login from a headless container.

Open http://localhost:35001 (through an SSH tunnel). That asks the VPN endpoint for a login URL and
redirects to it; the identity provider posts the SAML response back to the same address, and it is
used as the VPN password. AWS fixes the port (35001).
"""

import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROFILE = "/vpn/profile.ovpn"
SAML_PORT = 35001
# Host-side networks (LAN, Docker). Containers sharing this namespace only reach them through the VPN.
PRIVATE_NETS = ("10.0.0.0/8", "100.64.0.0/10", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16")
CHALLENGE = re.compile(r"AUTH_FAILED,CRV1:[^:]*:(?P<sid>[^:]+):[^:]*:(?P<url>https://\S+)")


def log(message):
    print(f"[aws-vpn] {message}", flush=True)


def block_private_networks():
    """Stop new connections to private networks that don't go through the tunnel."""
    if os.environ.get("BLOCK_PRIVATE_NETWORKS", "on") != "on":
        return
    iptables = ["iptables", "-A", "OUTPUT", "-o", "eth0"]
    # Docker's resolver may forward to a LAN DNS server from this namespace.
    for proto in ("udp", "tcp"):
        subprocess.run([*iptables, "-p", proto, "--dport", "53", "-j", "ACCEPT"], check=True)
    for net in PRIVATE_NETS:
        subprocess.run([*iptables, "-d", net, "-m", "conntrack", "--ctstate", "NEW", "-j", "REJECT"], check=True)


def allow_endpoint(address, port, proto):
    """Let the VPN connection itself through, also for an endpoint with a private address."""
    rule = ["OUTPUT", "-o", "eth0", "-d", address, "-p", proto[:3], "--dport", port, "-j", "ACCEPT"]
    if subprocess.run(["iptables", "-C", *rule], capture_output=True).returncode:
        subprocess.run(["iptables", "-I", *rule], check=True)


def start_proxy():
    if os.environ.get("HTTPPROXY", "off") != "on":
        return
    config = ["Port 8888", "Listen 0.0.0.0", "Timeout 600", "LogLevel Warning", "DisableViaHeader Yes"]
    user, password = os.environ.get("HTTPPROXY_USER"), os.environ.get("HTTPPROXY_PASSWORD")
    if user and password:
        config.append(f"BasicAuth {user} {password}")
    fd, path = tempfile.mkstemp()
    with os.fdopen(fd, "w") as conf:
        conf.write("\n".join(config) + "\n")
    subprocess.Popen(["tinyproxy", "-d", "-c", path])
    log("HTTP proxy on port 8888")


def read_profile():
    """Return the profile without the options handled here, plus host, port and protocol."""
    host = port = None
    proto, kept = "udp", []
    with open(PROFILE) as profile:
        for line in profile:
            words = line.split()
            key = words[0] if words else ""
            if key == "remote":
                host, port = words[1], words[2]
                continue
            if key == "proto":
                proto = words[1]
            if key in ("auth-user-pass", "auth-federate", "auth-retry", "remote-random-hostname"):
                continue
            kept.append(line)
    if not host:
        sys.exit(f"No 'remote <host> <port>' line in {PROFILE}")
    fd, path = tempfile.mkstemp(suffix=".ovpn")
    with os.fdopen(fd, "w") as stripped:
        stripped.writelines(kept)
    return path, host, port, proto


def write_auth(password):
    fd, path = tempfile.mkstemp()  # 0600
    with os.fdopen(fd, "w") as auth:
        auth.write(f"N/A\n{password}\n")
    return path


def openvpn_command(profile, address, port, proto, auth):
    return [
        "openvpn", "--config", profile, "--remote", address, port, "--proto", proto,
        "--auth-user-pass", auth, "--auth-retry", "none", "--connect-retry-max", "3", "--verb", "3",
        # A SAML login works once: end on any drop instead of retrying with it.
        "--remap-usr1", "SIGTERM",
    ]  # fmt: skip


class Session:
    """One VPN login and connection at a time."""

    def __init__(self):
        self.lock = threading.Lock()
        self.challenge = None  # (sid, server address)
        self.process = None

    def connected(self):
        return self.process is not None and self.process.poll() is None

    def request_login_url(self):
        profile, host, port, proto = read_profile()
        # AWS endpoints need a random subdomain; both logins must reach the same server.
        address = socket.getaddrinfo(f"{secrets.token_hex(12)}.{host}", None, socket.AF_INET)[0][4][0]
        allow_endpoint(address, port, proto)
        auth = write_auth(f"ACS::{SAML_PORT}")
        try:
            result = subprocess.run(
                openvpn_command(profile, address, port, proto, auth), capture_output=True, text=True, timeout=60
            )
        finally:
            os.unlink(auth)
            os.unlink(profile)
        match = CHALLENGE.search(result.stdout)
        if not match:
            log(result.stdout[-2000:])
            raise RuntimeError("The VPN endpoint sent no SAML challenge, see the container log.")
        self.challenge = (match["sid"], address)
        return match["url"]

    def connect(self, saml_response):
        sid, address = self.challenge
        self.challenge = None
        profile, _, port, proto = read_profile()
        auth = write_auth(f"CRV1::{sid}::{urllib.parse.quote_plus(saml_response)}")
        command = openvpn_command(profile, address, port, proto, auth)
        command += ["--auth-nocache", "--script-security", "2", "--up", "/usr/local/bin/up.py"]
        self.process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=self.follow, args=(self.process, auth, profile), daemon=True).start()

    def follow(self, process, auth, profile):
        with open("/etc/resolv.conf") as resolv:
            original_dns = resolv.read()
        for line in process.stdout:
            print(line, end="", flush=True)
            if "Initialization Sequence Completed" in line:
                log("Connected")
                if os.path.exists(auth):
                    os.unlink(auth)
        process.wait()
        for path in (auth, profile):
            if os.path.exists(path):
                os.unlink(path)
        with open("/etc/resolv.conf", "w") as resolv:
            resolv.write(original_dns)
        log(f"Disconnected. Log in again: http://localhost:{SAML_PORT}")


session = Session()


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, message, location=None):
        body = f"{message}\n".encode()
        self.send_response(status)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/":
            return self.reply(404, "Not found")
        with session.lock:
            if session.connected():
                return self.reply(200, "The VPN is connected.")
            try:
                url = session.request_login_url()
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as err:
                return self.reply(502, f"Login failed: {err}")
        return self.reply(302, "Redirecting to the login page", location=url)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 1 << 18:
            return self.reply(400, "Bad request")
        saml = urllib.parse.parse_qs(self.rfile.read(length).decode()).get("SAMLResponse")
        with session.lock:
            if not saml or not session.challenge:
                return self.reply(400, f"No login in progress, start at http://localhost:{SAML_PORT}")
            session.connect(saml[0])
        return self.reply(200, "Login received, connecting. You can close this window.")

    def log_message(self, *args):
        pass


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    block_private_networks()
    start_proxy()
    log(f"Waiting for login: open http://localhost:{SAML_PORT}")
    ThreadingHTTPServer(("0.0.0.0", SAML_PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
