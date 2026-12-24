# openvpn-aws-saml

AWS Client VPN with SAML login in a headless container: patched OpenVPN, a browser login without
copying links from logs, an optional HTTP proxy and a kill switch for private networks.

> Unofficial and not affiliated with AWS, which supports SAML only with its own client. So far
> tested against a stand-in server, **not against a real AWS endpoint**.

## Images

```
ghcr.io/m13tlabs/openvpn-aws-saml
docker.io/m13t/openvpn-aws-saml
```

Tags: `X.Y.Z`, `X.Y` and `latest`. Images carry SBOM and build provenance attestations.

## Use

1. Save the client configuration from AWS as `profile.ovpn`.
2. `docker compose up -d`
3. Open <http://localhost:35001> and log in. The VPN connects.

On a remote Docker host, forward the port first: `ssh -L 35001:127.0.0.1:35001 user@host`.
After a disconnect, open the same address again.

Other containers use the VPN with `network_mode: "service:vpn"` (see [compose.yml](compose.yml)).
Programs outside use the HTTP proxy on `localhost:8888`.

| Variable | Default | |
| --- | --- | --- |
| `HTTPPROXY` | `off` | `on` starts the proxy on port 8888 |
| `HTTPPROXY_USER`, `HTTPPROXY_PASSWORD` | | proxy login, both or neither |
| `BLOCK_PRIVATE_NETWORKS` | `on` | no new connections to private networks outside the tunnel |

The profile is expected at `/vpn/profile.ovpn` and needs a `remote <host> <port>` line. The
container needs `NET_ADMIN` and `/dev/net/tun`.

Keep both ports on `127.0.0.1`: the login page has no authentication of its own. The kill switch
covers IPv4 private ranges; it doesn't stop traffic to the internet.

## How it works

AWS uses a modified protocol (long passwords, 32-bit string lengths), so stock OpenVPN can't
connect. [openvpn-aws.patch](openvpn-aws.patch) adds it. [connect.py](connect.py) asks the
endpoint for a login URL, receives the SAML response on port 35001 and uses it as the password.

## Updating OpenVPN

Change `OPENVPN_VERSION` and `OPENVPN_SHA256` in the [Dockerfile](Dockerfile). The build fails if
the checksum doesn't match or the patch no longer applies.

## Development

```sh
docker build -t openvpn-aws-saml .
IMAGE=openvpn-aws-saml bash smoke_test.sh
```

CI and releases use the shared workflows of
[gh-actions-templates](https://github.com/m13tLabs/gh-actions-templates). Releases run monthly and
on demand, and build the changelog from conventional commits.

## Credits and licence

The protocol was worked out by [samm-git/aws-vpn-client](https://github.com/samm-git/aws-vpn-client);
the patch comes from [botify-labs/aws-vpn-client](https://github.com/botify-labs/aws-vpn-client).

The scripts and build files are MIT ([LICENSE](LICENSE)). `openvpn-aws.patch` and the OpenVPN
binary are under OpenVPN's GPL-2.0; the image carries their source in `/usr/src/openvpn`.
