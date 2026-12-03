#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
apk_recon.py — 客户端静态侦察（不运行样本）

    python3 tools/apk_recon.py --apk samples/yytapp.apk
    python3 tools/apk_recon.py --apk samples/yytapp.apk --lib lib/arm64-v8a/libapp.so

产出：
    · 打包信息（dex / so / assets 体积）
    · assets/config/config.yaml 全文
    · 端点常量（http(s)://…）
    · UA 模板
    · X-Client-* 头表
    · Apex 家族标记（APXS / apex-sub-*）
"""

from __future__ import annotations

import argparse
import re
import zipfile

URL_RE = re.compile(rb"https?://[ -~]{6,140}")
UA_RE = re.compile(rb"ua\.net\.[a-z0-9\.]+")
XCLIENT_RE = re.compile(rb"X-Client-[A-Za-z0-9\-]+")
APEX_MARKS = [b"APXS", b"apex-sub", b"apex-sub-v2", b"apex-sub-sign"]
SIGN_HINTS = [b"signature", b"Subscription signature rejected",
              b"bad signature length", b"Configuration signature invalid"]


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TB"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", required=True)
    ap.add_argument("--lib", default="lib/arm64-v8a/libapp.so")
    args = ap.parse_args()

    z = zipfile.ZipFile(args.apk)

    print("=" * 62)
    print("① 打包结构")
    print("=" * 62)
    for n in z.namelist():
        if n.endswith((".dex", ".so")) or "config.yaml" in n or "/cer" in n:
            print(f"  {human(z.getinfo(n).file_size):>10}  {n}")

    print()
    print("=" * 62)
    print("② assets/config/config.yaml")
    print("=" * 62)
    try:
        print(z.read("assets/flutter_assets/assets/config/config.yaml")
              .decode("utf-8", "replace"))
    except KeyError:
        print("  <不存在>")

    try:
        blob = z.read(args.lib)
    except KeyError:
        print(f"\n[!] {args.lib} 不存在，跳过字符串扫描")
        return

    print()
    print("=" * 62)
    print(f"③ 端点常量（{args.lib}）")
    print("=" * 62)
    urls = sorted({m.group().decode("ascii", "ignore") for m in URL_RE.finditer(blob)})
    for u in urls:
        if any(k in u for k in ("1yt", "yunti", "ytsub", "apos", "apex", "oss", "cdn", "jw23", "rundingtai")):
            print("  ", u)

    print()
    print("=" * 62)
    print("④ UA 模板")
    print("=" * 62)
    for m in sorted({m.group().decode() for m in UA_RE.finditer(blob)}):
        print("  ", m)

    print()
    print("=" * 62)
    print("⑤ X-Client-* 设备证明头")
    print("=" * 62)
    heads = sorted({m.group().decode() for m in XCLIENT_RE.finditer(blob)})
    for i, h in enumerate(heads, 1):
        print(f"  {i:2}. {h}")
    print(f"  共 {len(heads)} 个")

    print()
    print("=" * 62)
    print("⑥ Apex 家族标记")
    print("=" * 62)
    for mark in APEX_MARKS:
        n = len(re.findall(re.escape(mark), blob))
        if n:
            print(f"  {mark.decode():16} ×{n}")
    if not any(re.findall(re.escape(m), blob) for m in APEX_MARKS):
        print("  <未命中>")

    print()
    print("=" * 62)
    print("⑦ 签名相关错误文案（说明有验签分支）")
    print("=" * 62)
    for hint in SIGN_HINTS:
        n = len(re.findall(re.escape(hint), blob))
        if n:
            print(f"  {hint.decode():40} ×{n}")


if __name__ == "__main__":
    main()
