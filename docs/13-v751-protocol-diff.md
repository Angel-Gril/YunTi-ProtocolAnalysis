# 13 · 7.5.1 协议变更对照（2026-12-07 构建）

> 对照基线：7.3.1 / build 1794563536 / 2026-11-13
> 本次样本：7.5.1 / 2026-12-07（APK 82,637,882 B，libapp.so 15,139,728 B）

## 0. 一句话

> **密码学层一个字没改，改的是「谁能连上来」和「连上来之后怎么证明自己」。**
>
> 信封仍是 APXS v2、三把密钥、三张证书、同一个 XOR 密钥；
> 变的是入口：面板搬到 CF、**全站强制 mTLS**、老的 `?action=` 分发器被删、
> 登录返回从 JWT 换成不透明 Bearer + 会话级 `sign_key`。

## 1. 没变的（逐字节核对）

| 项 | 结论 |
|---|---|
| APXS 魔数 / 版本 | `APXS` v2，`aesID=1 signID=1` |
| 三个 32B 常量 | **完全相同**（`Asqc…` / `NUHG…` / `WARP…`） |
| mTLS 三张证书 | **SHA256 完全相同**（api / subscription / oss，profile_id=9） |
| OSS XOR 密钥 | **完全相同**（32 字符） |
| UA 模板 | `ua.net.1ytclient.app.apex` |
| OSS 端点 | 同样 6 个（5 个 `1yt_apexv2.json` + 1 个 IPv6） |
| 节点规模 | 76 个，名称/地区/类型（vless）全对得上 |

→ 拿旧版的证书 + 旧密钥去拉新配置，**依然成功**（实测 200，10080 B）。

## 2. 变了的

### 2.1 面板换域 + 上 CF

| | 7.3.1 | 7.5.1 |
|---|---|---|
| 面板域 | `w12.1ytweb02.cc` | **`w13.1ytweb02.cc`** |
| 解析 | 直连阿里云香港 `47.76.175.50` | **Cloudflare** `172.67.200.158 / 104.21.13.148` |
| 入口 | `web01.1yunti.com` | **`web01.1ytapp.cc`**（→ 301 `w13`） |

旧域 `w12` 仍解析，但返回空 body —— 已经是弃用 vhost。

### 2.2 全站强制 mTLS（最关键的一条）

```http
# 不带证书
GET https://w13.1ytweb02.cc/api/v1/guest/comm/config
→ HTTP 443 {"status":"fail","message":"非法请求来源"}

# 带 api 证书
GET https://w13.1ytweb02.cc/api/v1/guest/comm/config
→ HTTP 200 {…}
```

注意状态码是 **443**（非标准），是 WAF 的固定应答。
三张证书（api / oss / subscription）**都能过**这一层 —— 说明校验的是"是否持证"而非用途绑定。

### 2.3 老分发器已删除

```text
GET /api?action=refreshcache   → 404 {"message":"Not Found"}
GET /api?action=login          → 443 非法请求来源
```

网页端不再走 `/api?action=`，全部收敛到 `/v2/*`。

### 2.4 登录返回换了模型

```json
// 7.3.1
{"data":"eyJ0eXAiOiJKV1Qi…"}                       // JWT，Cookie 里存

// 7.5.1
{"data":{
  "auth_data":"Bearer 7Qqj26R3MVTaMgCm2obz9xpudameKwGqVx6y8Wyr",
  "token":"T_wAS9T4mbaqL6WvJv4CQdY9QpJf52fHiY",
  "sign_key":"6877aea8a644248e715f…（64 hex）",
  "is_admin":false
}}
```

| 字段 | 含义 |
|---|---|
| `auth_data` | 已带 `Bearer ` 前缀的**不透明串**（不再是 JWT，无法离线解析） |
| `token` | 订阅用的 access_key（`T_` 前缀） |
| `sign_key` | **会话级请求签名密钥**（32 字节 hex） |

### 2.5 新增签名头与指纹头

二进制里新增：

