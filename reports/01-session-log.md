# 报告 01 · 实测时间线

> 单次会话，从零到「控制面全通、数据面卡死」的完整过程。
> 记录的是**动作与判据**，不是结论的堆砌。

## T+00:00 起点

输入：域名 `1yunti.com` + 一组普通账号口令。目标：按 FlyBird 的流程做一次同构分析。

## T+00:02 DNS 与首包

```text
Resolve-DnsName 1yunti.com          → 46.82.174.69   (PTR: p2e52ae45.dip0.t-ipconnect.de)
Resolve-DnsName www.1yunti.com      → 8.7.198.46
GET https://1yunti.com/             → 20s 超时
```

判读：**德国住宅 IP 不可能是机场面板**，怀疑投毒。

## T+00:06 交叉解析

| 解析器 | 结果 |
|---|---|
| `1.1.1.1` / `8.8.8.8` | `93.46.8.90` ← GFW 黑洞 |
| 阿里 DoH | `46.82.174.69` + **`172.67.210.233`** + **`104.21.75.34`** |

判读：**CF 段 IP 出现 = 站点在 Cloudflare 后面，只是域名被投毒**。

## T+00:10 SNI 对照实验

固定 `172.67.210.233`，只改 SNI：

```text
sni=cloudflare.com   → TLS 1.3 OK
sni=zzz.1yunti.com   → TLS 1.3 OK      ← 关键
sni=www.1yunti.com   → 超时
sni=1yunti.com       → RST
```

判读：**拦截按精确域名匹配，通配子域是旁路**。

## T+00:15 第一次拿到响应

```http
GET / HTTP/1.1
Host: 1yunti.com
（SNI = zzz.1yunti.com，连 172.67.210.233）
```

```http
HTTP/1.1 302 Found
Location: login
Server: cloudflare
Server-Timing: cfOrigin;dur=75
```

判读：**源站在线（75 ms）**，页面是 PHP 面板，302 到 `/login`。

## T+00:18 面板指纹

```json
GET /api/v1/guest/comm/config
{"status":"success","data":{
  "app_description":"全专线机场，高性价比机场",
  "app_url":"https://web01.1yunti.com",     ← 泄露真实入口
  "is_recaptcha":0
}}
```

判读：xboard 家族。`app_url` 是下一个要打的点。

## T+00:22 真实面板

```text
web01.1yunti.com  → 47.76.149.203   → 301 → https://w12.1ytweb02.cc/...
w12.1ytweb02.cc   → 47.76.175.50    → nginx/1.26.0（阿里云香港）
```

第一次请求 `w12` 得到 **301 到它自己**：

```text
GET /api/v1/guest/comm/config → 301 Location: https://w12.1ytweb02.cc/api/v1/guest/comm/config
```

判读：Laravel 认为当前是 http。加 `X-Forwarded-Proto: https` 后 **200**。

## T+00:25 80 端口挑战

```http
GET / HTTP/1.0 (端口 80)
→ <script>document.cookie="human_verify=passed_token_2026; path=/";location.reload();</script>
```

判读：硬编码常量挑战。带上该 Cookie 即可。

## T+00:30 登录（第一次，走 xboard 层）

```http
POST /api/v1/passport/auth/login {"email":"…","password":"…"}
→ {"token":"F4sa…","is_admin":0,"auth_data":"eyJ…"}
```

随后 `/api/v1/user/info` → **403 未登录或登陆已过期**。

排查：换 `Authorization: Bearer`、换裸 token、换 `token:` 头、换 Cookie —— 全部 403。

## T+00:35 发现真正的登录接口

读 `/login` 页面源码，找到内联脚本：

```javascript
login.open("GET", "/api/?action=login&email=" + … + "&password=" + …);
setCookie('auth', jsonData.data, 30);
window.location.href = "/dashboard";
```

判读：**网页根本不用 `/api/v1/passport/auth/login`**。
重登后拿到 `auth` Cookie。

## T+00:38 会话顶号

