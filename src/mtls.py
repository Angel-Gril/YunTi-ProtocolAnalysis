#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mtls.py — 带客户端证书的 HTTPS 请求（三人格：api / subscription / oss）

    这三张证书**不在** assets/cer/ 里，而是以 base64(JSON) 常量内嵌在 libapp.so。
    用 tools/extract_embedded.py 取出来之后，本模块负责按用途加载。

    from mtls import MtlsClient
    c = MtlsClient("out/certs", purpose="api")
    status, body = c.request("1ytaxapi.web.ak005.com", "/v2/auth/token", "POST", {...})
"""

from __future__ import annotations

import json
import os
import socket
import ssl

UA = "ua.net.1ytclient.app.apex/7.3.1"


class MtlsClient:
    def __init__(self, cert_dir: str, purpose: str, ua: str = UA, timeout: int = 25):
        self.cert_dir = cert_dir
        self.purpose = purpose
        self.ua = ua
        self.timeout = timeout

    def _ctx(self) -> ssl.SSLContext:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.set_alpn_protocols(["http/1.1"])
        cert = os.path.join(self.cert_dir, f"*_{self.purpose}_client_cert.pem")
        # 允许 p9_ 前缀差异：直接扫目录
        cand = [f for f in os.listdir(self.cert_dir)
                if f.endswith(f"_{self.purpose}_client_cert.pem")]
        if not cand:
            raise FileNotFoundError(f"{self.cert_dir} 里没有 purpose={self.purpose} 的证书")
        stem = cand[0][: -len("_client_cert.pem")]
        ctx.load_cert_chain(os.path.join(self.cert_dir, stem + "_client_cert.pem"),
                            os.path.join(self.cert_dir, stem + "_client_key.pem"))
        return ctx

    def request(self, host: str, path: str, method: str = "GET", body=None,
                headers: dict | None = None, ip: str | None = None):
        ctx = self._ctx()
        raw = socket.create_connection((ip or host, 443), timeout=self.timeout)
        ss = ctx.wrap_socket(raw, server_hostname=host)

        h = {
            "Host": host,
            "User-Agent": self.ua,
            "Accept": "application/json, */*",
            "Accept-Encoding": "identity",
            "X-Forwarded-Proto": "https",
            "Connection": "close",
        }
        payload = b""
        if body is not None:
            payload = body if isinstance(body, bytes) else json.dumps(body).encode()
            h["Content-Type"] = "application/json"
            h["Content-Length"] = str(len(payload))
        if headers:
            h.update(headers)

        ss.sendall((f"{method} {path} HTTP/1.1\r\n"
                    + "".join(f"{k}: {v}\r\n" for k, v in h.items())
                    + "\r\n").encode() + payload)

        data = b""
        while True:
            try:
                chunk = ss.recv(65536)
            except socket.timeout:
                break
            if not chunk:
                break
            data += chunk
            if len(data) > 8_000_000:
                break
        ss.close()

        head, _, rest = data.partition(b"\r\n\r\n")
        lines = head.decode("iso-8859-1", "ignore").split("\r\n")
        status = int(lines[0].split()[1]) if lines and lines[0].startswith("HTTP/") else 0

        hdrs = {}
        for ln in lines[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                hdrs.setdefault(k.strip().lower(), []).append(v.strip())
        if hdrs.get("transfer-encoding", [""])[0].lower() == "chunked":
            rest = _dechunk(rest)
        return status, rest


def _dechunk(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    while True:
        j = data.find(b"\r\n", i)
        if j < 0:
            break
        try:
            size = int(data[i:j].split(b";")[0], 16)
        except ValueError:
            break
        if size == 0:
            break
        out += data[j + 2: j + 2 + size]
        i = j + 2 + size + 2
    return bytes(out)
