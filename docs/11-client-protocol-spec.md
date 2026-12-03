# 11 · 客户端协议规格（从 AOT 快照与内核符号还原）

> 来源：`libapp.so` 字符串池、`ApexCore` 符号表、OpenWrt 包内厂商白皮书。
> 标注：**[实测]** 已在网络上验证 · **[静态]** 仅从二进制提取 · **[推断]** 合理推测。

## 1. SDK 结构

客户端不是「一个面板客户端」，而是**一套 SDK + 多面板适配**：

```text
package:boardsdk/src/
├── panels/xboard/
│   ├── apis/xboard_login_api.dart
│   ├── apis/xboard_plan_api.dart
│   ├── models/xboard_plan_models.dart
│   ├── models/xboard_order_models.dart
│   ├── models/xboard_payment_models.dart
│   ├── models/xboard_send_email_code_models.g.dart
│   └── ...
└── adapters/v2board/v2board_user_adapter.dart
```

| 组件 | 作用 |
|---|---|
| `boardsdk` | 面板抽象层（登录 / 套餐 / 订单 / 支付 / 工单） |
| `panels/xboard` | XBoard 面板实现（当前站点用的就是这条） |
| `adapters/v2board` | v2board 兼容适配器（老面板） |
| `V2BoardSubscriptionAdapter` | 订阅响应适配（v2board 家族） |

> 这条结构解释了为什么网页端和客户端会走**两套完全不同的接口**：
> 网页是运营方二次开发的 `action` API，客户端走的是 SDK 的标准面板协议。

## 2. 端点表

| 用途 | 路径 | 证据 |
|---|---|---|
| 登录 | `POST /api/v1/passport/auth/login` | [实测] 返回 `{token, auth_data}` |
| 用户信息 | `GET /api/v1/user/info` | [实测] 403（凭证类型不匹配） |
| **取订阅信息** | `GET /api/v1/user/getSubscribe` | [静态] 内核路径表；[实测] 被 nginx 改写为落地页 |
| 拉订阅载荷 | `GET /api/v1/client/subscribe?token=` | [实测] 落地页 / 520 |
| 备用订阅线 | `GET /v2/feed/download?ticket=&mode=secure` | [静态] 厂商白皮书 |
| 上传 | `POST /api/v1/upload` | [静态] 内核 |
| OSS 配置 | `GET <oss>/apos/<brand>_apexv2.json?t=<ms>` | [静态] Dart 常量 ×5 |

## 3. 订阅响应的三种形态

客户端**按顺序**尝试，前一个失败才降级：

```text
① flag=apex（XOR 加密，需服务端部署 Apex.php）
        │ 失败：Apex.php 未部署 / 密钥不匹配 / 面板异常
        ▼
② APXS v2 信封（Ed25519 验签 → AES-256-GCM）
        │ 失败：签名不过 / tag 不过 / 超长 / 过短
        ▼
③ 明文（Clash YAML 或 base64 URI 列表）
```

### 3.1 `flag=apex` 形态（本次新发现）

客户端会带 `?flag=apex` 请求，服务端由 **`Apex.php` 面板插件**生成 XOR 加密的配置。
客户端的错误文案把机制写得非常清楚：

```text
Subscription decryption failed (key mismatch).
Ask the provider to verify that $encryptKey in Apex.php exactly matches
the client XOR_KEY (case-sensitive, no extra spaces).

Subscription format error: the server did not return a valid config.
Possible causes:
  1. Apex.php is not deployed on the server but the client used ?flag=apex.
  2. $encryptKey in Apex.php does not match the packing bot's XOR_KEY.
  3. Temporary panel failure.
```

| 要素 | 含义 |
|---|---|
| `flag=apex` | 客户端主动声明的格式（全快照里**只有这一个** flag 值） |
| `Apex.php` | 服务端插件，负责生成 XOR 加密的订阅 |
| `$encryptKey` | 插件侧密钥 |
| `XOR_KEY` | 打包机器人（packing bot）内置的同一把密钥 |
| 约束 | **大小写敏感、不能有空格** —— 这是最常见的部署事故 |

[实测] 本站面板 `/Apex.php`、`/apex.php`、`/api/Apex.php` 均 404/10B `Api Error!`
→ 该插件未部署，客户端会降级到 APXS。

### 3.2 APXS v2 形态

```
[0:4]   "APXS"
[4]     version = 0x02
[5:9]   BE u32 aesKeyID
[9:13]  BE u32 signKeyID
[13:25] 12 B nonce
[25:]   密文
尾部    16 B GCM tag + 64 B Ed25519 签名
```

厂商白皮书原文：

> **Ed25519 verification precedes AES-256-GCM authentication/decryption.**
> Reject old XOR/plaintext feeds, wrong IDs, modified signatures/tags, oversized data.

签名前缀有两种：`apex-sub-sign-v2` 与 `apex-sub-sign-c1`。

### 3.3 明文形态

`V2BoardSubscriptionAdapter` 负责：Clash YAML 直接吃，base64 则先解码成 URI 列表。

## 4. 错误语义（从快照提取，可直接用于排障）