```text
X-Req-Ts        时间戳
X-Req-Nonce     一次性随机数
X-Req-Sign      签名
```

OSS 配置新增 `client_sign_key`（登录前的签名密钥），服务端错误码新增 `invalid_client_sign`。

客户端指纹头也扩了：

```text
X-Client-Plans-Hash       套餐指纹
X-Client-User-Plan-Hash   当前套餐指纹
X-Client-Skins-Hash       皮肤指纹
X-Client-Skins-Ver        皮肤版本
```

> 实测：`/v2/auth/token`、`/v2/feed/access-token`、`/v2/account/profile`、
> `/v2/nodes/endpoints`、`/v2/products/pricing` **都不强制验签**；
> 怀疑只在下载/支付/设备管理等敏感操作上启用。

### 2.6 OSS 配置从 8956 B 涨到 10080 B

新增字段：

```json
"client_sign_key": "uubiOkGhBb4V1CKCKCq1g7_q8RPY5DXz",
"domains_fallback": ["https://[2406:da18:…]", "https://18.139.137.30"],
"subscribe_domain_fallback": ["https://[2406:da18:…]", "https://18.139.137.30"]
```

`contact.website` 改为 `https://web01.1ytapp.cc`；`update.latest` 全平台 7.5.1。
`subscribe_path` 仍是 52 条，**一条没变**。

### 2.7 订阅链接变占位

```json
"subscribe_url": "https://example.com/api/v1/client/subscribe?token=T_…"
```

面板不再下发给网页的真实域名（和 FlyBird 记录的现象一致）——
真实域名只能从 OSS 的 `subscribe_domain` 拿。

### 2.8 客户端混淆加强

| | 7.3.1 | 7.5.1 |
|---|---|---|
| 函数总数 | 37,564（全带类名/方法名） | 41,212（32,401 是 stub） |
| 可读函数 | `OssConfigSource.fetchConfig`、`_smartDecrypt` | 只剩 `sub_90c304`、`stub_f400c` |
| 字符串池 | 51,410 | 58,391 |

→ 上一版靠 aotopsy 的"函数名 → 字符串"映射一下就能定位；
这一版必须靠字符串常量反查，或直接上 IDA/Frida。

## 3. 端口：本次无法确认

节点端口只存在于**订阅载荷**里，而载荷下载被卡住（见 [reports/08](../reports/08-v751-retest.md)）：

```text
GET https://1ytaxsub.web.ak005.com/v2/feed/download?access_key=T_…
→ TimeoutError（TCP 层就不通）
```

7 个 A 记录 IP（103.236.69.113/165/177/191/208、103.236.73.10、123.129.230.141、103.239.186.102）
在 443/80 全部超时；而第三方多地探测显示 `103.236.69.191:443` 在西班牙/日本/摩尔多瓦**均正常**
（138–310 ms）。

→ **不是服务端挂了，是本机出口 IP 被对方边缘拉黑**（或该网段对本机不可达）。

## 4. 新的提取方式（一步没多）

```bash
# ① 取新材料（一次）
python3 tools/extract_embedded.py --lib out/v2/libapp.so \
        --out out/v2/certs --payload out/v2/oss_raw.bin --key-out out/v2/xor_key.txt

# ② 全链路（面板域可直接当 API 用）
python3 src/fetch_all.py --email <EMAIL> --password <PASSWORD> \
        --out out/v2 --api-host w13.1ytweb02.cc
```

流程本身没变，唯一新增是 **「所有请求都要带 mTLS 证书」** —— `src/mtls.py` 已经覆盖。

## 5. 结论

| 问题 | 答案 |
|---|---|
| 协议变了吗？ | **密码学没变，鉴权变了**：JWT→Bearer、+sign_key、+X-Req-*、全站 mTLS |
| 端口变了吗？ | **未知**（载荷拿不到）；节点数/名称/类型未变 |
| 提取方式变了吗？ | 流程不变，只多了"请求必须带证书"这一层 |
| 还能用旧材料吗？ | 证书与密钥**仍然有效**（实测 OSS 200） |
