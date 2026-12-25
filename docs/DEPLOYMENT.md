# Horizon AI Deployment Guide

This repository contains deployment assets. It does not contain the custom WebUI
application source or its Docker build recipe.

## Requirements

- Debian 13 or compatible Linux.
- Docker Engine and Docker Compose plugin.
- The custom WebUI image, available locally or from a registry.
- `cloudflared`, Python 3, `curl`, systemd, and (if using notifications) `msmtp`.

## 1. OmniRoute

```bash
cd deployment/omniroute
cp .env.example .env
```

Edit `.env`. For an existing installation, set `OMNIROUTE_DATA_DIR` to the exact
existing host directory containing OmniRoute's `/app/data`; do not point it at a new
empty directory during migration. For a new installation, choose a persistent,
writable directory.

Keep `APP_BIND_HOST=127.0.0.1` unless you have explicitly enabled OmniRoute API
authentication or put an authentication-enforcing reverse proxy in front. Review
`REQUIRE_API_KEY` and configure dashboard login before exposing the service.

Start OmniRoute:

```bash
docker compose up -d
```

Dashboard default: `http://127.0.0.1:20128`.

This Compose project creates the shared Docker network `horizon-ai_default`.

## 2. Horizon AI WebUI

The default image is `horizon-ai:0.14.3-custom5`. The image is **not built or
published by this repository**. Before starting WebUI, build/import the custom image
or set `WEBUI_IMAGE` to an image available to Docker.

```bash
cd ../webui
cp .env.example .env
```

Edit `WEBUI_IMAGE`, `WEBUI_PORT`, and `WEBUI_DATA_DIR`. For an existing deployment,
keep `WEBUI_DATA_DIR` pointed at the current host data directory to retain accounts,
settings, and uploaded data. The default port is 3001.

Start WebUI:

```bash
docker compose up -d
```

WebUI connects to OmniRoute at `http://omniroute:20128/v1` over
`horizon-ai_default`. Start OmniRoute first so it creates the shared network.

## 3. Management tunnel configuration

Copy `deployment/cloudflare/management.env.example` to
`/etc/horizon-ai/management.env` and set `HORIZON_AI_SENDER` if email notifications
are required. Configure the recipient list at
`/etc/horizon-ai/management-recipients.txt` and `msmtp` at
`/etc/horizon-ai/msmtprc`; keep both outside the repository and restrict permissions.

The environment file supports:
- `HORIZON_AI_MANAGEMENT_ORIGIN` (default `http://127.0.0.1:20128`)
- `CLOUDFLARED_BIN` (default `/usr/local/bin/cloudflared`)
- `HORIZON_AI_SENDER`
- `HORIZON_AI_RECIPIENTS_FILE`
- `HORIZON_AI_SMTP_CONFIG` and `HORIZON_AI_SMTP_ACCOUNT`
- `HORIZON_AI_STATE_DIR`

The email sender is intentionally not hard-coded. If `HORIZON_AI_SENDER` is empty,
the management tunnel still runs but email notifications are disabled.

Install the management package from the repository root:

```bash
sudo ./deployment/scripts/install.sh
```

The installer backs up replaced package files, installs all three management Python
modules (health, notification, retry), the supervisor, email helper, and systemd unit.
It does not enable or start the service and does not overwrite existing SMTP or
recipient configuration.

Review the generated `/etc/horizon-ai/management.env`, run tests, then enable explicitly:

```bash
sudo systemctl enable --now horizon-ai-management-tunnel.service
sudo systemctl status horizon-ai-management-tunnel.service --no-pager
```

## 4. Systemd SMTP override

Both base tunnel services use `NoNewPrivileges=true`. Some `msmtp` configurations
that use `passwordeval` need to execute a helper and may fail under this restriction.
Only if that is the confirmed cause, inspect the helper and permissions, then create a
drop-in for the affected service, for example:

```ini
# /etc/systemd/system/horizon-ai-management-tunnel.service.d/override.conf
# Or use horizon-ai-webui-tunnel.service.d/override.conf for the WebUI unit.
[Service]
NoNewPrivileges=false
```

Apply with `sudo systemctl daemon-reload` and restart only the affected service. This
override weakens one hardening control; do not apply it without reviewing the helper.

## 5. WebUI tunnel service

The management package installer also installs the WebUI supervisor, its WebUI-specific
health/notification modules, and the WebUI systemd unit. It creates
`/etc/horizon-ai/webui.env` from the example if that file does not already exist.
Configure `HORIZON_AI_WEBUI_SENDER` and the protected recipient file if email
notifications are required.

After verifying the WebUI origin and tunnel configuration, enable it separately:

```bash
sudo systemctl enable --now horizon-ai-webui-tunnel.service
sudo systemctl status horizon-ai-webui-tunnel.service --no-pager
```

The WebUI tunnel uses its own durable state directory at
`/var/lib/horizon-ai/webui-tunnel-state`; do not remove uncertain notification state
without checking the SMTP outcome.

## 6. Reliability and delivery semantics

The management supervisor keeps the existing Cloudflared connector alive through
temporary public DNS/HTTPS failures. It does not recreate a healthy connector merely
because public verification or email delivery is unavailable.

SMTP cannot guarantee exactly-once delivery. Explicit SMTP 4xx responses are retried;
5xx responses are terminal; timeouts/ambiguous outcomes and interrupted in-flight
records are marked uncertain and are not automatically resubmitted. `accepted` means
the SMTP relay accepted the message, not that it reached an inbox.

## 7. Security

Never commit:
- API keys or provider credentials.
- SMTP passwords or recipient lists.
- Host `.env` files.
- Database files or persistent application data.
- Cloudflare credentials or temporary Quick Tunnel URLs.

Quick Tunnel URLs are not authentication. Protect both applications with their own
authentication controls.
