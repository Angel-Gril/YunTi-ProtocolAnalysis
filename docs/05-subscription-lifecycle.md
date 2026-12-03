# 05 · 订阅令牌生命周期

## 1. 令牌形态

```text
https://1ytapi02.1ytsub.com/api/v1/client/subscribe?token=T_REDACTED_02
                                                      └┬┘ └────────────── 32 位 base62 ──────────────┘
                                                       └─ 固定前缀 T_
```

| 项 | 值 |
|---|---|
| 前缀 | `T_`（面板内部标识「token」命名空间） |
| 主体 | 32 字符 base62，约 190 bit 熵 |
| 绑定 | 用户 `id` + `plan_id`，与 UUID 独立 |
| 可预测性 | 不可预测 ✅ |

## 2. 状态机

面板把「订阅链接」做成**一次性设计**，前端文案直接写明了：

```text
订阅就绪 (仅可使用一次)
检测到已使用，请重置后再次订阅。
如需更新订阅或多设备使用，请在失效后重置生成新订阅。
```

```text
        resetSecuritynew
  ┌──────────────────────────┐
  ▼                          │
[READY] ──首次拉取──► [USED] ─┘
   │
   └── subscribe_url 可展示、可生成二维码、可被 Clash/Surge/Shadowrocket 导入
```

| 状态 | `is_sub_link_used` | 表现 |
|---|---|---|
| READY | `0` | 链接可用，客户端可拉取 |
| USED | `1` | 面板提示「检测到已使用」，需要重置 |

## 3. 相关接口

### 3.1 查询状态

```http
GET /api?action=refreshcache&t=<timestamp> HTTP/1.1
Cookie: auth=<JWT>
```

返回用户记录（**不含** `is_sub_link_used` 字段，前端读到 `undefined` 后按「未锁定」渲染）：

```json
{"status":"success","data":{
  "email":"<EMAIL>","transfer_enable":107374182400,
  "last_login_at":1721053740,"created_at":1721053740,
  "expired_at":1823619537,"plan_id":2,
  "uuid":"<UUID>","banned":0,"balance":0
}}
```

### 3.2 轮换令牌

```http
GET /api?action=resetSecuritynew&t=<timestamp> HTTP/1.1
Cookie: auth=<JWT>
```

```json
{"code":1,"data":null,"message":"ok"}
```

调用后 `/dashboard` 内联的 `subinfo.subscribe_url` 会换成新 `T_` 令牌。

### 3.3 读取当前链接

三种来源，内容一致但**刷新时机不同**：

| 来源 | 路径 | 特点 |
|---|---|---|
| 控制台内联 | `/dashboard` 的 `var subinfo = {...}` | 服务端渲染，最权威 |
| 订阅面板弹窗 | `/api?action=gettipsbody` | 直接给出 Clash / Shadowrocket / Surge / QX 四条导入链接 |
| 二维码 | `/api?action=getqrcodem` | 返回 `/cache/qrcode-cache/<hash>.png` |

`gettipsbody` 的四条链接（同一令牌的四种封装）：

```text
clash://install-config?url=<SUB_URL>
shadowrocket://add/sub://<base64(SUB_URL)>?remarks=<机场名>
surge:///install-config?url=<urlencode(SUB_URL)>
quantumult-x:///update-configuration?remote-resource={"server_remote":["<SUB_URL>"]}
```

> 注意 `shadowrocket://` 那条：令牌被 **base64 后单向编码**进链接，
> 说明运营方把「令牌可见性」当成可接受的风险，只做了弱混淆。

## 4. 为什么要做成一次性

| 动机 | 观察到的证据 |
|---|---|
| 反多人共享 | 前端明示「仅可使用一次」 |
| 反公开订阅站收录 | 链接一旦被爬虫抓走，所有者下次拉取就会失败并被迫重置 |
| 便于风控溯源 | 每次重置都可在服务端记录一次「换发」，形成时间线 |

这不是加密，是**凭证轮换**。任何拿到 `T_` 的人在 READY 窗口内都能拉取一次。

## 5. 与 FlyBird 的差异

| | FlyBird | 一云梯 |
|---|---|---|
| 令牌 | 长期有效，无「一次性」提示 | **一次性**，需手动重置 |
| 载荷 | APXS v2 信封（AES-CTR + GCM tag + Ed25519） | 同一家族标记，本次未取到 |
| 反分享手段 | 主要靠 mTLS 证书 | 一次性令牌 + 落地页 + `X-Client-*` 证明头 |

**趋势**：新一代 ODM 把「防分享」从**传输层**（mTLS）下沉到了**业务层**（令牌生命周期 + 设备指纹），
成本更低，但对自动化更不友好。

## 6. 复现代码

```python
from src.panel import Panel

p = Panel.login("<EMAIL>", "<PASSWORD>")
state = p.refresh_cache()          # 用户记录
url   = p.subscribe_url()          # 从 /dashboard 解析
print(url)                         # https://<SUB_HOST>/api/v1/client/subscribe?token=T_xxxx

p.reset_subscribe()                # 轮换
url2  = p.subscribe_url()          # 新令牌
assert url2 != url
```

`src/panel.py` 已把「登录 → 读链接 → 轮换 → 再读」做成幂等的方法，
并保证**不会重复登录**（避免顶掉 session）。
