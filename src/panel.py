#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
panel.py — 面板客户端

把「登录 → 用户信息 → 节点清单 → 订阅链接 → 令牌轮换」封装成幂等方法。

用法：
    python3 src/panel.py --email <EMAIL> --password <PASSWORD> --dump out/
    python3 src/panel.py --cookie out/cookie.txt --dump out/       # 复用会话
    python3 src/panel.py --reset --cookie out/cookie.txt           # 轮换令牌
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ynk import Sess  # noqa: E402

# 观测到的面板入口（随运营方轮换，可用 --host/--ip 覆盖）
DEFAULT_HOST = "w12.1ytweb02.cc"
DEFAULT_IP = "47.76.175.50"

SUBS_RE = re.compile(r'"subscribe_url"\s*:\s*"([^"]+)"')
TOKEN_RE = re.compile(r"token=([A-Za-z0-9_]+)")
NODE_RE = re.compile(r'<h5 class="mb-1">([^<]+)</h5>')
STATE_RE = re.compile(r'legend-indicator bg-\w+"></span>([^<]*)</span>')


class Panel:
    def __init__(self, host: str = DEFAULT_HOST, ip: str | None = DEFAULT_IP):
        self.sess = Sess(host, ip=ip)

    # ------------------------------------------------------------ 会话

    @classmethod
    def login(cls, email: str, password: str,
              host: str = DEFAULT_HOST, ip: str | None = DEFAULT_IP) -> "Panel":
        """走网页真正使用的 /api/?action=login。

        注意：每次登录都会轮换服务端 session，**旧的 JWT 会立即失效**。
        因此这里只登录一次，之后一律复用 self.sess.cookies['auth']。
        """
        p = cls(host, ip)
        q = urllib.parse.urlencode({"action": "login", "email": email, "password": password})
        status, _hdrs, body = p.sess.req("GET", "/api/?" + q,
                                         headers={"Accept": "application/json"})
        if status != 200:
            raise RuntimeError(f"login failed: HTTP {status} {body[:160]}")
        try:
            data = json.loads(body)
        except Exception as exc:
            raise RuntimeError(f"login returned non-json: {body[:160]}") from exc
        token = data.get("data")
        if not token:
            raise RuntimeError(f"login returned no token: {body[:160]}")
        p.sess.cookies["auth"] = token
        return p

    @classmethod
    def from_cookie(cls, value: str,
                    host: str = DEFAULT_HOST, ip: str | None = DEFAULT_IP) -> "Panel":
        p = cls(host, ip)
        p.sess.cookies["auth"] = value.strip()
        return p

    # ------------------------------------------------------------ 接口

    def refresh_cache(self) -> dict:
        status, j = self.sess.get_json("/api?action=refreshcache")
        if not j or j.get("status") != "success":
            raise RuntimeError(f"refreshcache failed: HTTP {status}")
        return j["data"]

    def plan_list(self) -> list:
        status, j = self.sess.get_json("/api/v1/guest/plan/fetch")
        return (j or {}).get("data") or []

    def server_list(self) -> list[dict]:
        status, _h, body = self.sess.req("GET", "/api?action=showserverlist")
        names = NODE_RE.findall(body)
        states = STATE_RE.findall(body)
        out = []
        for i, name in enumerate(names):
            state = states[i].strip('"') if i < len(states) else "Unknown"
            out.append({"name": name.strip(), "status": state})
        return out

    def dashboard(self) -> str:
        status, _h, body = self.sess.req("GET", "/dashboard")
        if status != 200:
            raise RuntimeError(f"dashboard failed: HTTP {status}")
        return body

    def subscribe_url(self) -> str | None:
        m = SUBS_RE.search(self.dashboard())
        return m.group(1).replace("\\/", "/") if m else None

    def subscribe_token(self) -> str | None:
        url = self.subscribe_url()
        if not url:
            return None
        m = TOKEN_RE.search(url)
        return m.group(1) if m else None

    def tips_body(self) -> str:
        _s, _h, body = self.sess.req("GET", "/api?action=gettipsbody")
        return body

    def reset_subscribe(self) -> bool:
        """轮换订阅令牌（面板 UI 的「重置订阅」）。"""
        status, _h, body = self.sess.req("GET", f"/api?action=resetSecuritynew&t={int(time.time())}")
        try:
            return json.loads(body).get("code") == 1
        except Exception:
            return False

    # ------------------------------------------------------------ 导出

    def dump(self, outdir: str) -> dict:
        os.makedirs(outdir, exist_ok=True)
        result: dict = {}

        user = self.refresh_cache()
        result["user"] = user
        _write(os.path.join(outdir, "user.json"), json.dumps(user, ensure_ascii=False, indent=2))

        servers = self.server_list()
        result["servers"] = servers
        _write(os.path.join(outdir, "servers.json"),
               json.dumps(servers, ensure_ascii=False, indent=2))

        url = self.subscribe_url()
        result["subscribe_url"] = url
        if url:
            _write(os.path.join(outdir, "subscribe.txt"), url + "\n")

        token = self.sess.cookies.get("auth")
        if token:
            _write(os.path.join(outdir, "cookie.txt"), token + "\n", mode=0o600)

        return result


def _write(path: str, content: str, mode: int = 0o644):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser(description="Yunti panel client")
    ap.add_argument("--email")
    ap.add_argument("--password")
    ap.add_argument("--cookie", help="已登录的 auth JWT（避免二次登录顶号）")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--ip", default=DEFAULT_IP)
    ap.add_argument("--dump", help="输出目录")
    ap.add_argument("--reset", action="store_true", help="轮换订阅令牌")
    args = ap.parse_args()

    if args.cookie:
        p = Panel.from_cookie(args.cookie, host=args.host, ip=args.ip)
    elif args.email and args.password:
        p = Panel.login(args.email, args.password, host=args.host, ip=args.ip)
    else:
        ap.error("需要 --cookie 或 --email/--password")

    if args.reset:
        print("reset:", "ok" if p.reset_subscribe() else "failed")

    if args.dump:
        info = p.dump(args.dump)
        print(f"user   : {info['user'].get('email')}  plan_id={info['user'].get('plan_id')}")
        print(f"nodes  : {len(info['servers'])}")
        print(f"sub    : {info.get('subscribe_url')}")
        print(f"outdir : {os.path.abspath(args.dump)}")
    else:
        print("subscribe:", p.subscribe_url())


if __name__ == "__main__":
    main()
