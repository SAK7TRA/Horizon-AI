#!/usr/bin/python3
"""Public DNS and HTTPS checks for the Horizon AI WebUI Quick Tunnel."""
from __future__ import annotations
import argparse
import sys
import subprocess
import time
from pathlib import Path
sys.path.insert(0, "/usr/local/lib/horizon-ai")
from horizon_ai_health import URL_RE, resolve_public, _curl, INITIAL_DELAYS, STEADY_INTERVAL

def local_ready(origin: str = "http://127.0.0.1:3001") -> bool:
    # Local origin is HTTP by default; the public verifier remains HTTPS-only.
    try:
        result = subprocess.run(
            ["/usr/bin/curl", "-q", "--silent", "--show-error", "--fail",
             "--noproxy", "*", "--proto", "=http,https", "--max-time", "8",
             "-H", "Accept: text/html,application/xhtml+xml", "--url",
             origin.rstrip("/") + "/"],
            capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and bool(result.stdout.strip())

def https_healthy(host: str, addresses: list[str]) -> bool:
    for address in addresses[:4]:
        endpoint = f"{host}:443:{'[' + address + ']' if ':' in address else address}"
        raw = _curl(f"https://{host}/", 12, resolve=endpoint,
                    accept="text/html,application/xhtml+xml")
        if raw is not None and raw.strip():
            return True
    return False

def check(host: str):
    dns, addresses = resolve_public(host)
    if dns != "addresses":
        return False, f"public DNS {dns}"
    if not https_healthy(host, addresses):
        return False, "public HTTPS or WebUI root check failed"
    return True, "public DNS and certificate-verified WebUI HTTPS passed"

def verify(host: str, alive, log=print, delays=INITIAL_DELAYS, steady=STEADY_INTERVAL):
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
