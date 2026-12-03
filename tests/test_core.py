#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
离线单测：信封结构 + 载荷嗅探 + URI 解析

    python3 tests/test_core.py
"""

from __future__ import annotations

import base64
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import apex_protocol as ap      # noqa: E402
import extract_nodes as en      # noqa: E402


def build_envelope(ct_len: int = 128, aes_id: int = 1, sign_id: int = 1) -> bytes:
    """按已知布局造一个信封（只为验证结构层，不含真密钥）。"""
    nonce = bytes(range(12))
    return (b"APXS" + bytes([2])
            + struct.pack(">I", aes_id)
            + struct.pack(">I", sign_id)
            + nonce
            + b"\xAB" * ct_len
            + b"\xCD" * 16
            + b"\xEF" * 64)


def test_envelope():
    blob = build_envelope()
    info = ap.inspect(blob)

    assert info["is_apxs"] is True
    assert info["version"] == 2
    assert info["aes_key_id"] == 1
    assert info["sign_key_id"] == 1
    assert info["nonce_len"] == 12
    assert info["tag_len"] == 16
    assert info["sig_len"] == 64
    assert info["consistent"] is True, "长度关系必须自洽"
    assert info["aad_len"] == 37, "AAD = 'apex-sub-v2\\0' + 25 字节头"
    print("[ok] envelope structure")


def test_envelope_bad():
    assert ap.looks_like_envelope(b"NOPE" + b"\x00" * 200) is False
    assert ap.inspect(b"short")["is_apxs"] is False
    print("[ok] envelope rejection")


def test_sniff_yaml():
    blob = b"proxies:\n  - name: a\n    type: trojan\n"
    kind, nodes, note = en.extract(blob)
    assert kind == "yaml", kind
    assert len(nodes) == 1
    print("[ok] sniff yaml")


def test_sniff_base64():
    uris = "\n".join([
        "vless://00000000-0000-0000-0000-000000000000@hk.example.invalid:14301?security=tls#%E9%A6%99%E6%B8%AF%2001",
        "trojan://pass@jp.example.invalid:443#%E6%97%A5%E6%9C%AC%2001",
    ])
    blob = base64.b64encode(uris.encode())
    kind, nodes, note = en.extract(blob)
    assert kind == "base64", kind
    assert len(nodes) == 2, len(nodes)
    assert nodes[0].scheme == "vless"
    assert nodes[0].host == "hk.example.invalid"
    assert nodes[0].port == 14301
    assert nodes[1].scheme == "trojan"
    print("[ok] sniff base64 + parse uri")


def test_sniff_apxs():
    kind, nodes, note = en.extract(build_envelope(64))
    assert kind == "apxs", kind
    assert nodes == []
    print("[ok] sniff apxs")


def test_render():
    nodes = [
        en.Node("香港 01", "vless",
                "vless://uuid@hk.example.invalid:14301?security=tls#香港01", "hk.example.invalid", 14301),
        en.Node("日本 01", "anytls",
                "anytls://pass@jp.example.invalid:443#日本01", "jp.example.invalid", 443,
                {"userinfo": "pass"}),
    ]
    out = en.render_mihomo(nodes)
    assert "proxies:" in out
    assert "type: vless" in out
    assert "type: anytls" in out
    assert "MATCH,PROXY" in out
    print("[ok] render mihomo")


if __name__ == "__main__":
    test_envelope()
    test_envelope_bad()
    test_sniff_yaml()
    test_sniff_base64()
    test_sniff_apxs()
    test_render()
    print("\nall tests passed")
