# 09 · 厂商侧加固建议（CWE 视角）

> 本篇写给**服务方**。所有条目都基于本项目实测到的现象，不做泛泛而谈。

## 0. 一句话总结

> 这个面板把「防分享」做在了**客户端可见的层**（令牌生命周期、UA、设备指纹、落地页），
> 但真正的秘密（节点凭据）依然是通过一个**无客户端认证的 HTTP GET** 下发的。
> 一旦这个 GET 被打通，前面所有的门禁都只是**提高成本**，不构成**信任边界**（CWE-602）。

---

## 1. CWE-602 · 客户端强制实施服务端安全机制

**现象**

| 位置 | 表现 |
|---|---|
| 订阅令牌「仅可使用一次」 | 状态由前端文案 + `is_sub_link_used` 字段驱动，客户端可忽略 |
| 「导入到 Clash/Surge」按钮 | 只是把 URL 塞进 `clash://` scheme，服务端无二次校验 |
| 设备指纹 `X-Client-*` | 全部是**请求头**，任意 HTTP 客户端都能伪造 |

**为什么是问题**

安全决策点落在一个**可被完全控制的输入**（HTTP 头）上。
攻击者不需要破解任何密码学，只需要"照着头表发一遍"。

**加固**

```text
① 设备证明必须可验证
   现状：X-Client-Security-Confidence: 100  ← 客户端自述
   建议：服务端下发 nonce，客户端用 TEE/Keychain 内的私钥签名
         （Android: KeyStore + StrongBox；iOS: Secure Enclave）
         服务端验签，refuse 任何"自述型"字段

② 订阅请求加时间窗 + 一次性 nonce
   GET /subscribe?token=&ts=&nonce=&sig=
   sig = HMAC(device_key, token|ts|nonce)
   服务端校验 ts 偏移 ≤ 120s，nonce 未使用过（Redis SETNX，TTL 300s）

③ 关键判定放服务端
   "是否首拉" 由服务端在**解密并下发载荷之前**原子置位，
   而不是先下发再置位（当前实现的竞态窗口可以被并发利用）
```

---

## 2. CWE-307 · 未限制过量的认证尝试

**现象**

- `/api/?action=login` 未见验证码、未见速率限制、未见失败计数。
- `/api/v1/passport/auth/login` 同样。
- `comm/config` 明确返回 `"is_recaptcha": 0`。

**加固**

```text
① 账号维度：连续 5 次失败 → 强制图形/滑块验证
② IP 维度：单 IP 10 次/分钟 → 429 + Retry-After
③ 全局维度：同前缀邮箱（如 1151260***@qq.com）失败激增 → 触发告警
④ 记录 login_attempts(user_id, ip, ua, result, ts)，保留 30 天
```

---

## 3. CWE-1004 · 敏感 Cookie 缺少 HttpOnly

**现象**

```http
Set-Cookie: auth=<JWT>; expires=...; Max-Age=2592000; path=/
```

无 `HttpOnly`、无 `Secure`、无 `SameSite`。

**影响**：任意 XSS（面板大量使用 jQuery + 内联脚本）即可窃取 30 天会话。

**加固**

```http
Set-Cookie: auth=<JWT>; Path=/; Max-Age=2592000; HttpOnly; Secure; SameSite=Lax
```

并把 JWT 从 `localStorage` 迁走（本项目未见 localStorage 用法，但主题模板存在风险）。

---

## 4. CWE-798 · 硬编码凭据

**现象（客户端侧）**

| 项 | 位置 |
|---|---|
| `human_verify=passed_token_2026` | 80 端口挑战页，**常量**而非动态挑战 |
| `_xorKey`（远程配置 XOR 密钥） | `remote_config_manager.dart`，编译进 AOT 快照 |
| `ua.net.1ytclient.app.apex` | UA 模板，硬编码 |

**影响**

- `human_verify` 是"防君子"：任何脚本读一次页面就能拿到，且 24 小时有效；
- XOR 密钥随 APK 分发，等价于**明文**（XOR 不是加密）；
- UA 是公开指纹，无法作为信任依据。

**加固**

```text
① human_verify 改为服务端签发的短时 token（HMAC + 时间戳），一次性
② 远程配置改用 AEAD（AES-GCM 或 ChaCha20-Poly1305），密钥由设备密钥派生
③ UA 保留做统计，但**不得**参与任何放行决策
```

---

## 5. CWE-200 · 信息暴露

**现象**

| 暴露点 | 内容 |
|---|---|
| `/api/v1/guest/comm/config` | `app_url: https://web01.1yunti.com` —— 直接给出下一个入口 |
| `/api?action=gettipsbody` | 明文订阅链接（含令牌） |
| `/api?action=showserverlist` | 76 个节点名称 + 在线状态，**无需任何权限即可枚举** |
| `/dashboard` 内联 `var subinfo` | 完整用户记录（含 uuid） |
| 落地页 | 硬编码下一个域名 `1ytnody.1yunti.cc` |

**加固**

```text
① comm/config 移除 app_url / logo 等内部域名，改为前端相对路径
② showserverlist 至少要求登录（当前需要，但可被 action 枚举试探）
③ 落地页不要写死下一个域名，改为 302 到轮换服务
④ 关闭 nginx 的 server_tokens，隐藏精确版本（当前暴露 1.26.0 / 1.24.0）
```

---

## 6. 订阅分发的架构级建议

当前架构：**一个 GET 请求换一份明文配置**。这是所有问题的根源。

```text
现状
  client ──GET /subscribe?token=T_xxx──► 明文 YAML / APXS
                ▲
                └── 唯一的秘密就是一个 32 字节可打印令牌

建议
  client ──POST /subscribe──────────────► 加密载荷（绑定设备公钥）
           Authorization: DeviceProof(签名)
           body: {token, ts, nonce, sig}
                │
                ▼
         服务端：验签 → 校验时间窗 → 校验 nonce → 生成**一次性会话密钥**
                 → 用设备公钥封装（ECIES）→ 下发
```

要点：

| 原则 | 落地 |
|---|---|
| 服务端权威 | 一切"是否允许"的判断在服务端，客户端只负责呈现 |
| 最小暴露 | 令牌不再是"通行证"，只是"索引"；真正的凭证是设备私钥 |
| 可撤销 | 设备维度可单点吊销（`devices.revoked_at`），而非只能轮换全局令牌 |
| 可观测 | 每次下发记录 `(user, device, ip, ua, ts, node_count)`，异常聚合告警 |

---

## 7. 风险矩阵

| 风险 | 当前 | 加固后 |
|---|---|---|
| 令牌泄露 → 节点被白嫖 | 高（一次性只是延迟，不阻止） | 中（需设备私钥） |
| 客户端被逆向 → 批量提取 | 高（纯 HTTP GET） | 中（验签 + 时间窗） |
| XSS → 会话劫持 | 高（无 HttpOnly） | 低 |
| 撞库 | 高（无限速） | 低 |
| 节点清单被枚举 | 中（需登录） | 低 |
| 内部域名泄露 | 中（comm/config） | 低 |

---

## 8. 附：本项目**没有**做、也不建议做的事

- 不建议把 `libapp.so` patch 成"永久 VIP"——服务端才是计费权威，patch 只会让客户端算错账；
- 不建议爆破他人订阅令牌（190 bit 熵，且属未授权访问）；
- 不建议对面板做压测——`showserverlist` 会实时探测 76 个后端，代价很高。
