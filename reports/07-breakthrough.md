# 报告 07 · 打通记录（含失败路径）

> 从「源站 520，无解」到「76 节点落地」，中间隔了三个假设的推翻。
> 这篇按时间顺序记，失败的部分也留着。

## 1. 起点

上一轮的结论是：订阅域 `1ytapi02.1ytsub.com` 源站 520/521，客户端也救不了。
判断依据是「订阅只在这一个域名上」。

**这个前提是错的。**

## 2. 转折：把工具链用起来

本机有 aotopsy（Flutter AOT 分析器）。跑 `signal` 得到 27 MB 的调用图 JSON，
里面每个函数都带**已解析的字符串常量引用**。

第一眼就看到了这些：

```text
OssConfigSource.fetchConfig_207618      @ 0xa724d8
_smartDecrypt@1038018421_20de70         @ 0xa78d30
  pool[20394] 'CHANGE_ME_TO_YOUR_SECRET_KEY_32C'
  pool[20395] '[smartDecrypt] ⚠️ XOR_KEY 为默认占位符！CI 可能未传入 --dart-define=XOR_KEY'
```

以及最关键的一行：

```text
ClientMtls.context_1eec68
  pool[20468] 'eyJ2ZXJzaW9uIjogMSwgInByb2ZpbGVfaWQiOiA5LCAicHVycG9zZSI6ICJzdWJzY3JpcHRpb24i...'
```

base64 解出来是：

```json
{"version":1,"profile_id":9,"purpose":"subscription","client_cert_pem":"-----BEGIN CERTIFICATE-----\nMIIEcDCC..."}
```

**证书就在二进制里。** `assets/cer/` 是空的，但 Dart 常量池里有三份完整的 mTLS 身份。

## 3. 第一次失败：以为 520 是证书问题

拿着 oss 证书去打 `apisa-ax.cnossfile.com` → **TLS 握手 RST**。

当时的判断：证书被服务端拒绝。

实际原因：那个 CDN 恰好在这个网络里被干扰（同域名不带证书有时也 RST）。
换 `tcdn-ax.getxlx.com` 立刻握手成功。

教训：**RST 不等于拒绝，先做对照实验**（同一目标、有/无证书、TLS1.2/1.3 各打一遍）。

## 4. 第二次失败：拿到密文但不知道密钥

`tcdn-ax.getxlx.com/apos/1yt_apexv2.json` 带 oss 证书 → **200，8956 字节**。

内容是 base64 文本。解码后是二进制，既不是 zlib 也不是 JSON。

先试了默认占位符 `CHANGE_ME_TO_YOUR_SECRET_KEY_32C` → 不对。

试了「XOR 后 zlib / gzip / raw-deflate」→ 都不对。

**卡在这里大约十分钟**，直到意识到：密钥一定是编译期注入的，那就**一定在二进制里**，
只是我之前的扫描按关键词过滤，漏掉了它。

## 5. 突破：用明文格式反推密钥

关键观察：XOR 是逐字节循环，所以

```text
明文[0] = '{'   →   key[0] = 密文[0] ^ '{'
明文[1] = '"'   →   key[1] = 密文[1] ^ '"'
```

只用了两个字节，就把候选从「几十万条字符串」压到 **42 条**，
再逐个试解 + `json.loads`，命中唯一解：

```text
2qpg…（32 字符，已脱敏；完整值由 tools/extract_embedded.py 现场反推）
```

解密后：

```json
{"format":"apex-config-v1","payload":"eyJlbmFibGVf...","signature":"I6U+B4YB..."}
```

payload 再 base64 一次，就是完整的域名与路径映射表。

> 这里踩了个小坑：第一版脚本写成 `raw[1] ^ k[1] != (raw[1] ^ ord('"'))`，
> 把「应该等于明文双引号」写成了「应该等于某个预异或值」，
> 逻辑上恒假，导致正确密钥被判为不匹配。修了一行。

## 6. 谜底：`/api/v1/*` 全是别名

解密出来的配置里最扎眼的是这一段：

```json
"/api/v1/client/subscribe?token=": "/v2/feed/download?access_key=",
"/api/v1/user/getSubscribe":       "/v2/feed/access-token",
"/api/v1/passport/auth/login":     "/v2/auth/token"
```

