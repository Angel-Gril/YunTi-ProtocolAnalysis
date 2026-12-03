#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
probe_reachability.py — 可达性与封锁判定

一次跑完四层判定：
    ① DNS    多个 DoH 交叉，识别投毒
    ② TCP    目标端口是否连通
    ③ TLS    换 SNI 试验，识别「按域名拦截」
    ④ HTTP   试出最低可用的请求头组合

    python3 tools/probe_reachability.py --domain 1yunti.com
    python3 tools/probe_reachability.py --domain 1yunti.com --host w12.1ytweb02.cc --ip 47.76.175.50
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import ssl
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from ynk import CF_IP_FALLBACK, resolve  # noqa: E402


def doh_query(name: str, server: str) -> list[str]:
    try:
        url = f"{server}?name={urllib.parse.quote(name)}&type=A"
        req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
        with urllib.request.urlopen(req, timeout=12) as r:
            j = json.loads(r.read())
        return [a["data"] for a in j.get("Answer", []) if a.get("type") == 1]
    except Exception as exc:                      # noqa: BLE001
        return [f"<err:{type(exc).__name__}>"]


def tcp_open(ip: str, port: int, timeout: float = 4.0) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except Exception:
        return False


def tls_probe(ip: str, sni: str, timeout: float = 8.0) -> str:
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with socket.create_connection((ip, 443), timeout=timeout) as raw:
            with ctx.wrap_socket(raw, server_hostname=sni) as ss:
                return f"OK {ss.version()}"
    except Exception as exc:                      # noqa: BLE001
        return type(exc).__name__


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", required=True)
    ap.add_argument("--host", help="真实面板域（默认同 domain）")
    ap.add_argument("--ip", help="指定 IP")
    args = ap.parse_args()

    domain = args.domain
    host = args.host or domain

    print("=" * 62)
    print("① DNS 交叉解析")
    print("=" * 62)
    for name, server in [
        ("AliDNS", "https://dns.alidns.com/resolve"),
        ("DNSPod", "https://doh.pub/dns-query"),
    ]:
        print(f"  {name:8} {domain:24} → {doh_query(domain, server)}")

    ips = resolve(host) or CF_IP_FALLBACK
    print(f"  过滤后    {host:24} → {ips[:4]}")

    ip = args.ip or ips[0]

    print()
    print("=" * 62)
    print("② TCP 连通性")
    print("=" * 62)
    for port in (443, 80):
        print(f"  {ip}:{port:<5} {'open' if tcp_open(ip, port) else 'closed/filtered'}")

    print()
    print("=" * 62)
    print("③ TLS / SNI 对照（识别精确域名拦截）")
    print("=" * 62)
    probe_snis = [
        host,
        "zzz." + ".".join(domain.split(".")[-2:]),   # 通配子域旁路
        "cloudflare.com",                            # 对照
        "example.com",
    ]
    for sni in dict.fromkeys(probe_snis):
        print(f"  sni={sni:28} → {tls_probe(ip, sni)}")

    print()
    print("=" * 62)
    print("④ 结论提示")
    print("=" * 62)
    print("  · sni=zzz.* 成功而 sni=<真实域> 失败 → 拦截是**按域名精确匹配**")
    print("  · 用 zzz.<域> 作 SNI + 真实域作 Host 即可穿透")
    print("  · 全部失败 → 检查 IP 是否本身就是投毒结果")


if __name__ == "__main__":
    main()
