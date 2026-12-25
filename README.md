# Horizon AI

<p align="center">
  <img src="assets/horizon-ai-showcase.png" alt="Horizon AI — Self-Hosted AI Platform" width="100%">
</p>

<p align="center">
  <strong>Build · Integrate · Deploy · Automate</strong>
</p>


Horizon AI is a self-hosted AI platform that connects a custom WebUI to
[OmniRoute](https://github.com/cheaperinference/omniroute) for provider management
and OpenAI-compatible model routing.

This repository contains deployment configuration, tunnel supervisors, management
notification/retry code, documentation, and tests. It does **not** contain the
custom WebUI application source or a Dockerfile for building that image.

## Architecture

```text
User
  |
  v
Horizon AI WebUI (custom image supplied separately)
  |
  v
OmniRoute API gateway
  |
  v
Configured AI providers and models
```

## Components

- **Horizon AI WebUI:** custom Docker image; authentication enabled and public signup disabled.
- **OmniRoute:** third-party API gateway/provider manager with Redis and persistent application data.
- **Cloudflare Quick Tunnels:** independent WebUI and OmniRoute management entry points.
- **Management supervisor:** maintains the Cloudflare connector across public DNS/HTTPS outages.
- **Notifications:** per-recipient durable state, SMTP retry handling, and uncertain-delivery suppression.

## Repository layout

```text
deployment/
  cloudflare/       # Tunnel supervisors and management support modules
  omniroute/        # OmniRoute Compose and environment template
  scripts/          # Management package installer and email helper
  systemd/           # Service units
  webui/             # WebUI Compose and environment template
docs/                # Architecture and deployment guides
tests/               # Automated management tests
```

## Prerequisites

- Debian 13 or a compatible Linux distribution.
- Docker Engine and Docker Compose plugin.
- `cloudflared` installed on the host (the management package expects its path in
  `CLOUDFLARED_BIN`; default `/usr/local/bin/cloudflared`).
- `curl`, Python 3, `msmtp` (for email notifications), and systemd.
- The custom WebUI image. The default tag is `horizon-ai:0.14.3-custom5`.
  **This repository does not build or publish that image.** Build/import it separately
  or configure `WEBUI_IMAGE` to an image available to the Docker host before starting
  the WebUI Compose project.

## Deployment

Read [the deployment guide](docs/DEPLOYMENT.md) before starting services. In particular:

1. Preserve existing host data paths when migrating an existing deployment.
2. Start OmniRoute first; its Compose project creates the shared `horizon-ai_default`
   Docker network.
3. Ensure the custom WebUI image exists locally or is pullable from its registry.
4. Configure WebUI environment values and start WebUI.
5. Configure and install tunnel services only after local origins pass health checks.

## Security

Never commit API keys, provider credentials, SMTP passwords, recipient lists, private
`.env` files, databases, Cloudflare credentials, or temporary Quick Tunnel URLs.
Cloudflare Quick Tunnel URLs are not authentication. Keep WebUI authentication enabled
and protect OmniRoute's management dashboard with its own login or an authenticated
reverse proxy.

The management systemd unit defaults to `NoNewPrivileges=true`. Some `msmtp`
`passwordeval` configurations may fail under that restriction. If your deployment
requires it, use a narrowly scoped systemd drop-in to set `NoNewPrivileges=false`
only after reviewing the password helper and its permissions. Do not change the base
unit blindly.

## Tests

Run:

```bash
./tests/run-tests.sh
```

The tests mock network and SMTP interactions; they do not validate a live Cloudflare,
DNS, SMTP, OmniRoute, or WebUI deployment.

## Project status and license

This is a deployment/infrastructure repository, not the WebUI source repository.
The WebUI image remains an external prerequisite. No license has been selected yet;
until one is added, do not assume this repository grants reuse or redistribution rights.
