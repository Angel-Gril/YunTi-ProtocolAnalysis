#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sub_probe.py — 订阅端点状态矩阵

把「拉不到订阅」这件事拆成一张可判读的表：
路径 × UA × 端口 × 变体，一次跑完。

    python3 tools/sub_probe.py --token T_xxx
    python3 tools/sub_probe.py --token T_xxx --host 1ytapi02.1ytsub.com --watch --interval 300
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from ynk import Sess, resolve  # noqa: E402

UAS = [
    ("clash", "clash-verge/v2.0.0"),
    ("mihomo", "mihomo/1.19.0"),
    ("v2rayn", "v2rayN/6.42"),
    ("dart", "Dart/3.12 (dart:io)"),
    ("client", "ua.net.1ytclient.app.apex/7.3.1"),
    ("browser", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"),
]

FLAGS = ["", "&flag=clash", "&flag=mihomo", "&flag=sing-box"]


def probe_matrix(host: str, token: str) -> list[tuple]:
    rows = []
    for name, ua in UAS:
        s = Sess(host, ua=ua)
        st, hd, bd = s.req("GET", f"/api/v1/client/subscribe?token={token}",
                           raw=True, retries=2)
        rows.append((name, "-", st, len(bd), bd[:48]))

    for flag in FLAGS[1:]:
        s = Sess(host, ua="ua.net.1ytclient.app.apex/7.3.1")
        st, hd, bd = s.req("GET", f"/api/v1/client/subscribe?token={token}{flag}",
                           raw=True, retries=2)
        rows.append(("client", flag.lstrip("&"), st, len(bd), bd[:48]))
    return rows


def probe_ports(ips: list[str]) -> list[tuple]:
    rows = []
    for ip in ips[:2]:
        for port in (443, 80, 2053, 2083, 2087, 2096):
            try:
                with socket.create_connection((ip, port), timeout=4):
                    rows.append((ip, port, "tcp-open"))
            except Exception as exc:              # noqa: BLE001
                rows.append((ip, port, type(exc).__name__))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--token", required=True)
    ap.add_argument("--host", default="1ytapi02.1ytsub.com")
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--interval", type=int, default=300)
    args = ap.parse_args()

    while True:
        print("=" * 66)
        print(f"host = {args.host}   token = {args.token[:12]}…   {time.strftime('%F %T')}")
        print("=" * 66)

        print("\n[端口]")
        for ip, port, note in probe_ports(resolve(args.host)):
            print(f"  {ip:18} :{port:<5} {note}")

        print("\n[UA × flag]")
        print(f"  {'ua':10} {'flag':14} {'code':>5} {'bytes':>8}  head")
        for name, flag, st, n, head in probe_matrix(args.host, args.token):
            print(f"  {name:10} {flag:14} {st:>5} {n:>8}  {head!r}")

        ok = any(row[2] == 200 and row[3] > 200
                 for row in probe_matrix(args.host, args.token))
        print(f"\n判定：{'✅ 可用' if ok else '❌ 源站不可用（520/521 → 非 token/UA 问题）'}")

        if not args.watch or ok:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
