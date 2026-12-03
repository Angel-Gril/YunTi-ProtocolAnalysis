#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
extract_embedded.py — 从客户端 libapp.so 里取出「内置身份材料」与「XOR 密钥」

两类材料：
    ① 3 份 mTLS 客户端证书（purpose = api / subscription / oss）
    ② OSS 配置的 XOR 密钥（编译期 --dart-define=XOR_KEY 注入）

原理：
    ① 证书是 base64(JSON) 字面量，JSON 里带 client_cert_pem / client_key_pem
    ② XOR 密钥是 32 字符常量；用「明文以 {" 开头」这一事实做首字节预筛，
       再用整段 payload 能否解析成 JSON 做最终确认

    python3 tools/extract_embedded.py --lib libapp.so --out ./out/certs
    python3 tools/extract_embedded.py --lib libapp.so --xor-only --payload oss_raw.bin
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys


# ------------------------------------------------------------------ 证书

def extract_profiles(blob: bytes) -> list[dict]:
    """找出所有 base64(JSON) 形态的 mTLS 档案。"""
    out = []
    for m in re.finditer(rb"eyJ[A-Za-z0-9+/=]{80,40000}", blob):
        try:
            raw = base64.b64decode(m.group() + b"=" * (-len(m.group()) % 4))
            j = json.loads(raw)
        except Exception:
            continue
        if isinstance(j, dict) and ("client_cert_pem" in j or "client_key_pem" in j):
            out.append(j)
    return out


def write_profiles(profiles: list[dict], outdir: str) -> list[str]:
    os.makedirs(outdir, exist_ok=True)
    written = []
    for j in profiles:
        pid = j.get("profile_id", 0)
        purpose = j.get("purpose", "unknown")
        for k, suffix in (("client_cert_pem", "client_cert"), ("client_key_pem", "client_key")):
            if k not in j:
                continue
            path = os.path.join(outdir, f"p{pid}_{purpose}_{suffix}.pem")
            with open(path, "w", encoding="utf-8") as f:
                f.write(j[k])
            written.append(path)
    return written


# ------------------------------------------------------------------ XOR 密钥

def derive_xor_key(blob: bytes, payload_b64: bytes, maxlen: int = 64) -> bytes | None:
    """用「明文以 { 开头」反推 XOR 密钥。

    payload_b64 是抓到的原始响应（base64 文本）。
    """
    raw = base64.b64decode(payload_b64.strip() + b"=" * (-len(payload_b64.strip()) % 4))
    if not raw:
        return None

    want = raw[0] ^ ord("{")      # key[0] 必须等于它（才能让明文以 { 开头）

    cands = set()
    for m in re.finditer(rb"[ -~]{%d,120}" % 8, blob):
        c = m.group()
        if c[0] == want:
            cands.add(c)

    for c in cands:
        for n in (8, 16, 24, 32, 40, 48, 64):
            if len(c) < n or n > maxlen:
                continue
            k = c[:n]
            # 第二个字符必须是 " ——直接比明文，不能预先异或
            if raw[1] ^ k[1 % n] != ord('"'):
                continue
            out = bytes(b ^ k[i % n] for i, b in enumerate(raw))
            if out[:1] != b"{":
                continue
            try:
                json.loads(out)
            except Exception:
                continue
            return k
    return None


def decrypt_xor(payload_b64: bytes, key: bytes) -> bytes:
    raw = base64.b64decode(payload_b64.strip() + b"=" * (-len(payload_b64.strip()) % 4))
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(raw))


# ------------------------------------------------------------------ CLI

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lib", required=True, help="libapp.so（Android/Linux 均可）")
    ap.add_argument("--out", default="out/certs")
    ap.add_argument("--payload", help="抓到的 OSS 原始响应（base64 文本），用于反推 XOR 密钥")
    ap.add_argument("--key-out", default="out/xor_key.txt")
    ap.add_argument("--xor-only", action="store_true")
    args = ap.parse_args()

    blob = open(args.lib, "rb").read()
    print(f"libapp: {args.lib}  {len(blob)} B")

    if not args.xor_only:
        profiles = extract_profiles(blob)
        print(f"mTLS 档案: {len(profiles)} 份")
        for j in profiles:
            print(f"  profile_id={j.get('profile_id')} purpose={j.get('purpose')}")
        if profiles:
            paths = write_profiles(profiles, args.out)
            for p in paths:
                print("  写出", p)

    if args.payload:
        payload = open(args.payload, "rb").read()
        key = derive_xor_key(blob, payload)
        if key:
            os.makedirs(os.path.dirname(args.key_out) or ".", exist_ok=True)
            with open(args.key_out, "wb") as f:
                f.write(key)
            print(f"XOR 密钥: {key.decode()}  → {args.key_out}")
            plain = decrypt_xor(payload, key)
            print("解密后:", plain[:120])
        else:
            print("未能从该 payload 反推出密钥（可能不是 base64+JSON 形态）")


if __name__ == "__main__":
    main()
