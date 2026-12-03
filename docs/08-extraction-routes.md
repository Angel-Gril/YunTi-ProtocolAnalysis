# 08 · 四条提取路线与退出判据

## 0. 为什么要有"退出判据"

FlyBird 项目最大的经验不是"怎么打通"，而是**什么时候该换路线**。
本项目同样给出四条路线，每条都写明「什么信号出现就该放弃」。

统一纪律：**同一形状的尝试失败两次 → 停，回分类，不试第三变种。**

---

## 路线 A · 网页会话（控制面）

**目标**：拿到「订阅链接 + 节点清单 + 账号状态」。

```bash
python3 src/panel.py --email <EMAIL> --password <PASSWORD> --dump out/
```

```text
① GET /api/?action=login            → JWT → Cookie auth
② GET /api?action=refreshcache      → 用户记录
③ GET /api?action=showserverlist    → 76 节点
④ GET /dashboard                    → 正则取 subinfo.subscribe_url
⑤ GET /api?action=gettipsbody       → 四条客户端导入链接
```

| 项 | 值 |
|---|---|
| 依赖 | 仅 python3 标准库 |
| 耗时 | ~6 s |
| 状态 | ✅ **已验证** |
| 产出 | `user.json` / `servers.json` / `subscribe.txt` |

**退出判据**：若 `login` 返回非 200，或 dashboard 里没有 `subinfo` → 面板版本变了，去重做 [02](02-panel-stack.md) 的路由矩阵。

---

## 路线 B · 订阅直取（数据面）

**目标**：把 `T_` 令牌换成真正的节点配置。

```bash
python3 tools/sub_probe.py --token T_xxxxxxxx --host 1ytapi02.1ytsub.com
```

期望：

```text
200  application/yaml | text/plain | application/octet-stream
     → 明文 YAML / base64 URI / APXS 信封，三选一
```

实测（观测期内）：

| 端口 | 结果 |
|---|---|
| 443 | **520**（源站返回空/畸形） |
| 80 | **520** |
| 2053 / 2083 / 2087 / 2096 | **521**（源站拒绝连接） |

**退出判据**（本项目已触发）：

```text
同一时刻：
  面板域 200  ──────────┐
  订阅域 520/521 ───────┴─► 源站不可用，与 token/UA/头无关 → 停，转路线 C/D
```

排除项（逐条试过，全部无效）：换 UA（6 种客户端）、换 `flag`（4 种）、
补 `X-Client-*`（23 个）、换 SNI、换 CF 边缘 IP、换端口、换 HTTP 方法。

---

## 路线 C · 客户端复现（协议级）

**目标**：不依赖网页，直接用客户端的方式拿数据。

```text
① 静态还原请求指纹
   UA = ua.net.1ytclient.app.apex/<ver>
   X-Client-* ×23（见 docs/06 §4）
② 还原远程配置（域名池）
   GET /apos/1yt_apexv2.json ×5 源
   解码：XOR(_xorKey) → base64 → JSON
③ 用域名池替换 subscribe_url 的 host（SubscribeUrlPool 逻辑）
④ 拿到载荷 → 按 APXS/明文/base64 三态解析
```

| 步骤 | 状态 | 卡点 |
|---|---|---|
| ① 指纹 | ✅ 头表与 UA 已还原 | — |
| ② 远程配置 | ❌ 五源全 404 | 缺「站点包」mTLS 证书（厂商文档已证实） |
| ③ 域名池 | 🟡 逻辑已定位（`subscribe_url_pool.dart`） | 无配置可喂 |
| ④ 载荷解析 | 🟡 三态嗅探 + 3 个密钥候选 | 无载荷 |

**退出判据**：若远程配置连续两轮 404 且换 UA/IPv6 无效 → 判定为凭证门禁，
转「导出客户端证书」或「运行时 hook」（需真机）。

---

## 路线 D · 运行时取证（兜底）

**目标**：让官方客户端自己解密，我们只读它的输出。

| 手段 | 说明 | 前置 |
|---|---|---|
| Frida hook | 挂在订阅解码函数，dump 明文 YAML | 真机/模拟器 + 可用订阅 |
| 内存扫描 | 扫 `proxies:` / `vless://` 特征 | 进程已加载配置 |
| 中间人 | 自签 CA + 代理，观察请求序列 | 客户端需能跑通 |

**本项目未做**，原因很直接：**订阅源站宕机，客户端自己也拿不到数据**。
在没有载荷的情况下做 hook，只能验证"函数被调用"，拿不到内容。

**退出判据**：客户端在本机也拉不到订阅 → 先解决服务端，不要浪费时间在客户端。

---

## 路线选择决策树

```text
能登录面板？
├─ 否 → 检查网络层（docs/03）：DNS / SNI / 反代头 / 挑战 Cookie
└─ 是
   ├─ 订阅域 200？
   │  ├─ 是 → 路线 B，解析载荷（三种形态）
   │  └─ 否（520/521）
   │     ├─ 远程配置可达？ ── 是 → 路线 C，换 host
   │     └─ 否（404）    → 路线 D 或等源站恢复
   └─ 只要节点清单？ → 路线 A 的 showserverlist 就够（76 条）
```

## 当前状态

```text
路线 A ✅  已交付（账号 / 令牌 / 76 节点 / 四条导入链接）
路线 B ❌  源站 520/521
路线 C 🟡  指纹与密钥候选已还原，配置源 404（缺站点包证书）
路线 D ⏸  依赖 B 或 C 先出载荷
```

## 建议的下一步（按性价比排序）

| # | 动作 | 预期收益 |
|---|---|---|
| 1 | 每隔一段时间重探订阅域（`tools/sub_probe.py --watch`） | 源站恢复即自动拿到载荷 |
| 2 | 用 **Windows 客户端**（`.exe`）复跑一次远程配置请求 | 桌面端可能不带 mTLS 门禁 |
| 3 | 在真机上跑 APK + Frida，hook 远程配置解码函数 | 直接拿到域名池明文 |
| 4 | 拿到任一真信封后做「校验式搜索」找 k1/k2 | 一次性解决信封 |