此时 `/api/v1/user/info` 仍然 403 —— 因为第二次登录（`action=login`）
把 `session` 轮换了，第一次的 `auth_data` 立即失效。

判读：**单会话语义**。以后只登录一次。

## T+00:40 控制面全通

```text
GET /dashboard                     200  83 168 B  → 内联 subinfo
GET /api?action=refreshcache       200  用户记录
GET /api?action=showserverlist     200  45 164 B  → 76 节点
GET /api?action=gettipsbody        200  2 269 B   → 四条导入链接
GET /api?action=getqrcodem         200  二维码缓存路径
```

## T+00:45 首次订阅尝试

```text
GET https://1ytapi02.1ytsub.com/api/v1/client/subscribe?token=T_…
→ 520 {"type":".../error-520/", "title":"Error 520: Web server is returning an unknown error"}
```

## T+00:50 排障矩阵（全部失败）

| 变量 | 取值 | 结果 |
|---|---|---|
| UA | clash / mihomo / v2rayN / Shadowrocket / browser / Dart | 全 520 |
| flag | 无 / `clash` / `mihomo` / `v2ray` / `sing-box` | 全 520 |
| 端口 | 443 / 80 | 520 |
| 备用端口 | 2053 / 2083 / 2087 / 2096 / 8443 | **521** |
| 路径 | `/`、`/health`、`/api/v1/guest/comm/config` | 全 520 |
| CF 边缘 | `172.67.210.233` / `104.21.75.34` / origin `47.76.203.229` | 全 520 |
| SNI | 真实 host / `zzz.1ytsub.com` | 全 520 |
| 证明头 | 补 23 个 `X-Client-*` | 全 520 |
| 令牌 | 轮换三次（`resetSecuritynew`） | 全 520 |

判读：**不是 token、不是 UA、不是 WAF —— 是源站整体不可用**。

## T+00:58 转向客户端

面板内找到官方分发：

```text
https://dl.pbbapi.jw2399.com/apps/1yt/yytapp-speed.apk      (82.7 MB)
https://dl.pbbapi.rundingtail.com/apps/1yt/yytapp-speed.exe
```

APK 下载成功（国内 CDN 可达）。

## T+01:05 APK 拆解

```text
classes.dex                 5.2 MB   ← R8 混淆的胶水层
libapp.so                  16.3 MB   ← Dart AOT（业务逻辑）
libgojni.so                64.2 MB   ← Go 内核
assets/config/config.yaml    989 B    ← 架构说明书
assets/cer/.gitkeep            0 B    ← 证书目录（空）
```

`config.yaml` 直接写明：`panel_type: xboard`、`api_prefix: /api/v1`、
远程配置用 **XOR+Base64**、密钥在 `remote_config_manager.dart`。

## T+01:10 常量提取

```text
https://apisa-ax.cnossfile.com/apos/1yt_apexv2.json
https://tcdn-ax.getxlx.com/saos/apos/1yt_apexv2.json
https://cdno01-ax.llguanglisf.com/apos/1yt_apexv2.json
https://ocdn01-ax.llguangli25o.com:59991/apos/1yt_apexv2.json
https://18.136.251.9/apos/1yt_apexv2.json

ua.net.1ytclient.app.apex
APXS / apex-sub-v2 / apex-sub-sign
X-Client-* ×23
package:apex_client/account/features/subscription/url_pool/subscribe_url_pool.dart
```

判读：**与 FlyBird 同一套 Apex SDK**，只换了品牌段。

## T+01:15 远程配置五源全 404

带 Dart UA、带 Referer、走 IPv6、换路径 —— 全 404。

判读：与 FlyBird 记录的「配置 CDN 要 oss 用途证书」现象一致，疑似**凭证门禁**。

## T+01:20 收口

```text
控制面  ✅ 账号 / 套餐 / 令牌 / 76 节点 / 四条导入链接
数据面  ❌ 订阅源站 520/521，客户端也拿不到
信封    🟡 常量已定位，缺真信封
```

本轮到此为止。继续投入的边际收益很低——**服务端没数据，客户端再拆也没用**。
