#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sni_bypass.py — 用「通配子域 SNI + 真实 Host」穿透精确域名拦截

原理：证书是 `*.example.com`，用任意子域作 SNI 服务端照样返回同一张证书；
      而拦截名单里只有主域与 www，子域不在表内。

    python3 tools/sni_bypass.py --host w12.1ytweb02.cc --path /api/v1/guest/comm/config
    python3 tools/sni_bypass.py --host 1yunti.com --path / --sni zzz.1yunti.com
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from ynk import Sess  # noqa: E402


def wildcard_sni(host: str) -> str:
    """把 a.b.c 变成 zzz.b.c。"""
    parts = host.split(".")
    return "zzz." + ".".join(parts[-2:]) if len(parts) >= 2 else host


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True, help="HTTP Host（真实域）")
    ap.add_argument("--sni", help="TLS SNI（默认自动取通配子域）")
    ap.add_argument("--ip")
    ap.add_argument("--path", default="/")
    ap.add_argument("--method", default="GET")
    args = ap.parse_args()

    sni = args.sni or wildcard_sni(args.host)
    print(f"Host = {args.host}")
    print(f"SNI  = {sni}")
    print(f"IP   = {args.ip or '<自动解析>'}")

    s = Sess(args.host, sni=sni, ip=args.ip)
    status, headers, body = s.req(args.method, args.path)

    print("-" * 60)
    print(f"HTTP {status}")
    for k in ("server", "content-type", "location", "cf-ray", "server-timing"):
        if k in headers:
            print(f"{k}: {headers[k][0]}")
    print("-" * 60)
    print(body[:800])


if __name__ == "__main__":
    main()
