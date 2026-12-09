# 报告 08 · 7.5.1 复测记录（含一处 IP 拉黑判定）

> 时间：2026-12-09 · 目标：确认 12-07 发布的新客户端有没有改协议、改端口、改提取方式。

## 1. 起点：面板"打不开了"

用 6 天前的 Cookie 打 `w12.1ytweb02.cc`：

```text
/dashboard        → 200，0 字节
/login            → 200，0 字节
/api?action=login → 443 {"message":"非法请求来源"}
/api?action=refreshcache → 404 {"message":"Not Found"}
```

三种不同的失败形态，说明不是"墙"也不是"挂"，而是**面板本身换了**。

## 2. 顺着 301 找到新家

```text
web01.1yunti.com  → 301 → w13.1ytweb02.cc
web01.1ytapp.cc   → 301 → w13.1ytweb02.cc
1ytapp.cc         → 301 → w13.1ytweb02.cc
```

`1ytapp.cc` 这个域名是从**新版 OSS 配置**的 `contact.website` 里拿到的 —— 
先有配置，后有域名，顺序反了也没关系，两条路都能到。

新域解析到 **Cloudflare**（`172.67.200.158 / 104.21.13.148`），旧域是直连阿里云 IP。

## 3. "非法请求来源"是什么

试了 7 种请求头组合（Referer / Origin / X-Requested-With / 客户端 UA / 全带）：

```text
plain          -> 443 非法请求来源
referer        -> 443 非法请求来源
origin         -> 443 非法请求来源
xrw            -> 443 非法请求来源
client_ua      -> 443 非法请求来源
client_ua_ref  -> 443 非法请求来源
all            -> 443 非法请求来源
```

**结论：不是头的问题。**

换成带 mTLS 证书再打：

```text
[api         ] 200  {"data":{"app_description":"全专线机场…"}}
[oss         ] 200
[subscription] 200
```

→ **全站强制 mTLS**。而没带证书时，连 `/` 都返回 0 字节（静默拦截）。

这是本轮最重要的一条：**面板不再是"公网可访问 + 登录鉴权"，而是"持证才能说话"。**

## 4. 登录模型换了

```json
{"data":{
  "auth_data":"Bearer 7Qqj26R3MVTaMgCm2obz9xpudameKwGqVx6y8Wyr",
  "sign_key":"6877aea8a644248e715f…",
  "token":"T_wAS9T4mbaqL6WvJv4CQdY9QpJf52fHiY"
}}
```

三条变化：

1. `auth_data` 不再是 JWT（旧版可以 base64 解出 `{id, session}`），现在是**不透明串**，且自带 `Bearer ` 前缀；
2. 多了 `sign_key`（64 hex）—— 会话级签名密钥；
3. 二进制里多了 `X-Req-Ts` / `X-Req-Nonce` / `X-Req-Sign` 三个头，以及 `invalid_client_sign` 错误码。

实测这几个接口**不强制验签**：

```text
/v2/feed/access-token   200
/v2/account/profile     200
/v2/nodes/endpoints     200
/v2/products/pricing    200
```

所以签名层目前是"备而不用"，或者只用在下载/支付/设备管理上（拿不到载荷，没法验证）。

## 5. 客户端拆包：混淆加强了

```text
7.3.1: 37,564 函数，全部带类名方法名（OssConfigSource.fetchConfig、_smartDecrypt…）
7.5.1: 41,212 函数，其中 32,401 是 stub，真实函数只剩 sub_XXXX
```

aotopsy 的"函数名 → 字符串"映射基本失效，只能靠字符串常量反查。
好在**字符串没混淆**：

```text
X-Req-Ts / X-Req-Nonce / X-Req-Sign
X-Client-Plans-Hash / X-Client-User-Plan-Hash / X-Client-Skins-Hash / X-Client-Skins-Ver
client_sign_key / invalid_client_sign
```

## 6. 密码学层：一个字没改

| 项 | 结果 |
|---|---|
| 三个 32B 常量 | 与 7.3.1 **完全相同** |
| 三张 mTLS 证书 | SHA256 **完全相同** |
| OSS XOR 密钥 | **完全相同** |
| APXS 信封 | 仍是 v2，`APXS` 魔数、`aesID=1` |

拿**旧证书 + 旧密钥**去拉新 OSS 配置 → **200，10080 字节**，解密成功。

## 7. 卡点：订阅 CDN 把本机 IP 拉黑了

```text
GET https://1ytaxsub.web.ak005.com/v2/feed/download?access_key=T_…
→ TimeoutError（TCP 都连不上）
```

把所有 A 记录都试了一遍（3 个 DoH 汇总）：

```text
103.236.69.113 / .165 / .177 / .191 / .208
103.236.73.10
103.239.186.102
123.129.230.141
→ 443 和 80 全部超时
```

**但主机是活的。** 用 check-host.net 从三个节点探测 `103.236.69.191:443`：

```text
es2 西班牙   0.310 s   ✅
jp1 日本     0.138 s   ✅
md1 摩尔多瓦 0.215 s   ✅
vn1 越南     —         ✗
```

同网段对照：`103.236.69.1:443` 从本机**能连**，说明路由没问题；
只有他们的业务 IP 对本机超时。

→ 判定：**本机出口 IP 被对方边缘 ACL 拉黑**（6 天前那轮高频请求的副作用），
不是服务端宕机，也不是墙。

## 8. 结论

| 问题 | 答案 |
|---|---|
| 协议变了吗 | 密码学没变；鉴权层重构（Bearer + sign_key + X-Req-* + 全站 mTLS） |
| 端口变了吗 | **无法确认** —— 端口只在订阅载荷里，而载荷被 IP 拉黑挡住 |
| 提取方式变了吗 | 流程不变，多一步"请求必须带证书"；`src/mtls.py` 已覆盖 |
| 旧材料还能用吗 | 能，证书与密钥仍有效 |

## 9. 下一步

1. **换出口 IP 再试**（手机热点 / 另一条宽带），最直接；
2. 或者等 ACL 过期（这类封禁通常 24h–7d）；
3. 恢复后用现成命令即可，无需改代码：

```bash
python3 src/fetch_all.py --email <EMAIL> --password <PASSWORD> --out out/v2
```

4. 若想确认端口范围，只需拿到一次载荷：

```bash
python3 src/extract_nodes.py --in out/v2/sub.apxs --sniff
```
