#!/usr/bin/env bash
# Publish the workshop server on the internet through a Cloudflare Tunnel (Linux, macOS).
# Run ./install.sh first. See README.md, "Deploying".
#
#   ./tunnel.sh --token TOKEN --url https://8806.example.org
#                                   your own address, as a service that starts at boot
#   ./tunnel.sh                     check that tunnel; with none yet, ask for the token and address
#                                   and set it up. With FC_ALLOW_QUICK_TUNNEL=true in .env (for a
#                                   demonstration): a temporary https://<words>.trycloudflare.com
#                                   address instead, until Ctrl+C
#   ./tunnel.sh --check https://8806.example.org
#                                   check that API GET and POST reach the server through it
#   ./tunnel.sh --help              everything else
#
# Installs cloudflared when it is missing (Homebrew on macOS, else Cloudflare's build into .tools/).
# Wrangler is not needed: it deploys Cloudflare Workers and Pages, not tunnels.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ ! -x .venv/bin/python ]]; then
  echo "There is no .venv here yet: run ./install.sh first." >&2
  exit 1
fi
exec .venv/bin/python scripts/tunnel.py "$@"
