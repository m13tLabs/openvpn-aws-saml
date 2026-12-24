# openvpn-aws-saml

AWS Client VPN with SAML login in a headless container: OpenVPN built from source with a protocol
patch, plus a small login helper. Public repo, published as a Docker image.
[README.md](README.md) covers usage and variables.

## Layout

- `Dockerfile`: builds the patched OpenVPN, then the Alpine runtime image.
- `openvpn-aws.patch`: the AWS protocol changes (GPL-2.0; everything else is MIT).
- `connect.py`: entrypoint. Firewall rules, HTTP proxy, login listener on port 35001, connection.
- `up.py`: OpenVPN `--up` script that writes the pushed DNS servers to `/etc/resolv.conf`.
- `smoke_test.sh`: run by CI with `$IMAGE`.
- `.github/workflows/`: CI and release via `m13tLabs/gh-actions-templates` docker templates.

## Commands

Run before declaring a change done:

```sh
docker build -t openvpn-aws-saml:dev . && IMAGE=openvpn-aws-saml:dev bash smoke_test.sh
docker run --rm -i hadolint/hadolint < Dockerfile
docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint
```

## Rules

- There is no test against a real AWS endpoint. A green build doesn't show that login works, so
  keep the README's note until someone has verified it.
- `OPENVPN_VERSION` has no leading `v` and needs a matching `OPENVPN_SHA256` (of the release
  tarball). Renovate only changes the version, so its OpenVPN PRs fail until the checksum is added.
- Keep `patch -F0`: a patch that no longer matches must fail the build. Renovate is limited to
  2.6.x; moving to 2.7 means porting the patch.
- Keep `/usr/src/openvpn` (tarball and patch) in the image; GPL-2.0 requires the source.
- `connect.py` uses the Python standard library only.
- A SAML response works once. Keep `--remap-usr1 SIGTERM` so a dropped connection ends the
  session instead of retrying with it.
- The firewall rules must keep allowing the VPN endpoint and DNS, and keep rejecting other new
  connections to private networks.
- Never log the SAML response, the login password or the proxy password.
- `/etc/resolv.conf` is shared with containers in the same network namespace: write it in place,
  never by rename.
- Changed variables or ports: update the README table, `compose.yml` and `smoke_test.sh`.
- Commits follow conventional commits; the changelog is generated from them. Don't edit
  `CHANGELOG.md` or `config.json` by hand.
- Releases publish to GHCR and Docker Hub, monthly and on demand.
