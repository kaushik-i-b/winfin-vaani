#!/usr/bin/env bash
# One-command setup of Winfin Vaani on a fresh Ubuntu 22.04/24.04 server (arm64 or amd64),
# e.g. an Oracle Cloud Always Free Ampere A1 VM. Run from the repository checkout:
#
#   sudo DOMAIN=vaani.example.in EMAIL=you@example.in ./scripts/deploy_server.sh   # HTTPS (needed for Exotel)
#   sudo ./scripts/deploy_server.sh                                                # HTTP on port 80 only
#
# What it does (idempotent; safe to re-run, e.g. after `git pull`):
#   1. installs Docker + Compose from Ubuntu's own packages
#   2. opens ports 80/443 in the host firewall (Oracle's Ubuntu images reject them by default)
#   3. creates .env with freshly generated secrets — ONLY if .env does not exist; never overwrites it
#   4. builds and starts the stack (SIMULATION mode; no provider keys, no real calls)
#   5. with DOMAIN set: host nginx + a Let's Encrypt certificate in front of the console
#
# Environment overrides: DOMAIN, EMAIL, SKIP_PACKAGES=1 (skip apt/firewall; for testing),
# and the compose image variables (PYTHON_IMAGE, NODE_IMAGE, NGINX_IMAGE, POSTGRES_IMAGE, REDIS_IMAGE).
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DOMAIN="${DOMAIN:-}"
EMAIL="${EMAIL:-}"
SKIP_PACKAGES="${SKIP_PACKAGES:-0}"

log() { printf '\n==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "run with sudo"
[ -f "$REPO_DIR/docker-compose.yml" ] || die "run from a winfin-vaani checkout"
if [ -n "$DOMAIN" ]; then
  [[ "$DOMAIN" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || die "DOMAIN looks invalid: $DOMAIN"
  [ -n "$EMAIL" ] || die "EMAIL is required with DOMAIN (Let's Encrypt expiry notices)"
fi
cd "$REPO_DIR"

install_packages() {
  log "Installing Docker and Compose (Ubuntu packages)"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q
  apt-get install -y -q docker.io docker-compose-v2 docker-buildx curl openssl
  systemctl enable --now docker
  if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ]; then usermod -aG docker "$SUDO_USER"; fi
  if [ -n "$DOMAIN" ]; then apt-get install -y -q nginx certbot python3-certbot-nginx; fi
}

open_firewall() {
  # Oracle's Ubuntu images end the INPUT chain with a REJECT rule; insert ACCEPTs above it.
  log "Opening ports 80 and 443 in the host firewall"
  local port pos
  for port in 80 443; do
    if iptables -C INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT 2>/dev/null; then continue; fi
    pos=$(iptables -L INPUT --line-numbers -n | awk '$2=="REJECT"{print $1; exit}')
    if [ -n "$pos" ]; then
      iptables -I INPUT "$pos" -p tcp -m state --state NEW --dport "$port" -j ACCEPT
    else
      iptables -A INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT
    fi
  done
  if command -v netfilter-persistent >/dev/null; then netfilter-persistent save >/dev/null; fi
  if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then ufw allow 80/tcp; ufw allow 443/tcp; fi
  echo "Also allow TCP 80 and 443 in the cloud console (Oracle: VCN > Security List > Ingress Rules)."
}

set_kv() {  # set_kv KEY VALUE — replace an existing KEY= line (dropping its comment) or append one
  local key="$1" value="$2"
  if grep -qE "^${key}=" .env; then
    (umask 077; awk -v k="$key" -v v="$value" 'BEGIN{FS=OFS="="} $1==k{print k "=" v; next} {print}' .env > .env.tmp)
    mv .env.tmp .env
  else
    printf '%s=%s\n' "$key" "$value" >> .env
  fi
}

create_env() {
  if [ -f .env ]; then
    log ".env already exists — keeping it unchanged (existing secrets are never overwritten)"
    return
  fi
  log "Creating .env with generated secrets"
  cp .env.example .env
  chmod 600 .env
  local demo_password
  demo_password="Vaani-$(openssl rand -hex 6)"
  set_kv APP_ENV production
  set_kv APP_MODE simulation
  set_kv JWT_SECRET "$(openssl rand -hex 32)"
  set_kv FIELD_ENCRYPTION_KEY "$(openssl rand -base64 32 | tr '+/' '-_')"
  set_kv WEBHOOK_SECRET "$(openssl rand -hex 24)"
  set_kv POSTGRES_PASSWORD "$(openssl rand -hex 24)"
  set_kv DEMO_PASSWORD "$demo_password"
  set_kv ENABLE_REAL_CALLS false
  set_kv ENABLE_BULK_CALLS false
  if [ -n "$DOMAIN" ]; then
    set_kv CORS_ORIGINS "https://$DOMAIN"
    set_kv PUBLIC_BASE_URL "https://$DOMAIN"
    set_kv PUBLIC_WEBSOCKET_URL "wss://$DOMAIN"
    set_kv WEB_BIND 127.0.0.1
    set_kv WEB_PORT 8080
  else
    set_kv WEB_BIND 0.0.0.0
    set_kv WEB_PORT 80
  fi
  chmod 600 .env
  if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ]; then chown "$SUDO_USER" .env; fi
  echo "Demo console users (admin@winfin.demo, supervisor@winfin.demo, ...) password: $demo_password"
  echo "It is stored as DEMO_PASSWORD in $REPO_DIR/.env (readable only by you)."
}

start_stack() {
  log "Building and starting the stack (first build takes several minutes)"
  docker compose up -d --build
  log "Waiting for the API to become healthy"
  local i
  for i in $(seq 1 60); do
    if [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q api)" 2>/dev/null)" = healthy ]; then
      echo "API healthy"; return
    fi
    sleep 5
  done
  docker compose logs --tail 80 api
  die "API did not become healthy within 5 minutes (logs above)"
}

