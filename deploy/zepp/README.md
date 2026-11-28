# Zepp backend (optional)

The Zepp MCP is a third-party project: https://github.com/aryarfani/zepp-cloud-mcp (AGPL-3.0).
On the server it's cloned at `/opt/mcp-zepp`, pinned to upstream commit `c26680e`. Only our three homelab files live here. `deploy.sh` copies them into that clone.

- `Dockerfile.homelab`: Node 22 image that runs `src/server-node.ts`.
- `compose.homelab.yaml`: `network_mode: "container:mcp-toolbox"`, so Zepp listens on 127.0.0.1:8788 inside the toolbox's network namespace and only the toolbox can reach it. Recreate it after every toolbox recreate.
- `.dockerignore`

Zepp's own `.env` stays in `/opt/mcp-zepp/.env` and is never committed. To update upstream: `cd /opt/mcp-zepp && git pull`, bump the image tag in `compose.homelab.yaml`, and deploy.
