#!/usr/bin/env bash
# 定时拉取订阅；失败不覆盖上一次的产物
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/yunti}"
OUT_DIR="${OUT_DIR:-/var/lib/yunti}"
ENV_FILE="${ENV_FILE:-/etc/yunti-fetch/env}"

if [[ -r "$ENV_FILE" ]]; then
    # shellcheck disable=SC1090
    source "$ENV_FILE"
fi

: "${YT_EMAIL:?缺少 YT_EMAIL}"
: "${YT_PASSWORD:?缺少 YT_PASSWORD}"

mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

cd "$APP_DIR"
python3 src/fetch_all.py \
    --email "$YT_EMAIL" \
    --password "$YT_PASSWORD" \
    --out "$TMP" \
    --certs "$OUT_DIR/certs" \
    --xor-key-file "$OUT_DIR/xor_key.txt"

# 原子替换：只有新产物存在且非空才覆盖
if [[ -s "$TMP/sub.yaml" ]]; then
    install -m 600 "$TMP/sub.yaml" "$OUT_DIR/sub.yaml.new"
    mv -f "$OUT_DIR/sub.yaml.new" "$OUT_DIR/sub.yaml"
    echo "[$(date -Is)] 已更新：$(wc -c < "$OUT_DIR/sub.yaml") B"
else
    echo "[$(date -Is)] 未取到配置，保留旧文件" >&2
    exit 1
fi
