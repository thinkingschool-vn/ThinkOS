"""Write a copy of the Dockerfile whose RUN steps reach the network through a TLS-inspecting HTTPS proxy.

    python tools/image/proxy_dockerfile.py <Dockerfile> <out>

For builders whose only way out is such a proxy (a Claude Code cloud session, some company networks). Each RUN gets
the proxy's CA bundle, an apt config and https apt sources as BuildKit secret mounts, plus environment variables set
inside that one shell command. Secret mounts never land in a layer and nothing goes into ENV, so the image carries no
trace of the proxy. Every other line is copied unchanged.

The steps of the Rust stage are routed the same way: cargo takes the proxy from HTTPS_PROXY and the CA from
CARGO_HTTP_CAINFO. A step such as `RUN [ "$A" = b ] || ...` starts with a bracket and is a shell command; only a JSON list
(`RUN ["program", "argument"]`) is not.

The proxy's address is a secret file too, never part of the RUN text (0.686.4): a cloud session's proxy listens on a
new port after every restart, and BuildKit keys its cache on the RUN text, so a port in it threw away every cached layer
and made each release upload the whole image again.

The secrets the build then needs (see tools/image/build.sh): proxyurl (the proxy URL), proxyca (the CA bundle),
aptconf, aptsrc.
"""
import json
import re
import sys

MOUNTS = ("--mount=type=secret,id=proxyurl,target=/run/proxy/url,mode=0444 "
          "--mount=type=secret,id=proxyca,target=/run/proxy/ca.pem,mode=0444 "
          "--mount=type=secret,id=aptconf,target=/run/proxy/apt.conf,mode=0444 "
          "--mount=type=secret,id=aptsrc,target=/run/proxy/sources/debian.sources,mode=0444 ")
ENVS = ("export HTTPS_PROXY=\"$(cat /run/proxy/url)\" https_proxy=\"$(cat /run/proxy/url)\" "
        "SSL_CERT_FILE=/run/proxy/ca.pem NODE_EXTRA_CA_CERTS=/run/proxy/ca.pem "
        "REQUESTS_CA_BUNDLE=/run/proxy/ca.pem PIP_CERT=/run/proxy/ca.pem CURL_CA_BUNDLE=/run/proxy/ca.pem "
        "CARGO_HTTP_CAINFO=/run/proxy/ca.pem GIT_SSL_CAINFO=/run/proxy/ca.pem npm_config_cafile=/run/proxy/ca.pem APT_CONFIG=/run/proxy/apt.conf; ")


def _is_list(command):
    """Docker's own rule: a RUN that parses as a JSON list has no shell around it."""
    try:
        return isinstance(json.loads(command), list)
    except ValueError:
        return False


def route_through_proxy(text):
    """The Dockerfile text with every shell-form RUN wrapped; returns (text, number of RUN steps changed)."""
    out, n = [], 0
    for line in text.splitlines(keepends=True):
        m = re.match(r"^(\s*)RUN\s+(?!--)(.*)$", line, re.S)
        if m and not _is_list(m.group(2)):
            line = f"{m.group(1)}RUN {MOUNTS}{ENVS}{m.group(2)}"
            n += 1
        out.append(line)
    return "".join(out), n


if __name__ == "__main__":
    src, dst = sys.argv[1:3]
    with open(src, encoding="utf-8") as f:
        text, changed = route_through_proxy(f.read())
    with open(dst, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"{changed} RUN steps routed through the proxy")
