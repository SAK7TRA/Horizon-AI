# Horizon AI Management Quick Tunnel

Replacement package for Debian 13. It exposes only the existing OmniRoute management
origin `http://127.0.0.1:20128` through a Cloudflare Quick Tunnel.

## Design

- The supervisor owns the `cloudflared` process and retains the same connector through
  public DNS/HTTPS outages. It only creates a new tunnel after the connector exits.
- The public verifier queries Cloudflare DNS-over-HTTPS and Google DNS-over-HTTPS,
  accepts only public A/AAAA addresses, pins HTTPS probes to those addresses, and
  retains normal certificate/hostname validation. It checks that `/login` contains
  `OmniRoute`.
- The notification worker waits for public verification, then sends one message per
  configured recipient. State is durable and keyed by hostname + normalized recipient.
- SMTP `4xx` outcomes are retryable. Explicit `5xx` outcomes are permanent. Timeouts
  and unclear outcomes are `uncertain` and are not automatically resubmitted. An
  `in-flight` record found after a crash is also treated as uncertain.
- Email failure is isolated from tunnel supervision. A healthy connector is not
  restarted because DNS or SMTP is temporarily unavailable.

## Important delivery semantics

SMTP cannot provide true exactly-once delivery. If a process dies after the remote
SMTP server accepts a message but before local state is committed, the outcome is
ambiguous. This package deliberately suppresses automatic resubmission in that case.
An operator must inspect the SMTP/provider logs and decide whether to reset that
recipient's state. This favours avoiding duplicates over guaranteed delivery.

`accepted` means the SMTP relay accepted the message, not that the recipient's inbox
received or displayed it.

## Install

Run `sudo ./deployment/scripts/install.sh` from the repository root. The installer:
1. Resolves source files relative to the repository, so it can run from any working directory.
2. Refuses to proceed if the old unit is active.
3. Backs up replaced scripts, modules, and units under
   `/var/backups/horizon-ai/management-package/`.
4. Installs the management health, notification, and retry modules.
5. Installs the WebUI health and notification modules and both tunnel supervisors.
6. Installs both systemd units and creates protected example environment files.
7. Does not enable or start either service.

Configure `/etc/horizon-ai/management.env`, `/etc/horizon-ai/webui.env`, and the
protected recipient/SMTP files. The sender, origin, and cloudflared executable are configurable; no sender address is embedded in the repository. Review the installed files, run the tests, then enable/start explicitly.

## Test

```bash
cd /path/to/Horizon-AI
./tests/run-tests.sh
```

Tests mock network and SMTP interactions; they do not prove the live Cloudflare,
Gmail, DNS, or OmniRoute path works.

## Enable after tests

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now horizon-ai-management-tunnel.service
sudo systemctl status horizon-ai-management-tunnel.service --no-pager
sudo journalctl -u horizon-ai-management-tunnel.service -f
```

Inspect the notification state under `/etc/horizon-ai/management-state/`.
Do not manually delete `in-flight`/`uncertain` states until the SMTP outcome is
investigated.

## Rollback

```bash
sudo systemctl disable --now horizon-ai-management-tunnel.service
sudo ls -1dt /var/backups/horizon-ai/management-package/*
```

Restore the backed-up files from the selected timestamped directory to their
original paths, then:

```bash
sudo systemctl daemon-reload
```

Only re-enable the old unit if you explicitly want the old behaviour back. This
package does not touch Sec Horizon Cloud, Nextcloud, MariaDB, Minecraft, or any other
container/service.
