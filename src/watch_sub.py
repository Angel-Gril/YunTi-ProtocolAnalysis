#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
watch_sub.py — 订阅看门狗：源站一恢复，自动落成 YAML

    # 一直等（默认 300s 一次）
    python3 src/watch_sub.py --url-file out/subscribe.txt --out out/sub.yaml

    # 只探一次
    python3 src/watch_sub.py --url-file out/subscribe.txt --once

    # 带 APXS 解密（需要 cryptography）
    python3 src/watch_sub.py --url-file out/subscribe.txt --out out/sub.yaml --decrypt

设计：轮询本身无副作用；只有拿到 200 且长度足够的响应才落盘。
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apex_protocol as ap          # noqa: E402
import extract_nodes as en          # noqa: E402
from ynk import Sess                # noqa: E402

UA = "ua.net.1ytclient.app.apex/7.3.1"


def fetch_once(url: str, timeout: int = 20):
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    path = parts.path + (("?" + parts.query) if parts.query else "")
    s = Sess(host, ua=UA, timeout=timeout)
    status, headers, body = s.req("GET", path, raw=True, retries=2)
    return status, headers, body


def handle(body: bytes, outdir: str) -> str:
    os.makedirs(outdir, exist_ok=True)

    raw_path = os.path.join(outdir, "sub.bin")
    with open(raw_path, "wb") as f:
        f.write(body)
    print(f"    raw  → {raw_path} ({len(body)} B)")

    kind = en.sniff(body)
    print(f"    format = {kind}")

    if kind == "apxs":
        info = ap.inspect(body)
        print(f"    envelope: version={info.get('version')} "
              f"aesID={info.get('aes_key_id')} signID={info.get('sign_key_id')} "
              f"consistent={info.get('consistent')}")

        cand = ap.try_candidates(body)
        print(f"    key probe: {cand['detail']}")
        if not cand["aes_key"]:
            print("    [!] 三个内置候选都不匹配 GCM tag —— AAD 或加密模式与预期不同")
            return raw_path

        import base64
        key = base64.b64decode(cand["aes_key"])
        plain = ap.decrypt_ctr(body, key)      # 厂商文档称 GCM；此处按 CTR 先试
        print(f"    decrypted {len(plain)} B")
        kind2, nodes, note = en.extract(plain)
        print(f"    inner format = {kind2} / {note}")
        if nodes:
            ypath = os.path.join(outdir, "sub.yaml")
            with open(ypath, "w", encoding="utf-8") as f:
                f.write(en.render_mihomo(nodes))
            print(f"    yaml → {ypath} ({len(nodes)} nodes)")
        return raw_path

    nodes = []
    if kind != "unknown":
        _, nodes, note = en.extract(body)
        print(f"    {note}")
    if nodes:
        ypath = os.path.join(outdir, "sub.yaml")
        with open(ypath, "w", encoding="utf-8") as f:
            f.write(en.render_mihomo(nodes))
        print(f"    yaml → {ypath} ({len(nodes)} nodes)")
    else:
        print("    [!] 识别不出节点，原始字节已保留")
    return raw_path


def main():
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--url")
    ap_.add_argument("--url-file")
    ap_.add_argument("--out", default="out")
    ap_.add_argument("--interval", type=int, default=300)
    ap_.add_argument("--once", action="store_true")
    ap_.add_argument("--decrypt", action="store_true", help="保留参数，暂不影响流程")
    args = ap_.parse_args()

    url = args.url or (open(args.url_file, encoding="utf-8").read().strip()
                       if args.url_file else None)
    if not url:
        ap_.error("需要 --url 或 --url-file")

    host = urllib.parse.urlsplit(url).hostname

    while True:
        ts = time.strftime("%F %T")
        status, headers, body = fetch_once(url)
        ct = (headers.get("content-type") or [""])[0]
        print(f"[{ts}] {host} -> {status} {len(body)}B {ct[:32]}")

        if status == 200 and len(body) > 200:
            print("[+] 源站恢复，开始解析")
            handle(body, args.out)
            return

        if status in (520, 521, 522, 523, 524):
            print("    … CF 源站错误，继续等")
        elif status == 0:
            print("    … 连接失败，继续等")
        else:
            print("    … 非预期状态，继续等")

        if args.once:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