以及：

```json
"domains":          ["https://1ytaxapi.web.ak005.com", "https://1ytaxapi.apiv2.a047.com"],
"subscribe_domain": ["https://1ytaxsub.web.ak005.com", "https://1ytaxsub.apiv2.a047.com"]
```

**订阅根本不在 `1ytsub.com` 上。** 那个域名只是面板给网页用的展示链接，
而且早就挂了。客户端从来不走它。

这也顺带解释了之前所有的困惑：

| 之前的困惑 | 真相 |
|---|---|
| `/api/v1/*` 全 403 或被改写 | 这个面板上它们只是别名，真路径是 `/v2/*` |
| OSS 五源全 404 | 没有 mTLS 身份，CDN 不认 |
| 面板展示的订阅链接一拉就 520 | 那是个死域名，客户端不用 |

## 7. 最后一段：路径对了，还有鉴权姿势

`POST /v2/auth/token` 直接给了 200。
`GET /v2/feed/access-token` 用 `Authorization: <auth_data>` 给 200，
但用 `Bearer <auth_data>`、`<token>`、Cookie 全部 403。

**裸 JWT，不能加 Bearer** —— 和 FlyBird 记录的一模一样。

拿到 `access_key` 后，用 **subscription** 证书去
`/v2/feed/download?access_key=T_...` → **200，APXS 信封 32798 字节**。

## 8. 解密

```text
magic=APXS  version=2  aesID=1  signID=1
nonce 12B  ct 32693B  tag 16B  sig 64B  consistent=True
```

三个内置候选密钥里：

```text
key[0] tag-bad
key[1] tag-bad
key[2] tag-ok   ← WARPkU2e1DJFP7OJ3Je6lIYMsR1IkPrhdyHaa5W04cA=
```

AAD 用 `"apex-sub-v2\0" + header[0:25]`（37 字节）一次通过。
AES-256-GCM 解出 32693 字节 mihomo YAML。

**76 节点，全 vless + xtls-rprx-vision，端口 10701–10785。**

## 9. 与面板侧数据的交叉校验

| 维度 | 面板 `showserverlist` | 订阅 YAML | 一致 |
|---|---|---|---|
| 节点数 | 76 | 76 | ✅ |
| 地区分布 | 港20 台10 新10 日10 美10 马5 英5 泰2 菲2 土2 | 完全相同 | ✅ |
| 规则数 | — | 111 | — |

两边独立取得，完全吻合 —— 说明拿到的就是这份账号的全部节点，没有截断。

## 10. 剩下的坑

**节点域名解析不出来**：

```bash
dig axbtapp-k5we4krys.q7xaxk41u9.llguanglisf.com   # 空
```

因为 YAML 里的 `proxy-server-nameserver` 指向机场私有 DoH：

```yaml
- "https://1ytcg02.web.ak005.com/api-v2/AT4vm9zd..."
```

节点域名只在那台 DoH 上有记录。这是最后一层「不给你直接挖」的设计，
但 mihomo 内核会自己用它，用户侧无感。

## 11. 时间线

| 阶段 | 耗时 |
|---|---|
| aotopsy signal + 找常量 | ~6 min |
| 提取证书 | ~1 min |
| 拿到 OSS 报文 | ~4 min（含 RST 误判） |
| 反推 XOR 密钥 | ~12 min（含一行逻辑 bug） |
| 解析映射 + 走通 v2 | ~10 min |
| APXS 解密 | ~2 min |
| 写成可复现代码 | ~15 min |

## 12. 沉淀

三条可复用的经验：

1. **AOT 调用图比反汇编好用**：aotopsy 的 `signal` 直接给出「函数 → 字符串常量」的映射，
   找密钥不用逐条读汇编。
2. **用格式反推密钥**：只要知道明文前缀（`{"` / `-----BEGIN` / magic），
   两三个字节就能把搜索空间压到可枚举。
3. **别信面板给的链接**：展示用的 URL 和客户端真实用的 URL 是两套东西，
   真值在「客户端拉的那份配置」里。
