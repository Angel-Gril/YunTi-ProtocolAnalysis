#!/usr/bin/env bash
# 一次性安装：把代码铺到 /opt/yunti，凭据放 /etc/yunti-fetch/env（600），
# 产物落 /var/lib/yunti（700），并启用 6 小时定时器。
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "需要 root"; exit 1; }

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR=/opt/yunti
OUT_DIR=/var/lib/yunti
ENV_DIR=/etc/yunti-fetch

install -d -m 755 "$APP_DIR"
cp -a "$SRC/src" "$SRC/tools" "$SRC/deploy" "$APP_DIR/"
install -d -m 700 "$OUT_DIR"
install -d -m 700 "$ENV_DIR"

if [[ ! -f "$ENV_DIR/env" ]]; then
    umask 077
    cat > "$ENV_DIR/env" <<'EOF'
YT_EMAIL=CHANGE_ME
YT_PASSWORD=CHANGE_ME
EOF
    echo "已生成 $ENV_DIR/env，请填入账号后重跑"
fi
chmod 600 "$ENV_DIR/env"

install -m 755 "$SRC/deploy/yunti-fetch.sh" "$APP_DIR/deploy/yunti-fetch.sh"
install -m 644 "$SRC/deploy/yunti-fetch.service" /etc/systemd/system/
install -m 644 "$SRC/deploy/yunti-fetch.timer"   /etc/systemd/system/

systemctl daemon-reload
systemctl enable --now yunti-fetch.timer

echo "完成。查看：systemctl status yunti-fetch.timer"
echo "      立即跑一次：systemctl start yunti-fetch.service"
