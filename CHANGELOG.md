# CHANGELOG

## 2.1.0 — 2026-12-09（7.5.1 复测）

### 新增

- docs/13-v751-protocol-diff.md：7.3.1 → 7.5.1 协议变更对照
- eports/08-v751-retest.md：复测记录，含「订阅 CDN 拉黑本机 IP」的判定过程
- src/fetch_all.py：新增 --sub-host，登录后打印 sign_key

### 变更

- 面板迁到 w13.1ytweb02.cc（Cloudflare），**全站强制 mTLS**
- 登录返回：JWT → 不透明 Bearer + 会话级 sign_key
- 新增请求签名头 X-Req-Ts / X-Req-Nonce / X-Req-Sign，OSS 新增 client_sign_key
- 旧 /api?action=* 分发器删除，全部收敛到 /v2/*
- 客户端混淆加强（函数名剥离），字符串常量仍可读

### 未变

- APXS v2、三个密钥常量、三张 mTLS 证书、OSS XOR 密钥 —— 逐字节相同
- 节点规模 76 / 类型 vless / 地区分布不变

### 已知限制

- 订阅 CDN 对本机出口 IP 拉黑（第三方多地探测正常），端口范围本轮未取到
## 2.0.0 — 2026-12-03（打通：76 节点落地）

### 突破

- **内嵌 mTLS 三人格**：libapp.so 中以 base64(JSON) 常量形式内嵌
  api / subscription / oss 三张客户端证书（ssets/cer/ 是空的）
- **OSS 配置密钥**：32 字节 XOR 密钥，用「明文以 {" 开头」两字节反推，
  42 个候选里 1 秒命中
- **真实域名与路径**：/api/v1/* 全是别名，真路径 /v2/*；
  API = 1ytaxapi.*，订阅 = 1ytaxsub.*
- **APXS 解密**：AES-256-GCM，AAD = "apex-sub-v2\0" + header[0:25] 一次通过，
  key[2] 命中
- **落地**：76 节点 / vless+xtls-rprx-vision / 10701–10785 / 111 规则

### 新增

- src/mtls.py：三身份 mTLS 客户端
- src/fetch_all.py：端到端（OSS→登录→access_key→APXS→YAML）
- 	ools/extract_embedded.py：取内嵌证书 + 反推 XOR 密钥
- docs/12-full-chain.md：完整链路复现
- eports/07-breakthrough.md：打通记录（含两次失败与一行逻辑 bug）

### 修正

- xtract_nodes.sniff 的 YAML 判定窗口 512 → 4096 字节
- 订阅「不可用」的旧结论作废：展示域与真实域是两套
## 1.2.0 — 2026-12-03（协议规格与看门狗）

### 新增

- **`docs/11-client-protocol-spec.md`**：客户端协议规格
  - SDK 结构（`boardsdk` / `panels/xboard` / `adapters/v2board`）
  - 端点表（含 `getSubscribe`、`/v2/feed/download`）
  - **三种订阅形态**：`flag=apex`(XOR) / APXS v2(GCM) / 明文
  - 13 条错误语义排障表
  - 请求头装配、域名池逻辑、OSS 配置字段、运行时决策树
- **`src/watch_sub.py`**：源站看门狗，轮询 → 嗅探 → 解密 → YAML，一条命令
- **`reports/06-round2-probes.md`**：第二轮探测实录（origin 溯源 / Host 置换 / Apex.php）

### 发现

- `?flag=apex` + 服务端 `Apex.php` 插件 = **XOR 加密的订阅格式**，密钥须与打包机器人 `XOR_KEY` 一致
- 本站 `Apex.php` 未部署（404 / `Api Error!`），客户端降级到 APXS
- 订阅域 `47.76.203.229` 是 **Cloudflare 中国网络边缘**，不是源站
- 面板 nginx 对任意 Host 返回默认站，但订阅类路径按前缀改写为落地页
- 套餐目录 6 档（¥15/月 100GB 起）已完整采集

### 验证

- `watch_sub.py` 自测：base64 URI 载荷 → 2 节点 → 合法 mihomo YAML
- 订阅域复测仍 520；`flag=apex` / `mode=secure` 均无响应

## 1.1.0 — 2026-12-03（客户端解包）

### 新增

- **三平台客户端拆包**：APK / Linux(tar.gz) / OpenWrt(ipk)，版本 7.3.1 / build 1794563536
- **`docs/10-openwrt-package.md`**：路由器包解剖 + 厂商白皮书 `SECURE-OPENWRT.md` 要点
- **`reports/05-client-packages.md`**：下载与解包实录（含 Windows Inno Setup 未展开的原因）
- **3 个内置密钥常量**（`apex_protocol.CANDIDATE_KEYS`，跨平台一致，待真信封定角色）
- **`SIGN_PREFIXES`**：`apex-sub-sign-v2` / `apex-sub-sign-c1` 双前缀支持
- **`try_candidates()`**：把三个候选轮流当 AES 密钥试 GCM tag，一次定角色

### 修正

- APXS v2 算法口径：厂商文档确证为 **Ed25519 + AES-256-GCM**（此前按 FlyBird 记为 CTR）
- 客户端真实接口更正为 `/api/v1/user/getSubscribe`（此前探测的 `user/subscribe` 是网页层命名）
- 补充 `/v2/feed/download?ticket=&mode=secure` 备用订阅线

### 已知限制（不变）

- 订阅源站 520/521；OSS 配置 404（缺站点包 mTLS 证书）；无真信封

## 1.0.0 — 2026-12-03

首个版本。基于单次会话对 `1yunti.com` / `apex_client` 的实测。

### 新增

- **网络层**
  - `src/ynk.py`：DoH 解析 + 投毒过滤 + SNI/Host 分离 + 反代头注入 + 分块解码
  - `tools/probe_reachability.py`：DNS → TCP → TLS(SNI 对照) → HTTP 四层判定
  - `tools/sni_bypass.py`：通配子域 SNI 旁路

- **面板层**
  - `src/panel.py`：登录 / 用户信息 / 节点清单 / 订阅链接 / 令牌轮换，全量 CLI
  - 路由矩阵测绘（`docs/02`）：自定义 `action` 层 + xboard 兼容层 + 独立订阅域

- **订阅层**
  - `docs/05`：令牌生命周期状态机（READY → USED → reset）
  - `tools/sub_probe.py`：UA × flag × 端口 状态矩阵
  - `src/health_check.py`：订阅健康检查（含 `--watch`）

- **客户端层**
  - `tools/apk_recon.py`：APK 静态侦察（端点 / UA / 23 个 `X-Client-*` / 家族标记）
  - `docs/06`：`apex_client` 与 FlyBird 的同源对照

- **信封层**
  - `src/apex_protocol.py`：APXS 结构解析 + 一致性断言 + 校验式密钥搜索
  - `src/apxs_decrypt.py`：解密 / 验签 / 搜索 CLI
  - `src/extract_nodes.py`：四态嗅探（APXS / YAML / base64 / URI）+ mihomo 渲染

- **测试**
  - `tests/test_core.py`：信封结构、嗅探、URI 解析、渲染，6 项全绿

### 已知限制

- 订阅源站观测期内 **520/521**，未取得节点凭据（见 `reports/02`）。
- 远程配置 `1yt_apexv2.json` 五源 **404**，未取得域名池（见 `reports/04`）。
- APXS 密钥未验证，`CANDIDATE_KEYS` 为待定角色（见 `docs/07`）。