setup_tls() {
  log "Configuring nginx + Let's Encrypt for $DOMAIN"
  cat > /etc/nginx/sites-available/winfin-vaani <<NGINX
server {
  listen 80;
  server_name ${DOMAIN};
  client_max_body_size 10m;
  location / {
    proxy_pass http://127.0.0.1:8080;
    proxy_http_version 1.1;
    proxy_set_header Upgrade \$http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host \$host;
    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto \$scheme;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
  }
}
NGINX
  ln -sf /etc/nginx/sites-available/winfin-vaani /etc/nginx/sites-enabled/winfin-vaani
  rm -f /etc/nginx/sites-enabled/default
  nginx -t
  systemctl reload nginx
  certbot --nginx -d "$DOMAIN" -m "$EMAIL" --agree-tos --redirect --non-interactive
}

if [ "$SKIP_PACKAGES" != 1 ]; then
  install_packages
  open_firewall
fi
create_env
start_stack
if [ -n "$DOMAIN" ] && [ "$SKIP_PACKAGES" != 1 ]; then setup_tls; fi

port="$(grep -E '^WEB_PORT=' .env | cut -d= -f2 | cut -d' ' -f1)"
log "Health check through the web container"
ok=0
for i in $(seq 1 30); do
  if curl -fsS --noproxy '*' "http://127.0.0.1:${port:-8080}/api/health"; then ok=1; echo; break; fi
  sleep 2
done
[ "$ok" = 1 ] || die "console not reachable on port ${port:-8080} (see: docker compose logs web)"
if [ -n "$DOMAIN" ]; then
  echo "Console: https://$DOMAIN"
else
  echo "Console: http://<this server's public IP>/  (HTTP only; set DOMAIN for HTTPS, required for Exotel)"
fi
echo "Mode: SIMULATION. Add provider keys to .env and re-run 'docker compose up -d' to enable real modes."
