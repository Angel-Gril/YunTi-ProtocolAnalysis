# 报告 05 · 三平台客户端下载与解包实录

> 目标：验证「官方客户端能不能绕开网页层的限制，自己把订阅拉下来」。
> 结论：**不能**，但它把整条链路的形状交代得非常清楚。

## 1. 下载

面板 `/dashboard` 里给出的分发地址（国内 CDN，可达）：

```text
https://dl.pbbapi.jw2399.com/apps/1yt/yytapp-speed.exe           65,803,697 B
https://dl.pbbapi.jw2399.com/apps/1yt/yytapp-linux-speed.zip    181,482,230 B
https://dl.pbbapi.jw2399.com/apps/1yt/yytapp-openwrt-speed.zip  191,607,814 B
https://dl.pbbapi.jw2399.com/apps/1yt/yytapp-speed.apk           82,720,842 B
```

耗时：APK 32 s、Linux 99 s、OpenWrt 102 s（三线程串行）。

## 2. 各包解包路径

| 包 | 方式 | 结果 |
|---|---|---|
| `.apk` | `zipfile` 直读 | ✅ 直接可读 |
| `.zip`(linux) | `7z x` → 内含 `.tar.gz` + `.deb` | ✅ 两层 |
| `.tar.gz` | `7z x` → `com.yytapp.clients.apex_7.3.1_amd64.tar` | ✅ |
| `.ipk` | `7z x`（ar 包）→ `data.tar.gz` → `data.tar` | ✅ 三层 |
| `.exe` | Inno Setup，7-Zip 不支持；GitHub 被墙拿不到 innoextract | ⚠️ 未展开 |

Windows 包的处理记录：

```text
7z l yytapp-setup.exe
→ ERROR: Cannot open the file as archive

指纹：Inno Setup ×4 / NSIS 0 / InstallShield 0
```

尝试下载 `innoextract`：

```text
https://github.com            → 000（被墙）
https://objects.githubusercontent.com → 404（可达）
https://raw.githubusercontent.com     → 000
```

→ GitHub 的 release 资源链路走不通，**未安装**该 exe（避免触发 TUN 驱动安装）。
Linux 与 OpenWrt 包里已经有完整的 Dart 业务代码与内核，Windows 包的信息增量很低。

## 3. 关键发现

### 3.1 版本对齐

三个平台都是 **7.3.1 / build 1794563536 / 2026-11-13**，
与 FlyBird 报告的 7.3.1 **同期**。说明两家用的是同一波 SDK 迭代。

### 3.2 `assets/cer/` 依然为空

```text
Android:  assets/flutter_assets/assets/cer/.gitkeep   0 B
Linux:    data/flutter_assets/assets/cer/.gitkeep     0 B
```

→ 通用包**不带** mTLS 证书。厂商白皮书解释：

> Client builds never contain CA private keys or Ed25519 signing private keys.
> API, subscription, OSS identities come from their **separate Bot bundles**.

即：证书是「站点包」级别的产物，按租户单独构建。
我们下载的公开包拿不到，**这是设计，不是遗漏**。

### 3.3 挖到 3 个内置密钥常量

在 `libapp.so` 里，43 字符 base64 常量**只有 3 个**，且跨平台完全一致：

```text
AsqcAn4c/h5ShuOenrpGIRjQwB66xkmbfDWayWf24Eo=
NUHGZhNSmlpQU6BCZkSC8dNxX0iU7m2pt02yvsGQoaE=
WARPkU2e1DJFP7OJ3Je6lIYMsR1IkPrhdyHaa5W04cA=
```

与已知三元组（AES / 订阅签名公钥 / 配置签名公钥）数量吻合。
详见 [docs/07 §3](../docs/07-apexs-envelope.md)。

### 3.4 客户端真实接口：`/api/v1/user/getSubscribe`

内核二进制里的路径表：

```text
/api/v1/passport/auth/login
/api/v1/user/info
/api/v1/user/getSubscribe      ← 关键
/api/v1/client/subscribe
/api/v1/upload
```

我们之前探测的是 `/api/v1/user/subscribe`（网页端命名），
**路径写错**才一直拿 404/落地页。

实测 `getSubscribe`（带 JWT / Cookie / 设备头）仍然返回落地页 ——
说明面板 nginx 对该前缀做了统一改写，与路径拼写无关。

### 3.5 OpenWrt 包里有厂商白皮书

`SECURE-OPENWRT.md`（16 KB）把威胁模型、协议、失败语义全写了。
价值最高的一份材料，单独整理在 [docs/10](../docs/10-openwrt-package.md)。

## 4. 为什么客户端也没救回来

白皮书给了三条硬约束：

```text
① 订阅下载必须先有 OSS 配置（签名 JSON），OSS 配置决定 domains / subscribe_domain
② OSS 与订阅都要求「各自独立的 mTLS 身份」
③ 订阅失败不重试，下一次刷新换新令牌
```

我们的处境：

| 环节 | 状态 |
|---|---|
| OSS 配置（5 源） | ❌ 404 —— 缺 mTLS 身份 |
| 面板登录 | ✅ 可用 |
| `getSubscribe` | ❌ 被 nginx 改写为落地页 |
| 订阅域 | ❌ 520/521 —— 源站宕机 |

即使把客户端装起来跑，它也会死在同两处：
**没有站点包证书 → OSS 404；订阅域宕机 → 520**。

## 5. 试过但无效的手段

| 手段 | 结果 |
|---|---|
| 5 个 OSS 源 × 8 种路径变体 | 全 404 |
| 文件名爆破（`1yt_apex.json` / `yyt_*` / `config.json` …） | 全 404 |
| 友商文件名 `fb_apexv2.json` 对照 | 404（说明该 CDN 不公开服务任何租户配置） |
| `v2/feed/download?ticket=` | 订阅域 520，面板域 404 |
| 设备证明头 ×23 全带 | 无变化 |
| IPv6 直连形态 | 无 IPv6 出口 |

## 6. 结论

> 客户端的价值不在「拿到数据」，而在**把服务端的形状说清楚**。

这次解包换来四条硬信息：

1. 真实接口是 `getSubscribe`，不是 `subscribe`；
2. 协议是 APXS v2 + Ed25519 + **AES-256-GCM**（不是 CTR）；
3. 存在 `/v2/feed/download?ticket=&mode=secure` 这条**备用订阅线**；
4. 三个内置密钥常量已提取，等真信封即可定角色。

这四条把「下次拿到信封时怎么处理」的路径完全铺平了。
