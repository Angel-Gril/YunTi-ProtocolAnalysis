# 03 · 网络可达性：污染、SNI 封锁与反代门禁

这一篇是整个项目里**最容易被误判**的部分。三个故障长得都像「网站挂了」，
但根因分别是 DNS、TLS 中间盒、应用层反代配置。

## 1. 症状汇总

| 现象 | 初步直觉 | 实际根因 |
|---|---|---|
| `https://1yunti.com/` 20 秒超时 | 站点下线 | DNS 投毒 + SNI 拦截 |
| 公共 DNS 返回 `93.46.8.90` | 真实 IP | GFW 黑洞地址 |
| 本地解析返回德国住宅 IP `46.82.174.69` | 真实 IP | 投毒随机化 |
| TCP 全部端口"通"但无响应 | 防火墙 | 中间盒 accept-then-blackhole |
| 连上 CF 后 301 到自己 | 重定向攻击 | 缺 `X-Forwarded-Proto` |
| 80 端口返回一段 JS | 页面空白 | JS 种 Cookie 挑战 |

## 2. DNS：三个解析器的三种答案

同一时刻查询 `1yunti.com` 的 A 记录：

| 解析器 | 结果 | 判读 |
|---|---|---|
| 本地 ISP DNS | `46.82.174.69`（PTR: `p2e52ae45.dip0.t-ipconnect.de`） | 投毒随机化 |
| `1.1.1.1` / `8.8.8.8`（UDP/53） | `93.46.8.90` | GFW 经典黑洞地址 |
| 阿里 DoH `dns.alidns.com` | `46.82.174.69` + **`172.67.210.233` + `104.21.75.34`** | 混入真实 CF 边缘 IP |

**关键动作**：不要相信任何一个解析器，用**多个 DoH + 交叉比对**，
把「出现在 Cloudflare 段（`104.x` / `172.6x`）的答案」挑出来当候选。

```python
def resolve(name, doh="https://dns.alidns.com/resolve"):
    # 见 src/ynk.py：去掉 A 记录里的污染项，只留 CF 段
```

## 3. TLS：拦截是「按域名精确匹配」的

这是本项目最有价值的一条实测结论。

固定 IP `172.67.210.233`（CF 边缘），只改 SNI：

| SNI | 结果 |
|---|---|
| `cloudflare.com` | ✅ TLS 1.3 握手成功 |
| `zzz.1yunti.com` | ✅ TLS 1.3 握手成功（同一张 `*.1yunti.com` 证书） |
| `www.1yunti.com` | ❌ 超时 / RST |
| `1yunti.com` | ❌ 概率性 RST |
| `example.com` | ❌ 超时（CF 侧不认这个 zone，与墙无关） |

**推论**：

1. 拦截发生在 **ClientHello 解析之后、证书下发之前** —— 典型的 SNI 关键字匹配；
2. 匹配表里只有**被墙的具体域名**，`*.1yunti.com` 通配子域不在表内；
3. 因此 **`zzz.1yunti.com` 作为 SNI + `1yunti.com` 作为 Host** 即可穿透。

> 为什么通配子域能过？因为证书是 `*.1yunti.com`，CF 对任意子域都返回同一张证书；
> 拦截方只枚举了主域与 `www`，没有枚举「所有可能的子域」（那是指数级的）。

### 3.1 失败过的尝试（记录下来避免重复踩）

| 尝试 | 结果 | 原因 |
|---|---|---|
| TCP 分片（ClientHello 拆 1/3/60/剩余） | ❌ RST | 中间盒会重组 TCP 流 |
| 备用端口 2053/2083/2087/2096 | ❌ 521 | 端口没被拦，但**源站本来就不通** |
| HTTP/3 (aioquic) | ❌ 无响应 | 边缘可达但 zone 无 h3 授权 |
| `curl --resolve` + Schannel | ❌ RST | Schannel 的 ClientHello 指纹更"显眼" |
| Python `ssl` + 自定义 `server_hostname` | ✅ 成功 | OpenSSL 指纹 + 通配子域 |

**结论**：真正起作用的不是"分片"或"h3"，而是**换一个不在拦截表里的 SNI**。

## 4. Cloudflare 错误码语义（判「墙」还是「源站挂」）

| 码 | CF 侧含义 | 在本项目中的出现场景 |
|---|---|---|
| 520 | 源站返回空/畸形响应 | 订阅域 443 |
| 521 | 源站拒绝连接（Web Server Is Down） | 订阅域 2053/2083/2087/2096 |
| 301（自环） | 应用认为当前是 http | 缺 `X-Forwarded-Proto` |
| 200 + 落地页 | 应用/nginx 主动替换 | 面板域的订阅路由 |

**判据**：`443 给 520` + `备用端口给 521` + `同域任意路径都给 520`
= **源站整体不可用**，与客户端、UA、token 全部无关。
本项目据此排除了"令牌失效""UA 不对""被 WAF 拦"三种可能（逐条试过，见 [reports/02](../reports/02-origin-520-521.md)）。

## 5. 反代头与挑战 Cookie

### 5.1 `X-Forwarded-Proto`

```http
# 失败
GET /api/v1/guest/comm/config HTTP/1.1
Host: w12.1ytweb02.cc
→ 301 Location: https://w12.1ytweb02.cc/api/v1/guest/comm/config

# 成功
GET /api/v1/guest/comm/config HTTP/1.1
Host: w12.1ytweb02.cc
X-Forwarded-Proto: https
→ 200 {"status":"success", ...}
```

Laravel 的 `TrustProxies` 只在 `X-Forwarded-Proto` 存在时才认 HTTPS，
否则 `URL::forceScheme` 会把它当成 http 并 301 —— 而 301 的目标又是 https，
**对自动化来说就是无限自环**。

### 5.2 `human_verify` Cookie

80 端口（未走 CF 的直连）返回：

```html
<script>
  document.cookie = "human_verify=passed_token_2026; path=/; max-age=86400";
  location.reload();
</script>
```

| 要点 | 说明 |
|---|---|
| Cookie 值 | `passed_token_2026` —— 硬编码常量，不是动态挑战 |
| 作用域 | 只对 80 端口生效；443 不校验 |
| 副作用 | 任何自定义 `Cookie` 头都会**覆盖**它，必须手动带上 |

`src/ynk.py` 的 `Sess` 默认携带该 Cookie，就是这个原因。

## 6. 一次完整的「穿透」调用链

```
① DoH 拿候选 IP        → 172.67.210.233 / 47.76.175.50
② SNI 换成通配子域      → zzz.1yunti.com（或直接用真实子域 w12.1ytweb02.cc）
③ 注入 X-Forwarded-Proto → https
④ 注入 human_verify     → passed_token_2026
⑤ 正常发 HTTP/1.1       → 200 JSON
```

五步缺任何一步，都会退化成「站点挂了」的假象。
