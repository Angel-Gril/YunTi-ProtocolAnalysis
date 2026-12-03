# CHANGELOG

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
  - `src/apex_protocol.py`：APXS 结构解析 + CRC 式一致性断言 + 校验式密钥搜索
  - `src/apxs_decrypt.py`：解密 / 验签 / 搜索 CLI
  - `src/extract_nodes.py`：四态嗅探（APXS / YAML / base64 / URI）+ mihomo 渲染

- **测试**
  - `tests/test_core.py`：信封结构、嗅探、URI 解析、渲染，6 项全绿

### 已知限制

- 订阅源站观测期内 **520/521**，未取得节点凭据（见 `reports/02`）。
- 远程配置 `1yt_apexv2.json` 五源 **404**，未取得域名池（见 `reports/04`）。
- APXS 密钥未提取，`KEY_AES` / `KEY_SIGN` 为 `None`（见 `docs/07`）。
