#!/usr/bin/python3
"""Persistent, per-recipient Horizon AI email notification engine."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from horizon_ai_health import URL_RE, verify

RECIPIENT_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\Z")
TERMINAL = {"accepted", "permanent", "uncertain", "in-flight"}

def address_key(address):
    local, domain = address.rsplit("@", 1)
    return local + "@" + domain.lower()

def read_recipients(path):
    result, seen = [], set()
    for line in Path(path).read_text().splitlines():
        address = line.strip()
        if not address or address.startswith("#"):
            continue
        if not RECIPIENT_RE.fullmatch(address):
            raise ValueError("recipient file contains an invalid email address")
        key = address_key(address)
        if key not in seen:
            seen.add(key)
            result.append(address)
    return result

def state_key(host, address):
    return hashlib.sha256(f"{host}\0{address_key(address)}".encode()).hexdigest()

@contextmanager
def file_lock(path, nonblocking=False):
    fd = os.open(path, os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
    try:
        flags = fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0)
        try:
            fcntl.flock(fd, flags)
        except BlockingIOError:
            yield False
        else:
            yield True
    finally:
        os.close(fd)

def save_state(path, status, detail):
    fd, tmp = tempfile.mkstemp(prefix=".notify-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump({"status": status, "detail": detail,
                       "at_utc": datetime.now(timezone.utc).isoformat()}, f)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        dfd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def load_status(path):
    try:
        obj = json.loads(path.read_text())
        return obj.get("status") if isinstance(obj, dict) else None
    except FileNotFoundError:
        return None

def submit_mail(recipient, host, sender, smtp_config, smtp_account):
    msg = EmailMessage()
    msg["From"] = f"Horizon AI <{sender}>"
    msg["To"] = recipient
    msg["Subject"] = "Horizon AI management dashboard is available"
    msg["Date"] = format_datetime(datetime.now(timezone.utc))
    msg["Message-ID"] = f"<horizon-ai.{state_key(host, recipient)}@{sender.rsplit('@',1)[1]}>"
    msg.set_content(
        "Hello,\n\nThe Horizon AI management dashboard is publicly reachable.\n\n"
        f"URL: https://{host}\n\n"
        "Sign in with your existing OmniRoute credentials. The URL is not an access-control mechanism; "
        "keep it and your credentials private.\n\nHorizon AI\n")
    cmd = ["/usr/bin/msmtp", f"--file={smtp_config}", f"--account={smtp_account}",
           "--logfile=-", "--", recipient]
    try:
        result = subprocess.run(cmd, input=msg.as_bytes(), capture_output=True,
                                timeout=25, check=False)
    except FileNotFoundError:
        return "retry", "msmtp unavailable before submission"
    except subprocess.TimeoutExpired:
        return "uncertain", "msmtp timed out; automatic resubmission withheld"
    if result.returncode == 0:
        return "accepted", "SMTP relay accepted"
    # msmtp's --logfile=- emits smtpstatus=NNN on stdout for explicit SMTP rejects.
    match = re.search(rb"(?:^|\s)smtpstatus=([45][0-9]{2})(?:\s|$)", result.stdout)
    if match:
        code = match.group(1).decode()
        return ("retry" if code.startswith("4") else "permanent"), f"SMTP {code}"
    return "uncertain", f"msmtp exit {result.returncode}; no explicit SMTP rejection"

def deliver_round(state_dir, host, recipients, sender, smtp_config, smtp_account, alive):
    results = []
    for number, recipient in enumerate(recipients, 1):
        key = state_key(host, recipient)
        state = state_dir / f"{key}.json"
        with file_lock(state_dir / f"{key}.lock"):
            previous = load_status(state)
            if previous in TERMINAL:
                status = "uncertain" if previous == "in-flight" else previous
                print(f"{host}: recipient {number}: already recorded as {status}; skipped", flush=True)
            elif not alive():
                print(f"{host}: connector exited; remaining recipients skipped", flush=True)
                results.append("stopped")
                break
            else:
                save_state(state, "in-flight", "starting SMTP submission")
                status, detail = submit_mail(recipient, host, sender, smtp_config, smtp_account)
                save_state(state, status, detail)
                print(f"{host}: recipient {number}: {detail}", flush=True)
            results.append(status)
    return results

def connector_start_time(pid):
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()
        return fields[19] if fields[0] not in ("Z", "X") else None
    except (OSError, IndexError):
        return None

def run(url, pid, start, recipients_file, sender, smtp_config, smtp_account,
        state_dir, retry_interval=60):
    match = URL_RE.fullmatch(url)
    if not match:
        raise ValueError("invalid Quick Tunnel URL")
    host = match.group(1).lower()
    def alive():
        return connector_start_time(pid) == start
    if not alive():
        print("matching connector is not alive; suppressing notification", flush=True)
        return 1
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = state_dir.stat()
    if st.st_uid != os.geteuid() or (st.st_mode & 0o777) != 0o700:
        raise PermissionError("notification state directory must be owned by service user and mode 0700")
    if not verify(host, alive):
        return 1
    recipients = read_recipients(recipients_file)
    if not recipients:
        raise ValueError("no configured recipients")
    while alive():
        results = deliver_round(state_dir, host, recipients, sender, smtp_config, smtp_account, alive)
        if not alive() or "stopped" in results:
            return 1
        if "retry" not in results:
            return 0
        print(f"{host}: temporary SMTP failure; retrying pending recipients in {retry_interval}s", flush=True)
        deadline = time.monotonic() + retry_interval
        while alive() and time.monotonic() < deadline:
            time.sleep(min(1, deadline - time.monotonic()))
    return 1

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--pid", required=True, type=int)
    p.add_argument("--start", required=True)
    p.add_argument("--recipients-file", type=Path, default=Path("/etc/horizon-ai/management-recipients.txt"))
    p.add_argument("--sender", required=True)
    p.add_argument("--smtp-config", type=Path, default=Path("/etc/horizon-ai/msmtprc"))
    p.add_argument("--smtp-account", default="horizon-ai")
    p.add_argument("--state-dir", type=Path, default=Path("/etc/horizon-ai/management-state"))
    a = p.parse_args()
    if a.pid <= 1 or not RECIPIENT_RE.fullmatch(a.sender):
        p.error("invalid PID or sender")
    return run(a.url, a.pid, a.start, a.recipients_file, a.sender,
               a.smtp_config, a.smtp_account, a.state_dir)

if __name__ == "__main__":
    raise SystemExit(main())
