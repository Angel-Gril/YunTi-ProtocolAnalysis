<div align="center">

# Yunti-ProtocolAnalysis

**一云梯 / apex_client 协议测绘与订阅提取**

面板双栈（自定义 `action` API + xboard 兼容层） · SNI 子域绕行 · 订阅令牌单次生命周期 · APXS v2 信封线索 · 76 节点清单

</div>

---

> 仅用于**授权范围内的安全研究**与互通性研究。详见 [NOTICE-LEGAL.md](NOTICE-LEGAL.md)。

## 📖 简介

本项目回答一个和 [FlyBird-ProtocolAnalysis](https://github.com/Angel-Gril/FlyBird-ProtocolAnalysis) 同构的问题：

> 当一个订阅面板同时存在「网页登录态」「单次订阅令牌」「客户端设备证明头」三层门禁时，
> 自动化提取的边界到底在哪一层？

目标站点 `1yunti.com`（品牌：一云梯）在前端表现为一个普通 Bootstrap 面板，
实测拆开后是**三套并存的接口层**：

| 层 | 路径 | 真实状态 |
|---|---|---|
| 自定义业务层 | `/api/?action=login\|refreshcache\|resetSecuritynew\|gettipsbody…` | ✅ 全部可用，是网页真正调用的那一层 |
| xboard 兼容层 | `/api/v1/guest/*`、`/api/v1/user/*`、`/api/v1/client/subscribe` | ⚠️ 部分可用；用户态路由一律 403；订阅路由被替换成落地页 |
| 独立订阅域 | `1ytapi02.1ytsub.com/api/v1/client/subscribe?token=` | ❌ 观测期内源站宕机（CF 520/521） |

同时，官方客户端是一个 **Flutter + Go(mihomo 内核)** 的双层结构，
包名 `apex_client`，与 FlyBird 属于**同一套 Apex 客户端家族**：
远程配置文件名 `1yt_apexv2.json`、UA 前缀 `ua.net.1ytclient.app.apex`、
信封标记 `APXS` / `apex-sub-v2` / `apex-sub-sign`，
并额外引入了一整套 `X-Client-*` **设备证明头**（23 个，含 3 个传感器探针）。

## ✨ 本项目做了什么

| 能力 | 状态 | 说明 |
|---|---|---|
| 🌐 **穿透污染与 SNI 封锁** | ✅ | 公共 DNS 被投毒到 `93.46.8.90`；`*.1yunti.com` 通配子域 SNI 不被拦截，可直连 CF 边缘 |
| 🚪 **反代头门禁还原** | ✅ | 缺 `X-Forwarded-Proto: https` 会进入 301 自环；80 端口还有 JS 种 Cookie 挑战 |
| 🔑 **登录与会话测绘** | ✅ | `GET /api/?action=login` → JWT 写入 `auth` Cookie；JWT 内含 `id + session`，每次登录轮换 |
| 🎫 **订阅令牌生命周期** | ✅ | `T_` + 32 位 base62；面板明示「仅可使用一次」，`resetSecuritynew` 可轮换 |
| 🧭 **节点清单** | ✅ | `action=showserverlist` 泄露 76 个节点 / 10 个地区 / 全部 Online |
| 🧩 **客户端静态分析** | ✅ | 三平台拆包（APK / Linux / OpenWrt）；远程配置源 5 个；XOR+Base64；`X-Client-*` 全表 |
| 📘 **厂商白皮书** | ✅ | OpenWrt 包里带 16 KB `SECURE-OPENWRT.md`，把协议与威胁模型写明了 |
| 🧾 **客户端协议规格** | ✅ | 端点表 / 三种订阅形态 / 13 条错误语义 / 域名池逻辑，见 [docs/11](docs/11-client-protocol-spec.md) |
| ⏱ **源站看门狗** | ✅ | `watch_sub.py` 轮询订阅，恢复即自动解密并落成 YAML |
| 🔐 **APXS v2 信封** | 🟡 | 算法定死为 **Ed25519 + AES-256-GCM**；**3 个内置密钥常量已提取**，缺真信封定角色 |
| 📦 **节点落地 YAML** | ❌ | 卡在订阅源站 520/521，见 [reports/02](reports/02-origin-520-521.md) |

## 🧩 协议速览

### 1. 网页登录（自定义层）

```http
GET /api/?action=login&email=<EMAIL>&password=<PASSWORD> HTTP/1.1
Host: w12.1ytweb02.cc
X-Forwarded-Proto: https
```

```json
{"data":"eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJpZCI6MTk0MDQsInNlc3Npb24iOiIwOTMyNTZlZS4uLiJ9.<sig>"}
```

响应同时 `Set-Cookie: auth=<同一 JWT>; Max-Age=2592000`。
之后所有页面请求只认这个 Cookie；**`/api/v1/user/*` 不认它**（403）。

### 2. 订阅令牌（单次使用）

```http
GET /api?action=refreshcache            → 用户记录（不含订阅内容）
GET /api?action=resetSecuritynew        → {"code":1,"data":null,"message":"ok"}   # 轮换令牌
GET /dashboard                          → 页面内联 subinfo.subscribe_url
```

```json
{"subscribe_url":"https://1ytapi02.1ytsub.com/api/v1/client/subscribe?token=T_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}
```

面板把订阅链接做成 **一次性凭证**：首次拉取后置 `is_sub_link_used=1`，
需点「重置订阅」才会生成新 `T_` 令牌。这是**反分享**设计，不是加密。

### 3. 客户端身份（Apex 家族）

```text
User-Agent: ua.net.1ytclient.app.apex/<version>
X-Client-Platform / -Brand / -Model / -OS-Version / -Android-ID / -IMEI
X-Client-Root-Status / -Jailbreak-Status / -Emulator-Name / -Serial-Number
X-Client-Security-Evidence / -Environment-Evidence / -Security-Confidence
X-Client-Env-Collector-Version / -Env-Detector-Version / -Security-Detector-Version / -Security-Probe-Status
```

远程配置（域名池）来自 5 个 CDN 端点，文件统一为 `/apos/1yt_apexv2.json`：

```text
https://apisa-ax.cnossfile.com/apos/1yt_apexv2.json
https://tcdn-ax.getxlx.com/saos/apos/1yt_apexv2.json
https://cdno01-ax.llguanglisf.com/apos/1yt_apexv2.json
https://ocdn01-ax.llguangli25o.com:59991/apos/1yt_apexv2.json
https://18.136.251.9/apos/1yt_apexv2.json
```

> `llguanglisf.com` 与 FlyBird 报告中的 `axbtapp-*.llguanglisf.com` 同源，可判定为同一上游供应商。

## 🚀 快速开始

```bash
python3 -m pip install -r requirements.txt   # 仅 dnspython 可选；核心零依赖

# 1) 可网达性自检（DNS 污染 / SNI 封锁 / 面板存活）
python3 tools/probe_reachability.py --domain 1yunti.com

# 2) 一键跑完全链路：登录 → 用户信息 → 节点清单 → 订阅
python3 src/panel.py --email <EMAIL> --password <PASSWORD> --dump out/

# 3) 只用现有 Cookie（避免二次登录把 session 顶掉）
python3 src/panel.py --cookie out/cookie.txt --dump out/

# 4) 若已拿到 APXS 信封
python3 src/apxs_decrypt.py --in sub.apxs --out sub.yaml

# 5) 源站恢复后一条命令搞定（轮询 → 嗅探 → 解密 → YAML）
python3 src/watch_sub.py --url-file out/subscribe.txt --out out --interval 300
```

产物目录：

```
out/
├── cookie.txt         # auth JWT（600，勿提交）
├── user.json          # 账号 / 套餐 / 流量 / 到期
├── servers.json       # 76 节点状态清单
├── subscribe.txt      # 订阅 URL（单次令牌）
└── sub.yaml           # 成功时才有
```

## 🧭 四条提取路线

| 路线 | 原理 | 依赖 | 状态 |
|---|---|---|---|
| **A. 网页会话** | 复用 `auth` Cookie 调 `action` API，读控制台内联 `subinfo` | 仅 python3 | ✅ 已验证 |
| **B. 订阅直取** | 用 `T_` 令牌打订阅域，拿 base64/APXS | 需源站存活 | ❌ 520/521 |
| **C. 客户端复现** | 逆向 `apex_client`，复刻 UA + `X-Client-*` + 信封解密 | APK/Linux/OpenWrt 包 | 🟡 头表+密钥候选已还原，缺站点包证书 |
| **D. 远程配置** | 拉 `1yt_apexv2.json` 得域名池，绕过单域名封锁 | 需 OSS 凭证/证书 | ❌ 404 |

四条路线的判据、失败记录与下一步见 [docs/08-extraction-routes.md](docs/08-extraction-routes.md)。

## 📊 关键发现

| # | 发现 |
|---|---|
| 1 | `1yunti.com` 在公共 DNS 上被投毒到 `93.46.8.90`，本地解析被随机化到境外住宅 IP |
| 2 | GFW 的 TLS 拦截是**精确域名匹配**：`www.1yunti.com` 被 RST，`zzz.1yunti.com`（同一张 `*.1yunti.com` 证书）直接握手成功 —— 通配子域即旁路 |
| 3 | 面板真实入口不是主域，而是 `w12.1ytweb02.cc`；`/api/v1/guest/comm/config` 的 `app_url` 字段主动泄露了 `web01.1yunti.com`，再 301 到真实域 |
| 4 | 面板反代**强制要求 `X-Forwarded-Proto: https`**，缺了就 301 到自身形成死循环；80 端口另有 JS 挑战 Cookie `human_verify=passed_token_2026` |
| 5 | 存在**两套互不兼容的鉴权**：网页 Cookie `auth` 只对 `/api?action=` 生效，`/api/v1/user/*` 一律 403 |
| 6 | 订阅令牌是 `T_` + 32 位 base62，且面板前端明写「**仅可使用一次**」，属反分享而非加密 |
| 7 | `/api/v1/client/subscribe` 在面板域被替换成**引流落地页**（指向 `1ytnody.1yunti.cc`），真实订阅只在独立域 |
| 8 | 独立订阅域 `1ytapi02.1ytsub.com` 在观测期内 **origin 全挂**：443/80/2053/2083/2087/2096 一律 520/521 |
| 9 | 官方客户端是 `apex_client`（Flutter + Go/mihomo），与 FlyBird 同一家族：`APXS`、`apex-sub-v2`、`ua.net.*.client.app.apex` |
| 10 | 客户端新增 **23 个 `X-Client-*` 设备证明头**（含加速度/陀螺仪/磁力计探针），把「设备可信度」带进了订阅分发链路 |
| 11 | 远程配置 `1yt_apexv2.json` 五个源全部 404 —— 与 FlyBird 的「配置 CDN 要专用证书」现象一致，怀疑同为 mTLS/凭证门禁 |
| 12 | 节点面：**76 个节点 / 10 个地区**（港 20、台 10、新 10、日 10、美 10、马 5、英 5、泰 2、菲 2、土 2），全部 Online |
| 13 | 三平台客户端同为 **7.3.1 / 2026-11-13**，包标识 `com.yytapp.clients.apex`，与 FlyBird 的 `apex` 同一命名空间 |
| 14 | 在 `libapp.so` 挖出 **3 个内置 32 字节常量**（Android/Linux 完全一致），与该族已知的「AES / 订阅签名公钥 / 配置签名公钥」三元组吻合 |
| 15 | 厂商 OpenWrt 白皮书确证：**APXS v2 = Ed25519 验签 → AES-256-GCM**；签名前缀有 `apex-sub-sign-v2` 与 `apex-sub-sign-c1` 两种 |
| 16 | 客户端真实接口是 `/api/v1/user/getSubscribe`（不是 `user/subscribe`），另有 `/v2/feed/download?ticket=&mode=secure` 备用线 |
| 17 | 客户端设计为「OSS 配置决定域名与路径，失败不重试、每次换新令牌」—— 这解释了为什么 520 会稳定复现而不会自动切换 |
| 18 | 客户端还有**第三种订阅形态**：`?flag=apex` + 服务端 `Apex.php` 插件做 **XOR 加密**，密钥须与打包机器人的 `XOR_KEY` 逐字节一致 |
| 19 | 面板 `/Apex.php` 未部署（404 / `Api Error!`），客户端会降级到 APXS —— 所以线上走的是信封而不是 XOR |
| 20 | SDK 结构已还原：`boardsdk` + `panels/xboard` + `adapters/v2board`，解释了「网页一套接口、客户端另一套」的根源 |

## 🗂 目录结构

```
.
├── docs/
│   ├── 01-overview.md              研究目标、方法论、判据
│   ├── 02-panel-stack.md           面板双栈与路由矩阵
│   ├── 03-network-access.md        污染 / SNI 封锁 / 反代头 / 挑战 Cookie
│   ├── 04-auth-and-session.md      登录、JWT 结构、单 session 语义
│   ├── 05-subscription-lifecycle.md 令牌单次使用与重置
│   ├── 06-client-analysis.md       APK 拆解、远程配置、X-Client 头表
│   ├── 07-apexs-envelope.md        APXS v2 结构、厂商文档、3 个密钥候选
│   ├── 08-extraction-routes.md     四条路线与退出判据
│   ├── 09-hardening-cwe602.md      厂商侧加固建议（CWE-602 / 307 / 798）
│   ├── 10-openwrt-package.md       路由器包解剖 + 白皮书要点
│   └── 11-client-protocol-spec.md  客户端协议规格（端点/形态/错误语义）
├── reports/                        过程记录（含失败与事故）
├── src/
│   ├── ynk.py                      网络底座：DoH + SNI 直连 + 分块解码
│   ├── panel.py                    面板客户端 / CLI
│   ├── apex_protocol.py            APXS v2 容器解析与常量
│   ├── apxs_decrypt.py             信封解密 CLI
│   ├── extract_nodes.py            节点抽取与渲染
│   ├── health_check.py             订阅健康检查
│   └── watch_sub.py                源站看门狗：恢复即自动出 YAML
├── tools/
│   ├── probe_reachability.py       可达性与封锁判定
│   ├── sni_bypass.py               SNI 子域绕行验证
│   ├── apk_recon.py                APK 常量与端点提取
│   └── sub_probe.py                订阅端点状态矩阵
├── samples/                        脱敏样例
└── tests/                          离线单测
```

## ❓ 常见问题

<details>
<summary><b>为什么不用浏览器自动化？</b></summary>

试过。站点对无头浏览器有三重拦：Cloudflare 托管挑战、80 端口的 JS 种 Cookie、
以及登录后 session 与 JWT 严格绑定（任何一次重复登录都会把上一个顶掉）。
纯 HTTP 复现反而更稳：只要贴着浏览器发同样的头，服务端无法区分。
</details>

<details>
<summary><b>订阅一直 520，是不是被封了？</b></summary>

不是。520/521 是**源站侧**错误：CF 连上了源站但拿不到合法响应。
判据是「同一时刻面板域 200、订阅域 520，且换端口仍是 521」——
域名被墙会表现为 TCP 不通或 TLS RST，不会稳定返回 CF 错误页。
详见 [reports/02](reports/02-origin-520-521.md)。
</details>

<details>
<summary><b>能不能直接改客户端二进制？</b></summary>

不建议。`libapp.so` 是 Dart AOT 快照，改常量要重排 snapshot；
而提取只需要「让官方客户端自己解密」或「复刻协议」，成本低得多。
</details>

<details>
<summary><b>为什么不把令牌写进仓库？</b></summary>

订阅令牌等同于节点凭据。仓库内所有令牌、UUID、Cookie、邮箱均已脱敏为占位符，
工具从环境变量或 `--dump` 目录读取，不落版本库。
</details>

## 📄 许可

MIT · 使用前请阅读 [NOTICE-LEGAL.md](NOTICE-LEGAL.md)

---

<div align="center">
  <sub>Built for authorized security research · 仅用于授权范围内的安全研究</sub>
</div>
