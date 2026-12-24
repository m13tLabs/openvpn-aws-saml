# renovate: datasource=docker depName=alpine
ARG ALPINE_VERSION=3.25
FROM alpine:${ALPINE_VERSION} AS build
# renovate: datasource=github-tags depName=OpenVPN/openvpn versioning=semver
ARG OPENVPN_VERSION=2.6.24
# Checksum of the release tarball. Update it together with the version.
ARG OPENVPN_SHA256=159bd402bac1dfba4aafb021bf788be6a18b2238d1214d60fdc6713a72cf1f32
# hadolint ignore=DL3018
RUN apk add --no-cache build-base curl linux-headers libcap-ng-dev lz4-dev lzo-dev openssl-dev patch pkgconfig
WORKDIR /src
SHELL ["/bin/ash", "-o", "pipefail", "-c"]
RUN curl -fsSL -o openvpn.tar.gz \
      "https://github.com/OpenVPN/openvpn/releases/download/v${OPENVPN_VERSION}/openvpn-${OPENVPN_VERSION}.tar.gz" \
    && echo "${OPENVPN_SHA256}  openvpn.tar.gz" | sha256sum -c - \
    && tar xzf openvpn.tar.gz --strip-components=1
COPY openvpn-aws.patch .
RUN patch -p1 -F0 < openvpn-aws.patch \
    && ./configure --with-crypto-library=openssl --disable-plugin-auth-pam --disable-dco \
    && make -j"$(nproc)"

FROM alpine:${ALPINE_VERSION}
# hadolint ignore=DL3018
RUN apk add --no-cache iproute2-minimal iptables libcap-ng libcrypto3 libssl3 lz4-libs lzo python3 tinyproxy
COPY --from=build /src/src/openvpn/openvpn /usr/local/sbin/openvpn
# GPL-2.0: ship the source of the binary with it.
COPY --from=build /src/openvpn.tar.gz /src/openvpn-aws.patch /usr/src/openvpn/
COPY --chmod=0755 connect.py up.py /usr/local/bin/

ARG APP_VERSION=dev
ARG BUILD_DATE

LABEL org.opencontainers.image.authors='Martin Reinhardt (martin@m13t.de)' \
    org.opencontainers.image.created=$BUILD_DATE \
    org.opencontainers.image.version=$APP_VERSION \
    org.opencontainers.image.title='openvpn-aws-saml' \
    org.opencontainers.image.description='AWS Client VPN with SAML login in a headless container' \
    org.opencontainers.image.url='https://github.com/m13tLabs/openvpn-aws-saml' \
    org.opencontainers.image.documentation='https://github.com/m13tLabs/openvpn-aws-saml#readme' \
    org.opencontainers.image.source='https://github.com/m13tLabs/openvpn-aws-saml' \
    org.opencontainers.image.licenses='MIT AND GPL-2.0-only'

HEALTHCHECK --interval=15s CMD ["test", "-e", "/sys/class/net/tun0"]
ENTRYPOINT ["/usr/local/bin/connect.py"]