| 文案 | 触发条件 | 指向 |
|---|---|---|
| `Subscription URL is empty` | 面板返回空 subscribe_url | 账号未开通/套餐过期 |
| `Subscription response too short (` | 响应体过短 | 被拦截或落地页 |
| `Subscription exceeds size limit` | 超过上限 | 节点过多/异常膨胀 |
| `APXS v2 encrypted subscription required` | 期望信封但拿到明文 | 服务端降级了格式 |
| `Subscription signature rejected` | Ed25519 验签失败 | 公钥不对 / 前缀不对 / 被改 |
| `Configuration signature invalid` | OSS 配置签名失败 | k3 不对 / 文件被改 |
| `Provided key doesn't match signature` | 密钥与签名不匹配 | 同上 |
| `Validating configuration format` | 进入配置校验阶段 | 正常流程 |
| `Remote config sources cannot be empty` | 未配置 OSS 源 | 打包配置错误 |
| `No update server URLs configured` | OSS 里没有可用域名 | 配置缺失 |
| `OSS cache key unavailable` | 无法派生缓存密钥 | 打包材料缺失 |
| `Loading cached configuration...` | 回落到本地缓存 | 网络失败 |
| `Subscription passed to TLS upgrade is paused` | TLS 升级期间暂停 | 传输层状态 |

> 这张表的价值：**线上排障时，用户截图里的一句话就能定位到具体环节。**

## 5. 请求头装配

```text
User-Agent: ua.net.1ytclient.app.apex/<version>

# 基础
X-Client-Platform      android|ios|windows|macos|linux
X-Client-Brand         厂商
X-Client-Model         机型
X-Client-OS-Name        系统名
X-Client-OS-Version     系统版本

# 设备标识
X-Client-Android-ID
X-Client-IMEI
X-Client-Serial-Number

# 环境判定
X-Client-Root-Status
X-Client-Jailbreak-Status
X-Client-Emulator-Name
X-Client-Environment
X-Client-Environment-Confidence
X-Client-Environment-Evidence
X-Client-Env-Collector-Version
X-Client-Env-Detector-Version

# 安全判定
X-Client-Security-Confidence
X-Client-Security-Evidence
X-Client-Security-Detector-Version
X-Client-Security-Probe-Status

# 传感器（最难伪造的一类）
X-Client-Sensor-Accelerometer
X-Client-Sensor-Gyroscope
X-Client-Sensor-Magnetometer
```

厂商白皮书补充：

> **Device headers are only sent on subscription downloads.**
> OpenWrt environment is unknown; architecture/model/board/firmware/kernel are
> evidence, **not attestation**.

→ 即：设备头是**旁证**，不是**证明**。服务端不会仅凭这些头放行。

## 6. 域名池（URL Pool）

```text
package:apex_client/account/features/subscription/url_pool/subscribe_url_pool.dart
SubscribeUrlPool
```

运行逻辑 [推断，依据厂商文档]：

```text
subscribe_url（面板下发，可能已失效）
      │
      ▼
按 OSS 配置里的 domains / subscribe_domain 替换 host
      │
      ▼
逐个探测，第一个可用的发起真实请求
      │
      ▼
失败不重试：下一次刷新换新 token + 换备用域
```

白皮书原文：

> `domains` selects API endpoints. `subscribe_domain` independently overrides the
> feed domain, whether path mapping is enabled or not.
> If a configured feed domain fails, the NEXT user refresh gets a **NEW token**
> and uses a backup.

## 7. OSS 配置（域名与路径的唯一来源）

```http
GET https://<oss>/apos/1yt_apexv2.json?t=<Unix 毫秒>
Cache-Control: no-cache
```

| 字段 | 作用 |
|---|---|
| `domains` | API 端点列表 |
| `oss_urls` | 下一次刷新优先尝试的 OSS 地址 |
| `subscribe_domain` | 独立覆盖订阅域 |
| `features.*` | 功能开关（如 `diagnostic_logging_enabled`） |
| `signature` | **Ed25519 签名，强制校验** |

包装方式：**签名 JSON** 或 **Base64/XOR 包装**（两者都保留，兼容老客户端）。

失败语义：

> Only network errors, timeouts, 5xx and 429 are retried.
> A source that returned another status, an empty or unverifiable file,
> or an unusable configuration is **skipped for the rest of that load**.

→ 404 **不重试**：这正是我们五源全 404 后立刻失败的原因。

## 8. 运行时决策树（还原）

```text
启动
 ├─ 读 OSS 缓存（如有）→ 校验签名 → 失败则丢弃
 ├─ 拉 OSS 配置（5 源，带 ?t=）
 │    ├─ 全失败 → 用打包内置地址
 │    └─ 成功 → 拿到 domains / subscribe_domain
 ├─ 登录（api 身份 + UA + 设备头）
 ├─ getSubscribe → subscribe_url（一次性 token）
 ├─ 替换 host（URL Pool）
 ├─ 拉订阅
 │    ├─ flag=apex → XOR 解密 → YAML
 │    ├─ APXS → 验签 → GCM 解密 → YAML
 │    └─ 明文 → 直接解析
 └─ 校验节点数/字段 → 交给内核
```

## 9. 与本项目观测的一致性

| 观测 | 规格解释 |
|---|---|
| 订阅域 520/521 | 源站不可用；客户端同样会失败 |
| OSS 五源 404 | 缺站点包证书；404 不重试，直接跳过 |
| `flag=apex` 返回落地页 | `Apex.php` 未部署，nginx 抢先返回引流页 |
| 令牌每次调用都变 | 面板在「查看订阅」时重新签发（单次语义） |
| `/api/v1/user/*` 全 403 | 网页端与 SDK 端凭证体系不同 |

## 10. 复现脚本

```bash
# 探订阅端点（三种形态一起试）
python3 tools/sub_probe.py --token T_xxx

# 恢复后一条命令出 YAML
python3 src/watch_sub.py --url-file out/subscribe.txt --out out/sub.yaml
```
