#!/usr/bin/env bash
# YunTi-ProtocolAnalysis 一键运行（Linux / macOS）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

LIBAPP="${LIBAPP:-out/libapp.so}"
OSSRAW="${OSSRAW:-out/oss_raw.bin}"
OUTDIR="${OUTDIR:-out}"

echo "==> 环境自检"
command -v python3 >/dev/null || { echo "需要 python3"; exit 1; }
python3 - <<'PY' || python3 -m pip install cryptography --quiet
import cryptography, sys
print("    cryptography:", cryptography.__version__)
PY

echo "==> 提取内嵌身份材料"
python3 tools/extract_embedded.py --lib "$LIBAPP" --out "$OUTDIR/certs" \
        --payload "$OSSRAW" --key-out "$OUTDIR/xor_key.txt"

if [[ -z "${YT_EMAIL:-}" || -z "${YT_PASSWORD:-}" ]]; then
    read -r -p "账号邮箱: " YT_EMAIL
    read -r -s -p "密码: " YT_PASSWORD; echo
fi

echo "==> 拉取订阅"
python3 src/fetch_all.py --email "$YT_EMAIL" --password "$YT_PASSWORD" --out "$OUTDIR"

echo "==> 汇总"
if [[ -f "$OUTDIR/sub.yaml" ]]; then
    printf "    输出: %s (%s B, %s 节点)\n" \
        "$OUTDIR/sub.yaml" \
        "$(wc -c < "$OUTDIR/sub.yaml")" \
        "$(grep -c '^  - {' "$OUTDIR/sub.yaml" || true)"
fi

echo "==> 校验（可选，有 mihomo 时）"
if command -v mihomo >/dev/null 2>&1; then
    mihomo -t -f "$OUTDIR/sub.yaml" && echo "    配置校验通过"
fi
