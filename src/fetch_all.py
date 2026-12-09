#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_all.py — 端到端：OSS 配置 → 登录 → 取 access_key → 下载 APXS → 解密 → YAML

前置（一次性）：
    python3 tools/extract_embedded.py --lib libapp.so --out out/certs \
            --payload out/oss_raw.bin --key-out out/xor_key.txt

运行：
    python3 src/fetch_all.py --email <EMAIL> --password <PASSWORD> --out out
    python3 src/fetch_all.py --certs out/certs --xor-key-file out/xor_key.txt ...

流程与客户端完全一致（见 docs/12-full-chain.md）：
    GET  <oss>/apos/1yt_apexv2.json?t=<ms>      oss cert          → XOR+Base64 → 域名与路径映射
    POST <api>/v2/auth/token                    api cert          → auth_data(JWT)
    GET  <api>/v2/feed/access-token             Authorization=JWT → access_key
    GET  <sub>/v2/feed/download?access_key=…    subscription cert → APXS 信封
    本地 AES-256-GCM 解密                                          → mihomo YAML
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apex_protocol as ap                    # noqa: E402
import extract_nodes as en                    # noqa: E402
from mtls import MtlsClient                   # noqa: E402

OSS_HOSTS = [
    ("tcdn-ax.getxlx.com", "/saos/apos/1yt_apexv2.json"),
    ("apisa-ax.cnossfile.com", "/apos/1yt_apexv2.json"),
    ("cdno01-ax.llguanglisf.com", "/apos/1yt_apexv2.json"),
    ("18.136.251.9", "/apos/1yt_apexv2.json"),
]

BLOB_NAME = "1yt_apexv2.json"


# ---------------------------------------------------------------- OSS

def norm_oss_path(path: str) -> str:
    """把 /saos/apos/xxx.json 统一成 /apos/xxx.json（两者等价，见报告）。"""
    if "/apos/" in path:
        return "/apos/" + path.split("/apos/", 1)[1]
    return path


def fetch_oss(cert_dir: str, xor_key: bytes | None, outdir: str):
    cli = MtlsClient(cert_dir, "oss")
    for host, path in OSS_HOSTS:
        for p in dict.fromkeys([path, norm_oss_path(path)]):
            url = f"{p}?t={int(time.time() * 1000)}"
            try:
                status, body = cli.request(host, url)
            except Exception as exc:                        # noqa: BLE001
                print(f"  {host:28} {type(exc).__name__}")
                continue
            print(f"  {host:28} {p:28} -> {status} {len(body)}B")
            if status != 200 or len(body) < 100:
                continue

            os.makedirs(outdir, exist_ok=True)
            open(os.path.join(outdir, "oss_raw.bin"), "wb").write(body)

            key = xor_key
            if key is None:
                key = derive_key(body, outdir)
            if key is None:
                print("    [!] 无 XOR 密钥，跳过")
                continue

            plain = bytes(b ^ key[i % len(key)] for i, b in enumerate(
                base64.b64decode(body.strip() + b"=" * (-len(body.strip()) % 4))))
            cfg = json.loads(plain)
            inner = json.loads(base64.b64decode(cfg["payload"]))
            open(os.path.join(outdir, "oss_config.json"), "w", encoding="utf-8").write(
                json.dumps(inner, ensure_ascii=False, indent=2))
            print(f"    ✅ OSS 解析成功：domains={len(inner.get('domains', []))} "
                  f"subscribe_domain={len(inner.get('subscribe_domain', []))}")
            return inner
    return None


def derive_key(body: bytes, outdir: str):
    """没有密钥文件时，用「明文以 { 开头」反推（需要 libapp.so）。"""
    lib = os.path.join(outdir, "libapp.so")
    if not os.path.exists(lib):
        print("    [!] 缺 xor_key.txt 且 out/libapp.so 不存在")
        return None
    blob = open(lib, "rb").read()
    raw = base64.b64decode(body.strip() + b"=" * (-len(body.strip()) % 4))
    want = raw[0] ^ ord("{")
    import re
    for m in re.finditer(rb"[ -~]{8,120}", blob):
        c = m.group()
        if c[0] != want:
            continue
        for n in (32, 24, 16):
            if len(c) < n or raw[1] ^ c[1 % n] != ord('"'):
                continue
            k = c[:n]
            out = bytes(b ^ k[i % n] for i, b in enumerate(raw))
            if out[:1] == b"{" and _is_json(out):
                open(os.path.join(outdir, "xor_key.txt"), "wb").write(k)
                return k
    return None


