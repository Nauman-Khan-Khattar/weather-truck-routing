#!/usr/bin/env bash
# Run the app on your own server with Docker, behind Caddy.
#
#   ./deploy/install.sh                 # uses <server-ip>.sslip.io, no DNS needed
#   ./deploy/install.sh trucks.example.com
#   ./deploy/install.sh trucks.example.com --caddy   # also add the site to Caddy and reload it
#
# Safe to run again: it rebuilds the image and replaces the container.
set -euo pipefail

cd "$(dirname "$0")/.."

PORT="${APP_PORT:-8010}"
NAME="weather-truck-routing"
HOST="${1:-}"
ADD_CADDY="${2:-}"

if [ -z "$HOST" ] || [ "$HOST" = "--caddy" ]; then
  [ "$HOST" = "--caddy" ] && ADD_CADDY="--caddy"
  IP="$(curl -4 -fsS https://api.ipify.org)"
  HOST="${IP//./-}.sslip.io"
fi

# Keep one secret key across redeploys.
mkdir -p "$HOME/.config/$NAME"
KEY_FILE="$HOME/.config/$NAME/secret_key"
[ -f "$KEY_FILE" ] || (umask 077 && openssl rand -hex 32 > "$KEY_FILE")

echo "==> Building image"
docker build -t "$NAME" .

echo "==> Starting container on 127.0.0.1:$PORT"
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --restart unless-stopped \
  -p "127.0.0.1:$PORT:8000" \
  -e DJANGO_DEBUG=0 \
  -e DJANGO_SECRET_KEY="$(cat "$KEY_FILE")" \
  -e DJANGO_ALLOWED_HOSTS="$HOST,localhost,127.0.0.1" \
  "$NAME" >/dev/null

sleep 3
curl -fsS -o /dev/null "http://127.0.0.1:$PORT/" && echo "==> App is answering locally"

BLOCK="$HOST {
    encode gzip
    reverse_proxy 127.0.0.1:$PORT
}"

if [ "$ADD_CADDY" = "--caddy" ]; then
  CADDYFILE="${CADDYFILE:-/etc/caddy/Caddyfile}"
  if grep -q "^$HOST " "$CADDYFILE" 2>/dev/null; then
    echo "==> $HOST is already in $CADDYFILE"
  else
    sudo cp "$CADDYFILE" "$CADDYFILE.bak.$(date +%Y%m%d%H%M%S)"
    printf '\n%s\n' "$BLOCK" | sudo tee -a "$CADDYFILE" >/dev/null
    echo "==> Added $HOST to $CADDYFILE (a backup was saved next to it)"
  fi
  sudo caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null
  sudo systemctl reload caddy
  echo "==> Caddy reloaded. Open: https://$HOST"
else
  echo
  echo "Add this to your Caddyfile, then run: sudo systemctl reload caddy"
  echo
  echo "$BLOCK"
  echo
  echo "After that the site is at: https://$HOST"
fi
