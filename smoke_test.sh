#!/usr/bin/env bash
# Smoke test run by docker-ci.yml with $IMAGE set to the freshly built tag.
set -euo pipefail
: "${IMAGE:?IMAGE must be set to the image tag under test}"

echo "+ openvpn version and shipped sources"
docker run --rm --entrypoint sh "$IMAGE" -c \
  'openvpn --version | head -1; ls /usr/src/openvpn/openvpn.tar.gz /usr/src/openvpn/openvpn-aws.patch'

echo "+ startup: firewall rules and login listener"
profile="$(mktemp)"
printf 'client\nremote vpn.invalid 443\n' > "$profile"
chmod 0644 "$profile"
id="$(docker run -d --cap-add NET_ADMIN -v "$profile:/vpn/profile.ovpn:ro" "$IMAGE")"
trap 'docker rm -f "$id" >/dev/null; rm -f "$profile"' EXIT
sleep 3
docker logs "$id"
docker logs "$id" 2>&1 | grep -q 'Waiting for login'
docker exec "$id" iptables -S OUTPUT | grep -q '192.168.0.0/16'
# The endpoint doesn't resolve, so a login attempt has to answer 502.
docker exec "$id" python3 -c '
import urllib.error, urllib.request
try:
    urllib.request.urlopen("http://127.0.0.1:35001/", timeout=30)
except urllib.error.HTTPError as err:
    assert err.code == 502, err.code
else:
    raise SystemExit("expected 502")
'
