# 06 · 客户端静态分析（apex_client）

样本：官方分发的 Android 包（`yytapp-speed.apk`，82.7 MB）。
分析方式：**纯静态**（解包 + 字符串 + AOT 快照扫描），未运行、未注入。

## 1. 整体形态

```text
yytapp.apk
├── classes.dex                    5.2 MB   R8 混淆，仅 Flutter 胶水层
├── lib/arm64-v8a/
│   ├── libflutter.so             11.6 MB   Flutter 引擎
│   ├── libapp.so                 16.3 MB   Dart AOT 快照 ← 业务逻辑全在这里
│   └── libgojni.so               64.2 MB   Go 内核（mihomo / sing-box 系）
└── assets/flutter_assets/
    ├── assets/config/config.yaml   989 B    ← 模板配置，泄露了架构
    ├── assets/cer/.gitkeep           0 B    ← 证书目录（本版本为空）
    └── assets/data/{geoip,geosite,ASN}     规则库
```

| 项 | 值 |
|---|---|
| 框架 | Flutter（Dart 3.12.2 AOT） |
| 内核 | Go + gomobile（`libgojni.so`） |
| 加固 | 未见商业壳；APKiD 报 `DexGuard` 属 R8 误报 |
| 反调试 | 仅 Go 内核的 syscall 直调，无主动 ptrace 检测 |
| 包名线索 | `package:apex_client/...` |

> `assets/cer/` 为空这点很关键：FlyBird 版本靠 mTLS 证书，
> 而这个 ODM 把身份验证搬到了 **HTTP 头**（见 §4）。

## 1b. 三平台包对照（同一版本 7.3.1）

| 平台 | 产物 | 结构 | 内核 |
|---|---|---|---|
| Android | `yytapp-speed.apk` 82.7 MB | `classes.dex` + `libapp.so` + `libgojni.so` | Go（gomobile） |
| Linux | `...-amd64.tar.gz` → `com.yytapp.clients.apex` | `apex` 启动器 + `ApexCore`(62 MB) + `ApexHelperService`(Rust) + `lib/libapp.so` | Go 1.25.2 |
| OpenWrt | `...-arm64.ipk` | LuCI 插件 + 58 MB 单文件内核 | 同 Go 内核 |
| Windows | `yytapp-setup.exe` 65.8 MB | Inno Setup（未展开，见报告 05） | — |

三者共用**同一份 Dart 业务代码**与**同一套内置常量**：

```text
包标识  com.yytapp.clients.apex
品牌    ？？（brand.json 里是「一云梯-极速版」）
版本    7.3.1 / build 1794563536 / 2026-11-13
```

> Linux 包解开后目录名叫 `com.yytapp.clients.apex`，
> 与 FlyBird 的 `apex` 同一命名空间 —— 供应链同源的最直接证据。

## 2. config.yaml：把架构写在脸上

```yaml
# XBoard-Mihomo 客户端配置示例
panel_type: xboard
api_prefix: /api/v1

remote_config:
  sources:
    - url: https://your-oss1.example.com/config.json
  # 所有源使用 XOR+Base64 加密（密钥在 remote_config_manager.dart 的 _xorKey）
  # 明文 JSON 同样被接受，encrypt_config.py 可生成加密版本
```

四条硬信息：

1. 面板类型是 **xboard**，API 前缀 `/api/v1` —— 与我们在 [02](02-panel-stack.md) 观测到的兼容层一致；
2. 客户端**不硬编码面板域名**，而是从远程配置里拉「域名池」；
3. 远程配置用 **XOR + Base64** 混淆（不是加密），密钥内置于 Dart；
4. 存在官方脚本 `encrypt_config.py`，说明这是一套**可交付给客户的 SDK**。

## 3. 远程配置端点（5 个）

从 `libapp.so` 的字符串池直接提取：

```text
https://apisa-ax.cnossfile.com/apos/1yt_apexv2.json
https://tcdn-ax.getxlx.com/saos/apos/1yt_apexv2.json
https://cdno01-ax.llguanglisf.com/apos/1yt_apexv2.json
https://ocdn01-ax.llguangli25o.com:59991/apos/1yt_apexv2.json
https://18.136.251.9/apos/1yt_apexv2.json
https://[2406:da18:...]/apos/1yt_apexv2.json       # IPv6 直连形态
```

| 观察 | 说明 |
|---|---|
| 命名规则 `1yt_apexv2.json` | `1yt`=品牌前缀，`apexv2`=Apex 客户端 v2 配置 |
| 五个源 | 主备切换，任何一个成功即生效 |
| 端口 59991 | 非常规端口，用于绕过 443 的 QoS/封锁 |
| 与 FlyBird 的关系 | FlyBird 用 `/apos/fb_apexv2.json`，**同目录同命名** |

