#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEPLOYMENT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
UNIT="horizon-ai-management-tunnel.service"
BACKUP_ROOT="${HORIZON_AI_BACKUP_ROOT:-/var/backups/horizon-ai/management-package}"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$BACKUP_ROOT/$STAMP"
DEST_LIB="/usr/local/lib/horizon-ai"
DEST_SBIN="/usr/local/sbin"
DEST_SYSTEMD="/etc/systemd/system"
CONFIG_DIR="/etc/horizon-ai"

for active_unit in "$UNIT" "horizon-ai-webui-tunnel.service"; do
    if systemctl is-active --quiet "$active_unit"; then
        echo "Refusing install: $active_unit is active. Stop it explicitly before installation." >&2
        exit 1
    fi
done

sources=(
    "$DEST_SBIN/horizon-ai-management-tunnel"
    "$DEST_SBIN/horizon-ai-send-email"
    "$DEST_SYSTEMD/$UNIT"
    "$DEST_LIB/horizon_ai_health.py"
    "$DEST_LIB/horizon_ai_notify.py"
    "$DEST_LIB/horizon_ai_retry.py"
    "$DEST_SBIN/horizon-ai-webui-tunnel"
    "$DEST_SYSTEMD/horizon-ai-webui-tunnel.service"
    "/usr/local/lib/horizon-ai/webui/horizon_ai_webui_health.py"
    "/usr/local/lib/horizon-ai/webui/horizon_ai_webui_notify.py"
)
for target in "${sources[@]}"; do
    if [[ -e "$target" ]]; then
        mkdir -p "$BACKUP"
        cp -a "$target" "$BACKUP/"
    fi
done

install -d -o root -g root -m 755 "$DEST_LIB" "$DEST_SBIN" "$DEST_SYSTEMD"
install -d -o root -g root -m 755 /usr/local/lib/horizon-ai/webui
install -d -o root -g root -m 700 "$CONFIG_DIR/management-state" /var/lib/horizon-ai/webui-tunnel-state
install -d -o root -g root -m 755 /var/log/horizon-ai

install -o root -g root -m 644 "$DEPLOYMENT_ROOT/cloudflare/management/horizon_ai_health.py" "$DEST_LIB/horizon_ai_health.py"
install -o root -g root -m 644 "$DEPLOYMENT_ROOT/cloudflare/management/horizon_ai_notify.py" "$DEST_LIB/horizon_ai_notify.py"
install -o root -g root -m 644 "$DEPLOYMENT_ROOT/cloudflare/management/horizon_ai_retry.py" "$DEST_LIB/horizon_ai_retry.py"
install -o root -g root -m 755 "$DEPLOYMENT_ROOT/cloudflare/horizon-ai-management-tunnel" "$DEST_SBIN/horizon-ai-management-tunnel"
install -o root -g root -m 755 "$DEPLOYMENT_ROOT/scripts/horizon-ai-send-email" "$DEST_SBIN/horizon-ai-send-email"
install -o root -g root -m 644 "$DEPLOYMENT_ROOT/systemd/$UNIT" "$DEST_SYSTEMD/$UNIT"
install -o root -g root -m 644 "$DEPLOYMENT_ROOT/cloudflare/webui/horizon_ai_webui_health.py" /usr/local/lib/horizon-ai/webui/horizon_ai_webui_health.py
install -o root -g root -m 644 "$DEPLOYMENT_ROOT/cloudflare/webui/horizon_ai_webui_notify.py" /usr/local/lib/horizon-ai/webui/horizon_ai_webui_notify.py
install -o root -g root -m 755 "$DEPLOYMENT_ROOT/cloudflare/horizon-ai-webui-tunnel" "$DEST_SBIN/horizon-ai-webui-tunnel"
install -o root -g root -m 644 "$DEPLOYMENT_ROOT/systemd/horizon-ai-webui-tunnel.service" "$DEST_SYSTEMD/horizon-ai-webui-tunnel.service"

if [[ ! -e "$CONFIG_DIR/webui.env" && -f "$DEPLOYMENT_ROOT/cloudflare/webui.env.example" ]]; then
    install -o root -g root -m 600 "$DEPLOYMENT_ROOT/cloudflare/webui.env.example" "$CONFIG_DIR/webui.env"
    echo "Created $CONFIG_DIR/webui.env; edit it before enabling the WebUI tunnel."
fi

if [[ ! -e "$CONFIG_DIR/management.env" && -f "$DEPLOYMENT_ROOT/cloudflare/management.env.example" ]]; then
    install -o root -g root -m 600 "$DEPLOYMENT_ROOT/cloudflare/management.env.example" "$CONFIG_DIR/management.env"
    echo "Created $CONFIG_DIR/management.env; edit it before enabling notifications."
fi

systemctl daemon-reload
echo "Horizon AI tunnel package installed. Neither tunnel service was enabled or started."
if [[ -d "$BACKUP" ]]; then
    echo "Previous files backed up to: $BACKUP"
else
    echo "No previous package files needed backup."
fi
echo "Review $CONFIG_DIR/management.env, $CONFIG_DIR/webui.env, and the recipient/SMTP files before enabling."
echo "Run the repository tests, then enable explicitly with systemctl."
