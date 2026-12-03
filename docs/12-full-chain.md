# 12 · 完整链路复现（已打通）

> 这一篇记录**真正跑通**的那条路。
> 与 [docs/11](11-client-protocol-spec.md) 的区别：11 是「从二进制读出来的规格」，
> 12 是「照着规格在网络上一比一复现」。

## 0. 一句话

> 订阅从来不在 `1ytapi02.1ytsub.com` 上。
> 那个域名是**面板下发给网页看的展示链接**；
> 客户端真正用的是 **OSS 配置里下发的域名 + `/v2/...` 路径映射 + mTLS 三人格**。

## 1. 全链路

```text
① GET  https://tcdn-ax.getxlx.com/apos/1yt_apexv2.json?t=<ms>
        cert = oss            →  200, base64 文本
        解密：XOR(32B key) + base64 → {"format":"apex-config-v1","payload":...,"signature":...}
        再 base64 解 payload → 域名与路径映射

② POST https://<api>/v2/auth/token                {"email","password"}
        cert = api            →  {"token","auth_data"(JWT)}

③ GET  https://<api>/v2/feed/access-token
        Authorization: <auth_data>  ← 裸 JWT，不能加 Bearer
                              →  {"token":"T_..."}   access_key

④ GET  https://<sub>/v2/feed/download?access_key=T_...
        cert = subscription   →  APXS v2 信封（32798 B）

⑤ 本地：AES-256-GCM 解密（AAD = "apex-sub-v2\0" + header[0:25]）
                              →  mihomo YAML（32693 B，76 节点）
```

## 2. 三个「卡了很久」的点

### 2.1 证书不在包里，在 Dart 常量里

`assets/cer/` 永远是空目录。真正的三张客户端证书是 **base64(JSON) 字面量**，
编译进了 `libapp.so`：

```json
{"version":1, "profile_id":9, "purpose":"oss",
 "client_cert_pem":"-----BEGIN CERTIFICATE-----\nMIIEcDCC...",
 "client_key_pem":"-----BEGIN PRIVATE KEY-----\nMIIEv..."}
```

三份分别对应 `api` / `subscription` / `oss`，CA 名称形如
`Apex-9-oss-CA-0f0892416464ad52`（deployment 级指纹）。

→ `tools/extract_embedded.py` 一条命令取出六件套。

### 2.2 OSS 配置是 XOR + Base64，密钥是编译期注入的

`_smartDecrypt` 的逻辑：

```dart
const key = String.fromEnvironment('XOR_KEY', defaultValue: 'CHANGE_ME_TO_YOUR_SECRET_KEY_32C');
if (key == 'CHANGE_ME_TO_YOUR_SECRET_KEY_32C') log('⚠️ XOR_KEY 为默认占位符！CI 可能未传入 --dart-define=XOR_KEY');
```

所以密钥是 **32 字符常量**，且在二进制里以明文存在。

反推方法（不需要逆向）：
1. 抓一个 OSS 响应（base64 文本）；
2. 解码后明文一定以 `{"` 开头 → `key[0] = raw[0]^'{'`，`key[1] = raw[1]^'"'`；
3. 用这两个字节筛出二进制里的候选串（42 个），再逐个试解，能 `json.loads` 的就是密钥。

整个过程 < 1 秒。见 `tools/extract_embedded.py --payload`。

### 2.3 路径映射：`/api/v1/*` 全是别名

OSS 配置里 `enable_api_path_mapping: true`，于是：

| 客户端以为的路径 | 服务端真实路径 |
|---|---|
| `/api/v1/passport/auth/login` | `/v2/auth/token` |
| `/api/v1/user/getSubscribe` | `/v2/feed/access-token` |
| **`/api/v1/client/subscribe?token=`** | **`/v2/feed/download?access_key=`** |
| `/api/v1/user/info` | `/v2/account/profile` |
| `/api/v1/user/server/fetch` | `/v2/nodes/endpoints` |

完整映射表在 `out/oss_config.json` 的 `subscribe_path` 里（37 条）。

