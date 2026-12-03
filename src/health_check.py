#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
health_check.py — 订阅健康检查

    python3 src/health_check.py --url "https://<SUB_HOST>/api/v1/client/subscribe?token=T_xxx"
    python3 src/health_check.py --file out/subscribe.txt --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from extract_nodes import extract, sniff   # noqa: E402
from ynk import Sess                        # noqa: E402


def check(url: str, timeout: int = 20) -> dict:
    parts = __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit(url)
    host = parts.hostname or ""
    path = parts.path + (("?" + parts.query) if parts.query else "")

    t0 = time.time()
    s = Sess(host, timeout=timeout, ua="ua.net.1ytclient.app.apex/7.3.1")
    status, headers, body = s.req("GET", path, raw=True)
    dt = (time.time() - t0) * 1000

    ct = (headers.get("content-type") or [""])[0]
    result = {
        "url_host": host,
        "status": status,
        "content_type": ct,
        "bytes": len(body),
        "ms": round(dt),
        "ok": status == 200 and len(body) > 100,
        "format": None,
        "nodes": 0,
    }

    if result["ok"]:
        kind, nodes, _note = extract(body)
        result["format"] = kind
        result["nodes"] = len(nodes)
        result["ok"] = kind != "unknown"

    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url")
    ap.add_argument("--file", help="含订阅 URL 的文件（一行）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--interval", type=int, default=300)
    args = ap.parse_args()

    url = args.url or (open(args.file).read().strip() if args.file else None)
    if not url:
        ap.error("需要 --url 或 --file")

    while True:
        r = check(url)
        if args.json:
            print(json.dumps(r, ensure_ascii=False))
        else:
            flag = "OK " if r["ok"] else "BAD"
            print(f"[{flag}] {r['status']} {r['bytes']:>8}B {r['ms']:>6}ms "
                  f"ct={r['content_type'][:32]:32} fmt={r['format']} nodes={r['nodes']}")
        if not args.watch:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