def _is_json(b: bytes) -> bool:
    try:
        json.loads(b)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 主流程

def main():
    a = argparse.ArgumentParser()
    a.add_argument("--email")
    a.add_argument("--password")
    a.add_argument("--certs", default="out/certs")
    a.add_argument("--xor-key-file", default="out/xor_key.txt")
    a.add_argument("--out", default="out")
    a.add_argument("--api-host", help="覆盖 OSS 里的域名（调试用）")
    a.add_argument("--sub-host", help="覆盖 OSS 里的订阅域（调试用）")
    args = a.parse_args()

    xor_key = None
    if os.path.exists(args.xor_key_file):
        xor_key = open(args.xor_key_file, "rb").read().strip()

    print("① 拉 OSS 配置")
    cfg = fetch_oss(args.certs, xor_key, args.out)
    if not cfg:
        sys.exit("OSS 配置拿不到")

    domains = cfg.get("domains") or []
    subs = cfg.get("subscribe_domain") or []
    if args.api_host:
        domains = [args.api_host]
    if args.sub_host:
        subs = [args.sub_host]
    print(f"   domains={domains}")
    print(f"   subscribe_domain={subs}")

    if not args.email or not args.password:
        sys.exit("需要 --email/--password")

    api = domains[0].replace("https://", "").strip("/")
    print(f"\n② 登录 {api}")
    cli = MtlsClient(args.certs, "api")
    status, body = cli.request(api, "/v2/auth/token", "POST",
                               {"email": args.email, "password": args.password})
    print("   ->", status, body[:120])
    if status != 200:
        sys.exit("登录失败")
    auth = json.loads(body)["data"]["auth_data"]
    sign_key = json.loads(body)["data"].get("sign_key")
    print("   auth:", auth[:32], "…")
    if sign_key:
        print("   sign_key:", sign_key[:16], "…（7.5.x 新增，当前接口未强制校验）")

    print("\n③ 取 access_key")
    status, body = cli.request(api, "/v2/feed/access-token", "GET",
                               headers={"Authorization": auth})
    print("   ->", status)
    if status != 200:
        sys.exit(f"access-token 失败: {body[:200]}")
    key = json.loads(body)["data"]["token"]
    print("   access_key:", key)

    print("\n④ 下载订阅")
    sub_cli = MtlsClient(args.certs, "subscription")
    blob = None
    for d in subs:
        host = d.replace("https://", "").strip("/")
        path = f"/v2/feed/download?access_key={key}"
        try:
            status, blob = sub_cli.request(host, path)
        except Exception as exc:                        # noqa: BLE001
            print(f"   {host} ERR {type(exc).__name__}")
            continue
        print(f"   {host} -> {status} {len(blob)}B")
        if status == 200 and blob[:4] == b"APXS":
            break
        blob = None
    if not blob:
        sys.exit("下载失败")

    open(os.path.join(args.out, "sub.apxs"), "wb").write(blob)
    info = ap.inspect(blob)
    print(f"   信封: version={info['version']} aesID={info['aes_key_id']} "
          f"signID={info['sign_key_id']} ct={info['ct_len']}B consistent={info['consistent']}")

    print("\n⑤ 解密")
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        sys.exit("需要 pip install cryptography")

    env = ap.parse(blob)
    plain = None
    for i, b64 in enumerate(ap.CANDIDATE_KEYS):
        k = base64.b64decode(b64)
        try:
            plain = AESGCM(k).decrypt(env.nonce, env.ciphertext + env.tag, env.aad())
            print(f"   key[{i}] ✅ {len(plain)}B")
            break
        except Exception:
            continue
    if plain is None:
        sys.exit("三个候选都不匹配（AAD 或密钥变了）")

    ypath = os.path.join(args.out, "sub.yaml")
    open(ypath, "wb").write(plain)

    kind, nodes, note = en.extract(plain)
    print(f"   格式={kind}  {note}")
    print(f"   已写出 {ypath}")


if __name__ == "__main__":
    main()