这解释了为什么面板上那些 `/api/v1/*` 全被 nginx 改写成落地页：
**它们在这个面板上根本不是真路径**，只是给老客户端看的别名。

## 3. 域名对照

| 角色 | 域名 | 证书 |
|---|---|---|
| API（登录/账户） | `1ytaxapi.web.ak005.com`、`1ytaxapi.apiv2.a047.com` | `api` |
| 订阅（下载载荷） | `1ytaxsub.web.ak005.com`、`1ytaxsub.apiv2.a047.com` | `subscription` |
| 配置（域名池） | `tcdn-ax.getxlx.com` 等 5 个 | `oss` |
| **展示链接**（网页给用户看的） | `1ytapi02.1ytsub.com` | 无（且已宕机） |

四个域名的 DNS 都是多 A 记录轮询，`*.ak005.com` / `*.a047.com` 与
`*.llguanglisf.com` 分属不同基础设施。

## 4. 拿到的东西

```text
节点数  76（与 showserverlist 完全一致）
类型    全部 vless + xtls-rprx-vision + tcp
服务器  axbtapp-k5we4krys.q7xaxk41u9.llguanglisf.com（单域名）
端口    10701 – 10785
SNI     76 个互不相同（每节点随机伪装域名）
UUID    账号级 uuid（与面板一致）
规则    111 条
```

地区分布（与面板侧完全吻合）：

```text
香港 20 · 台湾 10 · 新加坡 10 · 日本 10 · 美国 10
马来西亚 5 · 英国 5 · 泰国 2 · 菲律宾 2 · 土耳其 2
```

## 5. 节点域名为什么不解析

```bash
dig axbtapp-k5we4krys.q7xaxk41u9.llguanglisf.com   # 空
```

因为订阅 YAML 自带：

```yaml
dns:
  proxy-server-nameserver:
    - "https://1ytcg02.web.ak005.com/api-v2/AT4vm9zd..."
```

节点域名**只在该机场的私有 DoH 里有记录**。这是又一层「不给你直接挖」的设计：
拿不到配置就拿不到 DoH 地址，拿不到 DoH 就解析不出节点 IP。

## 6. 一条命令复现

```bash
# ① 从客户端二进制里取身份材料（一次即可）
python3 tools/extract_embedded.py \
    --lib out/libapp.so \
    --out out/certs \
    --payload out/oss_raw.bin \
    --key-out out/xor_key.txt

# ② 全链路
python3 src/fetch_all.py --email <EMAIL> --password <PASSWORD> --out out
```

输出：

```text
out/sub.apxs    APXS 原始信封
out/sub.yaml    mihomo 配置（76 节点 / 111 规则）
```

## 7. 与 FlyBird 的结构对照

| 维度 | FlyBird 7.3.1 | 一云梯（本次） |
|---|---|---|
| 信封 | APXS v2，Ed25519 + AES-256-GCM | **同** |
| 证书 | 4 张（api/sub/oss/doh），从安装目录导出 | 3 张（api/sub/oss），**内嵌在 libapp.so** |
| 配置 | `/apos/fb_apexv2.json`（mTLS） | `/apos/1yt_apexv2.json`（mTLS + XOR） |
| 域名 | 硬编码在证书与配置 | **OSS 下发 + 路径映射** |
| 节点 | 74 × anytls，14301–14400 | **76 × vless+vision，10701–10785** |
| 规则 | 111 | 111 |
| 反分享 | mTLS + UA | mTLS + 一次性令牌 + 设备头 + 私有 DoH |

**同一套 SDK，两种 ODM 配置**。FlyBird 的「四条路线」在这里收敛成一条：
**把客户端自己的身份借出来用**。

## 8. 边界

- 证书、XOR 密钥、订阅 YAML、节点凭据**均不入库**（`.gitignore` 已覆盖 `out/`）。
- 本链路只对**自己账号**成立；别人的账号需要别人的 uuid/令牌。
- 证书是 deployment 级的：换机场就换一套，必须重新从对应客户端提取。
