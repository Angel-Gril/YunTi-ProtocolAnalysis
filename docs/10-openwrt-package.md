# 10 · OpenWrt 包解剖（信息量最大的一份）

> 这是本次分析里**性价比最高的样本**：一个路由器包，把整套架构、协议、
> 安全边界都写在了文档里，还附带了不带 Flutter 的原生内核。

## 1. 包的身份

```text
yytapp-openwrt-speed-24.10-7.3.1-1794563536-arm64.ipk   (31 MB)
yytapp-openwrt-speed-24.10-7.3.1-1794563536.ipk         (33 MB, x86_64)
yytapp-openwrt-speed-25.12-*.apk                        (新格式)

包名    : apex-ua-net-1ytc-d67e46e6eb3e
服务名  : apex_ua_net_1ytc_d67e46e6eb3e
品牌名  : 一云梯-极速版
构建时间: 2026-11-13
```

命名规则 `apex-<ua>-<net>-<tenant>-<hash>` 说明这是**多租户 ODM 产物**：
`apex` 是产品线，`1ytc` 是租户标识，末尾 hash 是品牌指纹。

## 2. 包内结构

```text
etc/config/apex_ua_net_1ytc_d67e46e6eb3e           UCI 配置（端口等）
etc/init.d/apex_ua_net_1ytc_d67e46e6eb3e           procd 服务
etc/uci-defaults/98-ports-…                       端口默认值
etc/uci-defaults/99-apex-…                        初始化
usr/bin/apex_ua_net_1ytc_d67e46e6eb3e              58 MB  核心（Go）
usr/lib/lua/luci/controller/…                      LuCI 控制器
usr/lib/lua/luci/model/cbi/…/config.lua            配置页
usr/lib/lua/luci/view/…/status.htm                 状态页
usr/share/apex-ua-net-…/brand.json                 品牌元数据
usr/share/apex-ua-net-…/geodata/*                  规则库（ASN/GeoIP/GeoSite）
usr/share/doc/…/README.md                          中文说明（15 KB）
usr/share/doc/…/SECURE-OPENWRT.md                  **安全设计白皮书（16 KB）**
www/luci-static/…/dashboard.js                     仪表盘
```

## 3. UCI 默认配置

```uci
config apex_ua_net_1ytc_d67e46e6eb3e 'config'
    option api_port      '29084'    # 本地控制 API
    option mixed_port    '29080'    # 混合代理端口
    option redir_port    '29081'    # 透明代理重定向
    option tproxy_port   '29082'    # TPROXY
    option dns_port      '29083'    # DNS
    option dns_mode      'fake-ip'
    option allow_lan     '1'
    option transparent_proxy '1'
    option dns_hijack    '1'
```

**没有**任何账号、密码、订阅地址、证书字段 —— 白皮书解释了原因：
`Upgrading preserves network preferences, deletes legacy account/password/controller-secret UCI fields`。
所有凭据都是 **RAM-only**，重启即失。

## 4. 白皮书里的关键论断（原文摘录）

### 4.1 三条身份线

> API, subscription, OSS identities come from their separate Bot bundles.
> DoH uses the existing CA-based independent identity patch, including H1/H2/H3.
> **Client builds never contain CA private keys or Ed25519 signing private keys.**

→ 客户端内置的只有**公钥**；mTLS 私钥按「站点包」单独下发。
这解释了为什么我们下载的通用包里 `assets/cer/` 是空的。

### 4.2 订阅链路

> Login fetches signed OSS, authenticates and fetches account information;
> it does **not** issue a subscription token or download nodes.
> **Signed OSS controls routing.**
> `domains` selects API endpoints. `subscribe_domain` independently overrides the feed domain.
> The subscription mapping key is `/api/v1/client/subscribe?token=`.
> Subscription-only mappings may have one empty query parameter such as
> `/v2/feed/download?ticket=&mode=secure`; fill it with the latest token.

→ 一次完整刷新是 **3 次网络请求**：

```text
① GET <oss>/apos/<brand>_apexv2.json?t=<ms>     ← 域名与路径映射（签名）
② POST/GET <api>/api/v1/passport/auth/login     ← 拿 token
③ GET <api>/api/v1/user/getSubscribe            ← 拿 subscribe_url（一次性）
④ GET <sub>/api/v1/client/subscribe?token=…     ← 拿载荷（APXS）
```

### 4.3 失败语义

> If a configured feed domain fails, the NEXT user refresh gets a **NEW token**
> and uses a backup.
> No subscription redirect, retry, token reuse, or domain race.

→ **失败不重试**：令牌一次一换。这直接解释了为什么我们的 520 稳定复现
——每次拉取都烧掉一个令牌，且不会自动切换备用域。

### 4.4 内存与落盘

> Account password, auth token, controller secret and nodes are **RAM-only**.
> No subscription plaintext file, plaintext shell argv, bbolt node cache or provider cache writes.
> Runtime directory is root-only tmpfs. `RLIMIT_CORE=0` and `PR_SET_DUMPABLE=0` are mandatory.

→ 这是「防同机 root」的加强版（FlyBird 只做到不落盘）。

## 5. 内核里的符号（确认私有传输）

`ApexCore`（Go 1.25.2）里能抓到的标识符：

```text
apex.leg            apex.cool          legFailed      onControl
SetEndpoints        WritePort          isConnect      drainedAt
raceDelay          telemetry          heartbeat      corker
probeEvery         stallExtra         baseWindow     flapWithin
apexDohMTLS        reassemble         DialStream      adoptSpare
```

对照 FlyBird 的结论「7.3.1 内核换装私有传输 `transport/apex`（376 个符号：
多路复用 + QUIC + 填充整形 + 遥测）」——**完全吻合**。
`corker` / `stallExtra` / `adoptSpare` 是多路复用与抢跑逻辑，
`flapWithin` / `baseWindow` 是抖动抑制，`telemetry` / `heartbeat` 是回传。

## 6. 内核里的 API 路径（客户端真实用到的）

```text
/api/v1/passport/auth/login
/api/v1/user/info
/api/v1/user/getSubscribe      ← 注意：不是 /user/subscribe
/api/v1/client/subscribe
/api/v1/upload
```

> 我们之前探测 `/api/v1/user/subscribe` 得到落地页，是因为**路径写错了**。
> 真实路径是 `getSubscribe`（v2board 的经典命名），这个命名在网页端已经被
> 自定义 `action` 层取代，但客户端仍按老协议走。

## 7. 路由器端与 Flutter 端的一致性

| 项 | Flutter（APK/Linux） | OpenWrt | 一致 |
|---|---|---|---|
| 协议 | APXS v2 + Ed25519 + AES-256-GCM | 同 | ✅ |
| 端点 | `/api/v1/*` | 同 | ✅ |
| 设备头 | `X-Client-*` ×23 | 按架构生成（`X-Client-OS-Name` 等） | ✅ 同构 |
| 身份 | `assets/cer/`（空） | 构建时注入 | 差异：路由包可打包证书 |
| 明文落盘 | 无 | 无（tmpfs + RLIMIT_CORE=0） | ✅ |

## 8. 怎么用这份材料

```bash
# 直接从官方包拿文档（不用装路由器）
7z x yytapp-owrt.zip -o.
7z x yytapp-openwrt-speed-*.ipk -oipk        # ar 包
7z x ipk/data.tar.gz -odata
7z x data/data.tar -oroot
cat root/usr/share/doc/*/SECURE-OPENWRT.md
```

这份白皮书的价值在于：**它把厂商自己认为的威胁模型写清楚了**。
读它比逆向三天更省时间。
