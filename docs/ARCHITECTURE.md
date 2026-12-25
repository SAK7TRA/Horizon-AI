# Horizon AI Architecture

## Overview

Horizon AI is a self-hosted deployment that connects a separately supplied custom
WebUI image to the third-party OmniRoute API gateway.

## Request path

```text
User -> Horizon AI WebUI -> OmniRoute OpenAI-compatible API -> AI providers/models
```

The WebUI reaches OmniRoute over the shared Docker network using
`http://omniroute:20128/v1`.

## Components

### Horizon AI WebUI
- Custom Docker image supplied outside this repository.
- Authentication enabled; public registration disabled.
- Persistent data mounted at `/app/backend/data`.
- Image name, host port, and host data directory are configurable in `deployment/webui/.env`.

### OmniRoute
- Third-party AI API gateway and provider manager.
- Dashboard, API, and Live WebSocket endpoints.
- Redis dependency and persistent application data.
- Creates the shared Docker network named `horizon-ai_default`.

### Deployment infrastructure
- Separate Docker Compose projects for OmniRoute and WebUI.
- Independent Cloudflare Quick Tunnel supervisors.
- systemd startup/restart management.
- Management tunnel health checks, durable notification state, and retry handling.

## Remote access

Separate Quick Tunnels expose the WebUI and OmniRoute management dashboard. Quick
Tunnel hostnames are ephemeral and must never be treated as authentication.

Sec Horizon Cloud is a separate Nextcloud deployment and is not part of this stack.

## Security and persistence

- Keep secrets in host-only `.env` and `/etc/horizon-ai` configuration files.
- Keep databases and runtime state outside version control.
- Preserve existing host data directories when updating Compose files.
- Expose OmniRoute only behind authentication or an auth-enforcing reverse proxy.
