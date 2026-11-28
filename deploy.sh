#!/bin/sh
# Deploy the latest main on the server. Run as root in the checkout (default /opt/mcp-toolbox).
set -e
cd /opt/mcp-toolbox
git pull --ff-only
install -m 700 homelab/set-env-key /usr/local/sbin/set-env-key
docker compose up -d --build
# Zepp shares mcp-toolbox's network namespace, so it must be recreated after every toolbox recreate.
if [ -d /opt/mcp-zepp ]; then
  cp deploy/zepp/Dockerfile.homelab deploy/zepp/compose.homelab.yaml deploy/zepp/.dockerignore /opt/mcp-zepp/
  (cd /opt/mcp-zepp && docker compose -f compose.homelab.yaml up -d --build --force-recreate)
fi
echo "Deployed $(git rev-parse --short HEAD)"