实测五个源全部 **404**（含正确 UA、Referer、IPv4/IPv6）：
与 FlyBird 报告中「配置 CDN 只认 oss 用途证书，其余一律 404」的表现一致，
怀疑同为**凭证门禁**而非文件缺失。

## 4. `X-Client-*` 设备证明头（本 ODM 新增）

从快照里枚举出 **23 个**自定义头：

| 头 | 语义 |
|---|---|
| `X-Client-Platform` | android / ios / windows / macos / linux |
| `X-Client-Brand` | 厂商（Xiaomi / Apple …） |
| `X-Client-Model` | 机型 |
| `X-Client-OS-Version` | 系统版本 |
| `X-Client-Android-ID` | Android ID |
| `X-Client-IMEI` | IMEI（旧权限路径） |
| `X-Client-Serial-Number` | 序列号 |
| `X-Client-Root-Status` | 是否 root |
| `X-Client-Jailbreak-Status` | 是否越狱 |
| `X-Client-Emulator-Name` | 模拟器名 |
| `X-Client-Environment` | 环境类型 |
| `X-Client-Security-Evidence` | 安全证据（签名串） |
| `X-Client-Environment-Evidence` | 环境证据 |
| `X-Client-Security-Confidence` | 安全置信度（0–100） |
| `X-Client-Environment-Confidence` | 环境置信度（0–100） |
| `X-Client-Env-Collector-Version` | 采集器版本 |
| `X-Client-Env-Detector-Version` | 检测器版本 |
| `X-Client-Security-Detector-Version` | 安全检测器版本 |
| `X-Client-Security-Probe-Status` | 探针结论（pass/fail） |
| `X-Client-Sensor-Accelerometer` | 加速度计读数 |
| `X-Client-Sensor-Gyroscope` | 陀螺仪读数 |
| `X-Client-Sensor-Magnetometer` | 磁力计读数 |
| `X-Client-Env-` | 前缀残留（采集器拼接用） |

其中 **3 个传感器头**是最"重"的一类：模拟器很难同时伪造出物理一致的
加速度/陀螺仪/磁力计序列，这比 IMEI 之类的"可写死"字段更难糊弄。
可以推断服务端会据此做：

- 模拟器/root 设备降级或拒绝；
- 异常设备只发"诱饵"节点；
- 同设备多账号关联风控。

## 5. UA 与请求指纹

```text
ua.net.1ytclient.app.apex/<version>
```

对照 FlyBird：

```text
ua.net.fbclient.app.apex/<version>
        └┬┘      └┬┘
        品牌      产品类型（client.app.apex）
```

**同一模板，只换品牌段**。这条 UA 是服务端的第二道门禁（FlyBird 已证实）。

## 6. 订阅 URL 池

快照里出现：

```text
package:apex_client/account/features/subscription/url_pool/subscribe_url_pool.dart
subscribe_url_pool_v1
SubscribeUrlPool
D.N.S.
```

说明客户端拿到 `subscribe_url` 之后，还会做一次**域名替换/探测**：

```text
panel 下发的 subscribe_url（可能已被墙/已宕机）
        │
        ▼
SubscribeUrlPool：按远程配置的域名池，逐条替换 host 并探测
        │
        ▼
第一个可用的 host → 真正发起订阅请求
```

这解释了为什么**面板下发的链接挂了，客户端仍然能用**——
它根本不直接用那个 host。

## 7. 与 FlyBird 的对照表

| 维度 | FlyBird | 一云梯 | 结论 |
|---|---|---|---|
| 框架 | Flutter + Go | Flutter + Go(mihomo) | 同构 |
| 包名 | `apex` | `apex_client` | 同源 |
| 远程配置 | `/apos/fb_apexv2.json` | `/apos/1yt_apexv2.json` | 同模板 |
| 配置混淆 | 未知（有签名） | XOR + Base64 | 更弱 |
| 身份验证 | 4 张 mTLS 证书 | 23 个 `X-Client-*` 头 | **换代** |
| 信封 | `APXS` v2 | 同标记（`APXS`/`apex-sub-v2`） | 同族 |
| 反分享 | 证书 + UA | 一次性令牌 + 设备指纹 + 落地页 | 更"业务化" |

## 8. 复现

```bash
python3 tools/apk_recon.py --apk samples/yytapp.apk
# 输出：端点、UA、X-Client 头表、config.yaml、libapp.so 版本
```

脚本只做 `zipfile` 读取 + 正则扫描，不执行任何样本代码。
