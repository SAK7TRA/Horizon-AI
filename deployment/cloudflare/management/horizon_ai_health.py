#!/usr/bin/python3
"""Public DNS and certificate-verified HTTPS checks for Horizon AI."""
from __future__ import annotations
import argparse
import ipaddress
import json
import re
import subprocess
import time
from urllib.parse import urlencode

URL_RE = re.compile(r"https://([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com)\Z", re.I)
RESOLVERS = ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve")
INITIAL_DELAYS = (5, 10, 20, 40)
STEADY_INTERVAL = 60

def _curl(url: str, timeout: int, resolve: str | None = None, accept: str = "application/dns-json, application/json"):
    cmd = ["/usr/bin/curl", "-q", "--silent", "--show-error", "--noproxy", "*",
           "--proto", "=https", "--connect-timeout", "3", "--max-time", str(timeout),
           "--max-filesize", "1048576", "-H", f"Accept: {accept}", "-w", "\n%{http_code}"]
    if resolve:
        cmd += ["--resolve", resolve]
    cmd += ["--url", url]
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout + 2, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    body, sep, status = p.stdout.rpartition(b"\n")
    if p.returncode or not sep or status != b"200":
        return None
    return body

def dns_query(resolver: str, host: str, qtype: str):
    raw = _curl(resolver + "?" + urlencode({"name": host, "type": qtype}), 5)
    if raw is None:
        return "unavailable", []
    try:
        msg = json.loads(raw)
    except (ValueError, RecursionError):
        return "unavailable", []
    if not isinstance(msg, dict) or type(msg.get("Status")) is not int:
        return "unavailable", []
    if msg["Status"] == 3:
        return "nxdomain", []
    if msg["Status"] != 0:
        return "unavailable", []
    wanted = 1 if qtype == "A" else 28
    addresses = []
    for row in msg.get("Answer", []):
        if not isinstance(row, dict) or row.get("type") != wanted:
            continue
        try:
            ip = ipaddress.ip_address(row.get("data", ""))
        except ValueError:
            continue
        if ip.version == (4 if qtype == "A" else 6) and ip.is_global and not ip.is_multicast:
            if str(ip) not in addresses:
                addresses.append(str(ip))
    return ("addresses", addresses) if addresses else ("no-address", [])

def resolve_public(host: str):
    observations = []
    for qtype in ("A", "AAAA"):
        for resolver in RESOLVERS:
            status, addresses = dns_query(resolver, host, qtype)
            observations.append(status)
            if status == "addresses":
                return status, addresses
    if observations and all(x == "nxdomain" for x in observations):
        return "nxdomain", []
    return "unavailable", []

def https_healthy(host: str, addresses: list[str]) -> bool:
    # --resolve pins the connection to public DNS answers while retaining TLS SNI,
    # hostname verification, and normal CA validation. No -k/--insecure is used.
    for address in addresses[:4]:
        endpoint = f"{host}:443:{'[' + address + ']' if ':' in address else address}"
        raw = _curl(f"https://{host}/login", 12, resolve=endpoint,
                    accept="text/html,application/xhtml+xml")
        if raw is not None and b"OmniRoute" in raw:
            return True
    return False

def check(host: str):
    dns, addresses = resolve_public(host)
    if dns != "addresses":
        return False, f"public DNS {dns}"
    if not https_healthy(host, addresses):
        return False, "public HTTPS or OmniRoute login check failed"
    return True, "public DNS, certificate-verified HTTPS and OmniRoute login passed"

def verify(host: str, alive, log=print, delays=INITIAL_DELAYS, steady=STEADY_INTERVAL):
    """Keep the same connector alive through DNS/HTTPS publication delays."""
    attempt = 0
    while alive():
        ok, reason = check(host)
        if ok:
            log(f"{host}: {reason}")
            return True
        delay = delays[attempt] if attempt < len(delays) else steady
        log(f"{host}: {reason}; retrying in {delay}s while connector remains alive")
        attempt += 1
        deadline = time.monotonic() + delay
        while alive() and time.monotonic() < deadline:
            time.sleep(min(1, deadline - time.monotonic()))
    log(f"{host}: connector exited before public verification completed")
    return False

def main():
    p = argparse.ArgumentParser()
    p.add_argument("url")
    a = p.parse_args()
    m = URL_RE.fullmatch(a.url)
    if not m:
        p.error("expected an HTTPS trycloudflare.com URL")
    ok, reason = check(m.group(1).lower())
    print(reason)
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())
