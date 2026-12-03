#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ynk.py — Yunti Network Kit
最小可用网络底座：DoH 解析 + SNI 直连 + 反代头 + 分块解码。

设计目标：在「DNS 被投毒 + SNI 被精确拦截」的网络里，
用纯标准库复现出一个浏览器能发出的请求。

依赖：仅 Python 3.8+ 标准库。
"""

from __future__ import annotations

import json
import socket
import ssl
import time
import urllib.parse
import urllib.request

# 观测到的 CF 边缘地址，作为解析失败时的兜底
CF_IP_FALLBACK = ["172.67.210.233", "104.21.75.34"]

DEFAULT_DOH = "https://dns.alidns.com/resolve"

# 80 端口挑战页硬编码的 Cookie（见 docs/03 §5.2）
HUMAN_VERIFY_COOKIE = {"human_verify": "passed_token_2026"}

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


# ---------------------------------------------------------------- DNS

def resolve(name: str, doh: str = DEFAULT_DOH, timeout: int = 15) -> list[str]:
    """用 DoH 解析 A 记录，过滤掉明显的投毒结果。

    只保留「出现在 Cloudflare 段或非黑洞地址」的答案。
    黑洞地址清单来自实测：93.46.8.90 / 46.82.174.69 等。
    """
    try:
        url = f"{doh}?name={urllib.parse.quote(name)}&type=A"
        req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            j = json.loads(r.read())
    except Exception:
        return []
    ips = [a["data"] for a in j.get("Answer", []) if a.get("type") == 1]
    return [ip for ip in ips if not _is_poison(ip)]


def _is_poison(ip: str) -> bool:
    """判定是否为已知投毒地址。"""
    if ip == "93.46.8.90":          # GFW 经典黑洞
        return True
    if ip.startswith("46.82."):     # 观测到的德国住宅投毒段
        return True
    if ip.startswith("8.7."):       # 观测到的另一投毒段
        return True
    return False


# ---------------------------------------------------------------- HTTP

def _dechunk(data: bytes) -> bytes:
    """解码 Transfer-Encoding: chunked。"""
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


class Sess:
    """一个极简的 HTTPS 会话。

    - 允许把「SNI」和「Host」分开（穿透 SNI 精确拦截的关键）
    - 允许直接指定 IP（绕过投毒）
    - 自动注入 X-Forwarded-Proto 与 human_verify
    """

    def __init__(self, host: str, sni: str | None = None, ip: str | None = None,
                 ua: str = BROWSER_UA, timeout: int = 12):
        self.host = host
        self.sni = sni or host
        self.ip = ip
        self.ua = ua
        self.timeout = timeout
        self.cookies: dict[str, str] = dict(HUMAN_VERIFY_COOKIE)

    # -- 连接 --------------------------------------------------------

    def _connect(self):
        candidates: list[str] = []
        if self.ip:
            candidates.append(self.ip)
        candidates += resolve(self.host)
        candidates += CF_IP_FALLBACK

        last = None
        for ip in dict.fromkeys(candidates):          # 去重保序
            try:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                ctx.set_alpn_protocols(["http/1.1"])
                raw = socket.create_connection((ip, 443), timeout=self.timeout)
                raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                ss = ctx.wrap_socket(raw, server_hostname=self.sni)
                return ss, ip
            except Exception as e:                     # noqa: BLE001
                last = e
        raise last if last else RuntimeError("no candidate ip")

    # -- 请求 --------------------------------------------------------

    def req(self, method: str, path: str, body=None, headers: dict | None = None,
            retries: int = 5, raw: bool = False):
        """发一个请求，返回 (status, headers, body)。

        失败重试 retries 次（网络拦截是概率性的，实测约 1/5 成功率）。
        """
        for attempt in range(retries):
            try:
                ss, _ip = self._connect()

                h = {
                    "Host": self.host,
                    "User-Agent": self.ua,
                    "Accept": "application/json, text/plain, */*",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                    "Accept-Encoding": "identity",
                    "X-Forwarded-Proto": "https",     # 缺了会 301 自环
                    "Connection": "close",
                }
                if self.cookies:
                    h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
                if headers:
                    h.update(headers)

                payload = b""
                if body is not None:
                    payload = body if isinstance(body, bytes) else json.dumps(body).encode()
                    h.setdefault("Content-Type", "application/json")
                    h["Content-Length"] = str(len(payload))

                head = f"{method} {path} HTTP/1.1\r\n" + "".join(
                    f"{k}: {v}\r\n" for k, v in h.items()) + "\r\n"
                ss.sendall(head.encode() + payload)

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

                if b"\r\n\r\n" not in data:
                    raise RuntimeError("no header separator")

                raw_head, _, rest = data.partition(b"\r\n\r\n")
                lines = raw_head.decode("iso-8859-1").split("\r\n")
                status = int(lines[0].split()[1])
                hdrs: dict[str, list[str]] = {}
                for ln in lines[1:]:
                    if ":" in ln:
                        k, v = ln.split(":", 1)
                        hdrs.setdefault(k.strip().lower(), []).append(v.strip())

                for sc in hdrs.get("set-cookie", []):
                    kv = sc.split(";")[0]
                    if "=" in kv:
                        k, v = kv.split("=", 1)
                        self.cookies[k.strip()] = v.strip()

                if hdrs.get("transfer-encoding", [""])[0].lower() == "chunked":
                    rest = _dechunk(rest)

                return status, hdrs, (rest if raw else rest.decode("utf-8", "replace"))

            except Exception as e:                    # noqa: BLE001
                if attempt == retries - 1:
                    return 0, {}, f"ERR {type(e).__name__}: {e}"
                time.sleep(0.4)

        return 0, {}, "ERR exhausted"

    # -- 便捷 --------------------------------------------------------

    def get_json(self, path: str, headers: dict | None = None):
        status, _hdrs, body = self.req("GET", path, headers=headers)
        try:
            return status, json.loads(body)
        except Exception:
            return status, None


if __name__ == "__main__":
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else "w12.1ytweb02.cc"
    sess = Sess(target)
    print(sess.req("GET", "/api/v1/guest/comm/config"))
