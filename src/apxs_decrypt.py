#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
apxs_decrypt.py — 信封解密 CLI

    python3 src/apxs_decrypt.py --in sub.apxs --out sub.yaml
    python3 src/apxs_decrypt.py --in sub.apxs --inspect           # 只看结构
    python3 src/apxs_decrypt.py --in sub.apxs --key <hex32>       # 指定密钥
    python3 src/apxs_decrypt.py --in sub.apxs --search libapp.so  # 校验式搜索
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apex_protocol as ap  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--in", dest="inp", required=True, help="信封文件")
    p.add_argument("--out", help="解密输出")
    p.add_argument("--key", help="AES 密钥（hex）")
    p.add_argument("--pub", help="Ed25519 公钥（hex）")
    p.add_argument("--search", help="从二进制里搜密钥（需真信封）")
    p.add_argument("--inspect", action="store_true", help="只做结构体检")
    args = p.parse_args()

    blob = open(args.inp, "rb").read()

    info = ap.inspect(blob)
    for k, v in info.items():
        print(f"{k:20} = {v}")

    if args.inspect or not info.get("is_apxs"):
        if not info.get("is_apxs"):
            print("\n[!] 不是 APXS 信封 —— 试试 src/extract_nodes.py 的格式嗅探")
        return

    key = bytes.fromhex(args.key) if args.key else ap.KEY_AES
    pub = bytes.fromhex(args.pub) if args.pub else ap.KEY_SIGN

    if args.search:
        print("\n[*] 校验式搜索…")
        cands = ap.find_32b_constants(args.search)
        print(f"    候选 {len(cands)} 个")
        hit = ap.search_aes_key(blob, cands)
        if hit:
            key = hit
            print(f"[+] 命中 AES 密钥: {hit.hex()}")

    if key:
        try:
            if ap.verify_tag(blob, key):
                print("[+] GCM tag 校验通过")
            else:
                print("[!] GCM tag 校验失败（密钥或 AAD 不对）")
        except Exception as exc:
            print(f"[!] tag 校验不可用: {exc}")

        try:
            plain = ap.decrypt_ctr(blob, key)
            print(f"[+] 解密成功，明文 {len(plain)} 字节")
            if args.out:
                with open(args.out, "wb") as f:
                    f.write(plain)
                print(f"    已写入 {args.out}")
            else:
                print(plain[:400].decode("utf-8", "replace"))
        except Exception as exc:
            print(f"[!] 解密失败: {exc}")
    else:
        print("\n[!] 没有可用密钥。拿到真信封后用 --search <libapp.so> 做校验式搜索。")

    if pub:
        try:
            print("[+] 签名校验通过" if ap.verify_signature(blob, pub) else "[!] 签名校验失败")
        except Exception as exc:
            print(f"[!] 签名校验不可用: {exc}")


if __name__ == "__main__":
    main()
