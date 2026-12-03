# 02 · 面板技术栈与路由矩阵

## 1. 三层结构

```
                     ┌──────────────────────────────────────────┐
   浏览器/脚本  ───►  │ nginx 1.26 (47.76.175.50)                │
                     │  ├─ 强制 X-Forwarded-Proto: https         │
                     │  ├─ 80 端口 JS 种 Cookie 挑战             │
                     │  └─ 代理到 PHP-FPM                        │
                     └───────────────┬──────────────────────────┘
                                     │
              ┌──────────────────────┼───────────────────────┐
              ▼                      ▼                       ▼
    ① 自定义业务层            ② xboard 兼容层          ③ 独立订阅域
    /api/?action=…            /api/v1/…               1ytapi02.1ytsub.com
    （网页真正在用）           （部分存活，多为桩）      （CF 前置，源站宕机）
```

三层共用同一份用户数据（`id=19404`、`uuid`、`token` 一致），
但**鉴权不互通**——这是本项目最容易被卡住的地方。

## 2. 路由矩阵（实测）

图例：✅ 可用 · 🔒 需登录 · 🚫 403 · ❌ 404 · 🎭 被替换成落地页 · 💀 源站错误

### 2.1 自定义业务层 `/api/?action=`

| action | 方法 | 结果 | 说明 |
|---|---|---|---|
| `login&email=&password=` | GET | ✅ | 返回 `{data: JWT}`，同时 `Set-Cookie: auth=` |
| `refreshcache` | GET | ✅ 🔒 | 返回用户记录：邮箱、流量、到期、uuid、套餐 id |
| `resetSecuritynew` | GET | ✅ 🔒 | 轮换订阅令牌，返回 `{"code":1,"message":"ok"}` |
| `gettipsbody` | GET | ✅ 🔒 | 返回「订阅面板」弹窗 HTML，内联**当前**订阅链接 |
| `getqrcodem` | GET | ✅ 🔒 | 返回 `<img src="/cache/qrcode-cache/xxxx.png">` |
| `showserverlist` | GET | ✅ 🔒 | **76 个节点**的名称与在线状态 |
| `checkin` / `newticket` / `order_pay` / `ticket_y_all` | GET | ✅ 🔒 | 签到 / 工单 / 支付 |
| 其他任意 action | GET | ⚠️ | 返回 10 字节 `Api Error!`（分发器兜底） |

> `Api Error!` 是判型金矿：说明这是一个**白名单式 action 分发器**，
> 未知 action 不回 404 而是回固定串。

### 2.2 xboard 兼容层 `/api/v1/`

| 路径 | 结果 | 说明 |
|---|---|---|
| `GET /guest/comm/config` | ✅ | 面板公开配置，**泄露 `app_url`** |
| `GET /guest/plan/fetch` | ✅ | 套餐列表（含价格、`transfer_enable`、`reset_price`） |
| `POST /passport/auth/login` | ✅ | 返回 `{token, is_admin, auth_data}` —— 与自定义层**不同**的一套凭证 |
| `GET /user/info` | 🚫 | 无论 `Authorization: <auth_data>` / `Bearer` / `token` / Cookie，一律 403 |
| `GET /user/plan/fetch` | 🚫 | 同上 |
| `GET /user/server/fetch` | 🚫 | 同上（这份才是带 host/port 的节点表） |
| `GET /user/stat` | ❌ | 路由不存在（nginx 404） |
| `GET /user/subscribe` | 🎭 | 返回 1318 字节「访问提示」落地页 |
| `GET /client/subscribe` | 🎭 | 同上，且**无论 token 有效与否** |

> 结论：`/api/v1/user/*` 这一片是**挂了壳的旧 v2board 路由**。
> 真正的鉴权被搬到了自定义层，兼容层只留了 `guest` 的公开接口和几张桩页。

**第二轮干净复测**（只走 `/api/v1/passport/auth/login`，不复用旧会话，
分别用 `raw / Bearer / token / cookie` 四种携带方式打三条路由）：

```text
/api/v1/user/info          → 403 ×4（全部「未登录或登陆已过期」）
/api/v1/user/server/fetch  → 403 ×4
/api/v1/user/getSubscribe  → 200 落地页 ×4
```

→ 排除「会话被顶掉」的可能，确认是**中间件根本不认这套凭证**。
同时发现 `passport/auth/login` 返回的 `token`（32 位 hex）在 v1 层也不生效。

### 2.3 独立订阅域

| 路径 | 结果 | 说明 |
|---|---|---|
| `GET /api/v1/client/subscribe?token=` | 💀 | CF 520（HTTPS）/ 521（备用端口） |
| `GET /`、`/health`、任意路径 | 💀 | 同样 520 —— 说明是**整站源站不可用**，不是路由问题 |

判据见 [03 §4](03-network-access.md)。

## 3. 落地页：运营方的「引流 + 反抓取」

```html
<h1>欢迎访问！</h1>
<p>要打开网站，请点击下方按钮。</p>
<a href="https://1ytnody.1yunti.cc" class="button">点击前往官网</a>
```

三个特征：

1. **HTTP 200**，不是 403 —— 对爬虫友好，避免触发告警逻辑；
2. 正文里塞了一个**新域名** `1ytnody.1yunti.cc`（`47.76.183.246`），
   这是域名轮换池的下一个候选；
3. 该页在面板域上对 `/api/v1/client/subscribe`、`/api/v1/user/subscribe`、
   `/subscribe` 三条路径**同时**生效 —— 属于 nginx `location` 级别的替换，
   不是应用逻辑。

## 4. 回源要求（反代头）

```http
GET /api/v1/guest/comm/config HTTP/1.1
Host: w12.1ytweb02.cc
X-Forwarded-Proto: https
```

| 缺哪个头 | 现象 |
|---|---|
| `X-Forwarded-Proto` | `301 → https://w12.1ytweb02.cc/<同一路径>` **自环**（Laravel 认为当前是 http） |
| 无 `human_verify` Cookie（80 端口） | 200 返回 JS：`document.cookie="human_verify=passed_token_2026; path=/"` |

> 这两个门禁都很「便宜」，但对自动化是硬门槛：
> 前者会让你以为站点在重定向攻击，后者会让你以为首页是空白。

## 5. 复现片段

```python
from src.ynk import Sess

s = Sess("w12.1ytweb02.cc", ip="47.76.175.50")
s.cookies["human_verify"] = "passed_token_2026"     # ynk 默认已带
status, headers, body = s.req("GET", "/api/v1/guest/comm/config")
```

`ynk.Sess` 默认注入 `X-Forwarded-Proto: https`，这是能跑通的**最低配置**。
