#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
extract_nodes.py — 订阅载荷格式嗅探 + 节点抽取 + mihomo 渲染

支持四种载荷形态：
    ① APXS 信封          → 交给 apex_protocol 解密
    ② 明文 Clash YAML    → 直接校验
    ③ base64(URI 列表)   → 解码后按 URI 解析
    ④ 明文 URI 列表      → 直接解析

    python3 src/extract_nodes.py --in sub.bin --out sub.yaml
    python3 src/extract_nodes.py --in sub.bin --sniff
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.parse
from dataclasses import dataclass, field

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apex_protocol as ap  # noqa: E402

SCHEMES = ("vless", "vmess", "trojan", "ss", "ssr", "anytls",
           "hysteria2", "hy2", "tuic", "wireguard", "socks", "http")


# ---------------------------------------------------------------- 嗅探

def sniff(blob: bytes) -> str:
    if ap.looks_like_envelope(blob):
        return "apxs"

    head = blob[:4096]
    if b"proxies:" in head or b"proxy-groups:" in head:
        return "yaml"

    for s in SCHEMES:
        if head.lstrip().startswith(s.encode()):
            return "uri-list"

    # base64 形态
    try:
        compact = re.sub(rb"\s+", b"", blob)
        decoded = base64.b64decode(compact + b"=" * (-len(compact) % 4))
        if any(s.encode() + b"://" in decoded[:2048] for s in SCHEMES):
            return "base64"
    except Exception:
        pass

    return "unknown"


# ---------------------------------------------------------------- 解析

@dataclass
class Node:
    name: str
    scheme: str
    raw: str
    host: str = ""
    port: int = 0
    extra: dict = field(default_factory=dict)


def parse_uri(uri: str) -> Node | None:
    try:
        u = urllib.parse.urlsplit(uri.strip())
    except Exception:
        return None
    if not u.scheme:
        return None

    name = urllib.parse.unquote(u.fragment) if u.fragment else f"{u.scheme}-{u.hostname}"

    if u.scheme == "vmess":
        # vmess:// 是 base64(JSON)
        try:
            raw = base64.b64decode(uri.split("://", 1)[1] + "==")
            j = json.loads(raw)
            return Node(j.get("ps", "vmess"), "vmess", uri,
                        j.get("add", ""), int(j.get("port", 0)), j)
        except Exception:
            return None

    return Node(name=name, scheme=u.scheme, raw=uri,
                host=u.hostname or "", port=u.port or 0,
                extra={"userinfo": u.username or ""})


def parse_uri_list(text: str) -> list[Node]:
    nodes = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "://" not in line:
            continue
        n = parse_uri(line)
        if n:
            nodes.append(n)
    return nodes


def extract(blob: bytes) -> tuple[str, list[Node], str]:
    """返回 (形态, 节点列表, 说明)。"""
    kind = sniff(blob)

    if kind == "apxs":
        return kind, [], "APXS 信封，请先 apxs_decrypt.py 解密"

    if kind == "yaml":
        try:
            import yaml  # 可选
            doc = yaml.safe_load(blob.decode("utf-8", "replace"))
            proxies = (doc or {}).get("proxies") or []
            nodes = [Node(p.get("name", "?"), p.get("type", "?"), "",
                          p.get("server", ""), int(p.get("port", 0)), p) for p in proxies]
            return kind, nodes, f"YAML，{len(nodes)} 个 proxies"
        except ImportError:
            names = re.findall(r"^\s*-\s*name:\s*(.+)$", blob.decode("utf-8", "replace"), re.M)
            return kind, [Node(n.strip(), "?", "", "", 0, {}) for n in names], \
                f"YAML（无 pyyaml），按 name 计数 {len(names)}"

    if kind == "base64":
        compact = re.sub(rb"\s+", b"", blob)
        decoded = base64.b64decode(compact + b"=" * (-len(compact) % 4))
        nodes = parse_uri_list(decoded.decode("utf-8", "replace"))
        return kind, nodes, f"base64 → {len(nodes)} 条 URI"

    if kind == "uri-list":
        nodes = parse_uri_list(blob.decode("utf-8", "replace"))
        return kind, nodes, f"明文 URI，{len(nodes)} 条"

    return kind, [], "未知格式"


# ---------------------------------------------------------------- 渲染

def render_mihomo(nodes: list[Node], group: str = "PROXY") -> str:
    """把节点渲染成最小可用的 mihomo YAML。"""
    lines = ["mixed-port: 7890", "allow-lan: false", "mode: rule", "log-level: info", ""]
    lines.append("proxies:")

    for n in nodes:
        if n.scheme == "vless" and n.host:
            u = urllib.parse.urlsplit(n.raw)
            q = urllib.parse.parse_qs(u.query)
            lines += [
                f"  - name: {json.dumps(n.name, ensure_ascii=False)}",
                "    type: vless",
                f"    server: {n.host}",
                f"    port: {n.port or 443}",
                f"    uuid: {u.username or ''}",
                "    udp: true",
                f"    tls: {'true' if q.get('security', [''])[0] in ('tls', 'reality') else 'false'}",
            ]
        elif n.scheme == "trojan" and n.host:
            lines += [
                f"  - name: {json.dumps(n.name, ensure_ascii=False)}",
                "    type: trojan",
                f"    server: {n.host}",
                f"    port: {n.port or 443}",
                f"    password: {n.extra.get('userinfo', '')}",
                "    udp: true",
            ]
        elif n.scheme == "anytls" and n.host:
            lines += [
                f"  - name: {json.dumps(n.name, ensure_ascii=False)}",
                "    type: anytls",
                f"    server: {n.host}",
                f"    port: {n.port or 443}",
                f"    password: {n.extra.get('userinfo', '')}",
                "    client-fingerprint: chrome",
            ]
        else:
            lines += [
                f"  # 未支持的类型，原样保留：{n.scheme}",
                f"  # {n.raw[:120]}",
            ]

    names = ", ".join(json.dumps(n.name, ensure_ascii=False) for n in nodes) or ""
    lines += [
        "",
        "proxy-groups:",
        f"  - name: {group}",
        "    type: select",
        "    proxies:",
    ] + [f"      - {json.dumps(n.name, ensure_ascii=False)}" for n in nodes] + [
        "",
        "rules:",
        f"  - MATCH,{group}",
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- CLI

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out")
    p.add_argument("--sniff", action="store_true")
    p.add_argument("--json", action="store_true", help="以 JSON 输出节点列表")
    args = p.parse_args()

    blob = open(args.inp, "rb").read()
    kind, nodes, note = extract(blob)

    print(f"format : {kind}")
    print(f"note   : {note}")
    print(f"nodes  : {len(nodes)}")

    if args.sniff:
        return

    for n in nodes[:20]:
        print(f"   - {n.name:24} {n.scheme:10} {n.host}:{n.port}")
    if len(nodes) > 20:
        print(f"   … 其余 {len(nodes) - 20} 个")

    if args.json:
        print(json.dumps([n.__dict__ for n in nodes], ensure_ascii=False, indent=2))

    if args.out and nodes:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(render_mihomo(nodes))
        print(f"written: {args.out}")


if __name__ == "__main__":
    main()
