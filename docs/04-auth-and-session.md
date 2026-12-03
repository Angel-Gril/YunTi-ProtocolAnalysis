# 04 · 鉴权与会话

## 1. 两套凭证，互不通用

| | 自定义层 | xboard 兼容层 |
|---|---|---|
| 登录入口 | `GET /api/?action=login&email=&password=` | `POST /api/v1/passport/auth/login` |
| 返回 | `{"data":"<JWT>"}` | `{"token":"…","auth_data":"<JWT>","is_admin":0}` |
| 载体 | `Set-Cookie: auth=<JWT>` | `Authorization: <auth_data>` |
| 生效范围 | `/api/?action=*` 与所有 HTML 页面 | `/api/v1/guest/*`（`/api/v1/user/*` 实测仍 403） |
| 有效期 | 30 天（Max-Age=2592000） | 未知，紧随 session |

**核心坑**：拿自定义层的 JWT 去打 `/api/v1/user/info`，会得到

```json
{"status":"fail","message":"未登录或登陆已过期","data":null,"error":null}
```

—— 403 + 中文消息，**看起来像令牌过期，实际是路由压根不认这套凭证**。

## 2. JWT 结构

```
eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9 . eyJpZCI6MTk0MDQsInNlc3Npb24iOiIwOTMyNTZlZS4uLiJ9 . <sig>
└──────── header ────────┘            └────────────── payload ──────────────┘
```

```json
{"typ":"JWT","alg":"HS256"}                        // header
{"id":19404,"session":"093256ee2bfd831f2b93691..."} // payload
```

| 字段 | 含义 | 用途 |
|---|---|---|
| `id` | 用户主键 | 服务端据此取用户记录 |
| `session` | 32 位 hex 随机串 | **单会话锚点** |

## 3. 单会话语义（重要）

服务端把 `session` 存在用户表上。**每次走 `/api/?action=login` 都会覆盖它**，
于是先前签发的 JWT 立即失效——即使它还没过期。

```text
t0  /api?action=login      → session=A  → token_A 有效
t1  /api?action=login      → session=B  → token_A 立即失效，token_B 有效
```

实测踩坑记录：

| 动作 | 后果 |
|---|---|
| 先用 `/api/v1/passport/auth/login` 拿 token_A | ✔️ |
| 再用 `/api/?action=login` 复查 | ✖️ token_A 被顶掉，后续所有请求 403 |
| 用「旧」令牌打 `/api/v1/user/info` | 403，且报错文案与「凭证类型不对」完全相同 |

**补充实测（第二轮）**：`/api/v1/passport/auth/login` 与 `/api/?action=login`
**不在同一个会话空间**——前者登录后，网页 Cookie 依然有效（refreshcache 仍 200）。
所以：

```text
/api?action=login              → 轮换 web session（会顶掉旧 JWT）
/api/v1/passport/auth/login    → 另一套 token，不影响 web session，但也进不了 /api/v1/user/*
```

**工程结论**：调试期只走一条登录路径；确需两条都试时，先冻住 web Cookie 再试 v1。

## 4. 最小登录实现

```python
import urllib.parse
from src.ynk import Sess

q = urllib.parse.urlencode({"action": "login", "email": EMAIL, "password": PASSWORD})
s = Sess("w12.1ytweb02.cc", ip="47.76.175.50")
status, headers, body = s.req("GET", "/api/?" + q, headers={"Accept": "application/json"})
# body: {"data":"<JWT>"}
# headers["set-cookie"] 里同时有 auth=<JWT>; Max-Age=2592000
```

`Sess` 会自动吸收 `Set-Cookie`，后续请求无需手动带：

```python
s.req("GET", "/dashboard")          # 200，页面内联 subinfo
s.req("GET", "/api?action=refreshcache")   # 200，用户记录
```

## 5. 会话能做什么（能力边界）

| 能力 | 可用性 |
|---|---|
| 读用户信息（邮箱 / 套餐 / 流量 / 到期 / uuid） | ✅ |
| 读节点清单（名称 + 在线状态，76 条） | ✅ |
| 读订阅链接（`subinfo.subscribe_url`） | ✅ |
| 轮换订阅令牌（`resetSecuritynew`） | ✅ |
| 读节点凭据（host / port / uuid 组合） | ❌ 只在订阅载荷里 |
| 调 `/api/v1/user/server/fetch` | ❌ 403（凭证类型不匹配，非权限问题） |

> 也就是说：**会话能拿到「去哪拿」，拿不到「拿什么」。**

## 6. 反代与 Cookie 的相互作用

| 现象 | 原因 |
|---|---|
| 自建 `Cookie` 头后突然出现「访问提示」页 | 自定义 `Cookie` 覆盖了 `human_verify` |
| 传 `Authorization` 后仍 403 | `/api/v1/user/*` 不读该头（或读的是另一套 guard） |
| 传 `Cookie: auth=` 到 `/api/v1/user/info` 仍 403 | 同上 |

所以正确姿势是**分通道**：

```
HTML / action API  →  Cookie: auth=<JWT>; human_verify=…
/api/v1/guest/*    →  无鉴权
/api/v1/user/*     →  （本项目未打通，见 docs/08 路线 D）
```

## 7. 安全观察

| 项 | 评价 |
|---|---|
| JWT 算法 | HS256，密钥在服务端单点，无法离线伪造 ✅ |
| session 单点失效 | 有效抵御并发复用 ✅ |
| Cookie 属性 | 无 `HttpOnly` / `SameSite` 标记 ⚠️ 易被 XSS 读取 |
| 登录限速 | 未观测到明显限速 ⚠️ |
| 错误文案 | 鉴权失败与凭证类型错误**共用同一句**，对攻击者友好、对调试者不友好 |
