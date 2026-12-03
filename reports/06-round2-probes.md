# 报告 06 · 第二轮探测：origin 溯源、Host 置换与 Apex.php

> 这一轮的目标只有一个：**在源站之外找到一条能拿到节点的路**。
> 结论：没有。但排除了四条错误假设，并意外发现了第三种订阅形态。

## 1. 尝试清单

| # | 手段 | 结果 | 排除了什么 |
|---|---|---|---|
| 1 | 用订阅 Host 打已知 4 个源站 IP | 面板 IP 200（默认 vhost）、其余 301/520 | 「订阅服务藏在面板服务器上」 |
| 2 | 把订阅 Host 指到面板 IP 拉订阅 | 一律返回 1376 B 落地页 | 「换个 Host 就能绕过 nginx 规则」 |
| 3 | 枚举面板 `action`（34 个候选） | 全部 `Api Error!` | 「有隐藏的节点 API」 |
| 4 | 探 `Apex.php` 系列路径（8 条 × 2 站） | 404 / `Api Error!` | 「XOR 格式插件已部署」 |
| 5 | 读 `/docs`、`/knowledge`、`/faq` | 只有教程中心，无节点数据 | 「站内文档泄露配置」 |
| 6 | 下载 `innoextract` 解 Windows 包 | GitHub 资产反复截断（322K/453K/1.4K） | — |

## 2. 关键结论：订阅域确实是 CF 边缘

用订阅 Host 打 `47.76.203.229`，返回头是：

```http
Server: cloudflare
Content-Type: application/json
```

说明这个阿里云香港 IP **本身就是 Cloudflare 的边缘节点**（中国网络合作节点），
不是源站。也就是说：

```text
我们 → CF 边缘（47.76.203.229 / 172.67.x / 104.21.x）→ 源站
                                    └─ 520/521：这里断了
```

之前推测「源站在阿里云」，是错的。真正的源站 IP 从未出现过。

## 3. Host 置换实验

面板 nginx 对**任意 Host** 都返回默认站：

```text
Host: 1ytapi02.1ytsub.com + IP 47.76.175.50 + /api/v1/guest/comm/config
→ 200 {"status":"success", ...}
```

所以试了把订阅 Host 直接指到面板：

```text
/api/v1/client/subscribe?token=…       → 200  1376 B  落地页
/v2/feed/download?ticket=…&mode=secure → 200  6816 B  Error 404 模板
/api/v1/user/getSubscribe              → 200  1376 B  落地页
```

→ 面板对「订阅类路径」是**按前缀**改写为落地页，换 Host 无效。

## 4. 意外收获：第三种订阅形态

在 `libapp.so` 里发现客户端会请求 `?flag=apex`，并配有完整的错误文案：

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

即：

```text
服务端 Apex.php 插件 ──XOR($encryptKey)──► 客户端 XOR_KEY 解密 ──► YAML
```

| 事实 | 含义 |
|---|---|
| 快照里 `flag=` 只有 `apex` 一个值 | 这是**唯一**的显式格式协商参数 |
| 密钥必须「大小写敏感、无空格」 | 这是最常见的部署事故，写进了客户端文案 |
| 客户端会降级 | 插件不在就退回 APXS / 明文 |

**实测本站**：`/Apex.php`、`/apex.php`、`/api/Apex.php`、`/api.php?flag=apex` 全部无效
→ 该插件未部署，线上走 APXS。这条线在本站不通，但**换一个同族机场可能就通**。

## 5. 面板数据补全

这轮把账号侧能拿的都拿了：

```text
套餐目录 6 个：
  VIP1  100 GB   ¥15/月   ¥41/季  ¥144/年   重置 ¥15
  VIP2  200 GB   ¥30/月   ¥81/季  ¥288/年   重置 ¥30
  VIP3  400 GB   ¥60/月  ¥162/季  ¥576/年   重置 ¥60
  VIP4 1000 GB  ¥120/月  ¥324/季 ¥1152/年   重置 ¥120
  个性化定制       ¥600/月
  云梯小年包 60 GB  ¥98/年   重置 ¥9
```

订阅面板弹窗给出 6 种客户端导入格式（Clash / Shadowrocket / Surge /
QuantumultX / Stash + 裸链接），全部指向同一个已宕机的域。

## 6. 为什么 Windows 包没解开

```text
yytapp-setup.exe  → Inno Setup（7-Zip 不支持）
innoextract 下载   → github.com 被墙
api.github.com 资产端点 → 可解析到 release-assets.githubusercontent.com
                        → 但传输被反复截断（322K / 453K / 1.4K，目标 520K）
```

决策：**不安装**。理由：
① Linux/OpenWrt 包已含完整 Dart 代码与内核，Windows 包信息增量低；
② 安装会触发 TUN 适配器，代价高于收益。

## 7. 本轮净收益

| 项 | 价值 |
|---|---|
| 确认订阅域是 CF 边缘而非源站 | 修正了上一轮的拓扑判断 |
| 排除「订阅服务在面板服务器上」 | 省掉后续无意义的路径爆破 |
| 发现 `flag=apex` + `Apex.php` | **新的协议分支**，可迁移到同族目标 |
| 补全套餐与客户端矩阵 | 报告完整度 |
| 协议规格文档 `docs/11` | 下次遇到同族站点可直接套用 |
