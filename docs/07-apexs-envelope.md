# 07 · APXS / apex-sub 信封：静态证据与结构推断

> ⚠️ **状态：未完成字节级验证。** 本篇只陈述**能从静态样本确证**的部分，
> 推断部分明确标注为「推断」，不作为结论使用。

## 1. 确证的证据

在 `libapp.so`（Dart AOT 快照）的字符串池中检出：

| 常量 | 出现次数 | 含义 |
|---|---|---|
| `APXS` | 2 | 信封魔数 |
| `apex-sub` | 4 | 订阅信封命名空间 |
| `apex-sub-v2` | 1 | 信封版本标识 |
| `apex-sub-sign` | 2 | 签名前缀 |
| `ua.net` | 1 | UA 模板（`ua.net.1ytclient.app.apex`） |

伴随的错误文案（Dart 侧异常字符串）：

```text
Subscription AES/signature keys are missing or invalid
Subscription signature rejected
Configuration signature invalid
bad signature length
no signature (transition)
```

**推论（强）**：客户端在解密订阅之前会先做**密钥装载**与**签名校验**，
两者都有独立的失败分支。这与 FlyBird 记录的「AES 密钥 k1 + Ed25519 公钥 k2」双密钥模型完全对应。

## 2. 与 FlyBird 已知格式的对照

FlyBird 已验证的 APXS v2 布局（来自公开仓库 [docs/04](https://github.com/Angel-Gril/FlyBird-ProtocolAnalysis)）：

```text
偏移        长度   内容
[0:4]       4     "APXS"
[4]         1     版本 = 0x02
[5:9]       4     BE u32 aesKeyID
[9:13]      4     BE u32 signKeyID
[13:25]     12    nonce
[25:L-80]   n     AES-256-CTR 密文（计数器 nonce‖0x00000002）
[L-80:L-64] 16    AES-GCM tag
[L-64:L]    64    Ed25519 签名

签名 = Ed25519(k2, "apex-sub-sign-v2\0" ‖ body[0:L-64])
AAD  = "apex-sub-v2\0" ‖ body[0:25]      # 37 B
```

本项目**未取得真实信封**，因此无法验证：

- 本 ODM 的 `aesKeyID` / `signKeyID` 是否仍为 `1`；
- AAD 前缀是否仍为 `apex-sub-v2\0`（37 字节）；
- 签名前缀是否仍带结尾 NUL（FlyBird 在这里踩过坑：2500+ 种 AAD 全失败）。

## 3. 结构解析器（可运行，容错）

`src/apex_protocol.py` 实现了**结构级**解析与一致性断言，
在没有密钥的情况下也能回答「这是不是一个 APXS 信封」：

```python
from src.apex_protocol import inspect

info = inspect(open("sub.bin","rb").read())
print(info)
# {'magic':'APXS','version':2,'aes_key_id':1,'sign_key_id':1,
#  'nonce_len':12,'ct_len':35068,'tag_len':16,'sig_len':64,'consistent':True}
```

`consistent=True` 表示长度关系自洽（`25 + ct + 16 + 64 == L`），
这是判断「服务端已切到新格式」的第一道筛子。

## 4. 密钥从哪来（三条路）

| 路线 | 做法 | 成本 | 状态 |
|---|---|---|---|
| **静态提取** | 在 `libapp.so` 里找 32 字节常量 + base64 串 | 低 | 🟡 未命中（可能被 Dart 常量池拆分/异或） |
| **运行时 dump** | Frida hook 解密函数，抓 k1/k2 | 中 | 未做（无真信封，做了也无从验证） |
| **纯协议** | 复刻登录 + 订阅请求，本地解密 | 低 | ❌ 卡在源站 520 |

**为什么现在不做运行时 dump**：没有真信封，抓到密钥也无法验证是否正确；
反过来，一旦源站恢复、拿到一个真信封，静态提取的成功率会高得多
（可以直接用 tag/签名做**校验式搜索**：遍历候选 32 字节常量，试解密看 GCM tag 是否通过）。

## 5. 校验式搜索（源站恢复后的第一步）

```python
# 伪代码：不依赖"找到的是不是密钥"，直接让密码学验证
candidates = extract_32b_constants("libapp.so")        # 约数百个
for k in candidates:
    if gcm_tag_ok(k, nonce, ct, aad="apex-sub-v2\0" + body[:25], tag):
        print("AES key =", k)
for pub in extract_32b_constants("libapp.so"):
    if ed25519_verify(pub, "apex-sub-sign-v2\0" + body[:-64], sig):
        print("Ed25519 pub =", pub)
```

这是本项目推荐的路线：**先有信封，再搜密钥**，
而不是先猜密钥再看信封——后者在 2500+ 种参数组合下几乎必然失败（FlyBird 的教训）。

## 6. 如果信封其实是明文

另一种可能：本 ODM 为了降低客户端成本，订阅直接返回 **base64 的 URI 列表**
（`vless://…` / `anytls://…`）或 **Clash YAML**，信封只用于「配置」而非「订阅」。

判据：

```python
import base64, yaml
raw = open("sub.bin","rb").read()
if raw[:4] == b"APXS":        print("→ 信封")
elif b"proxies:" in raw[:200]: print("→ 明文 YAML")
else:
    try: print("→ base64，解出：", base64.b64decode(raw + b"==")[:80])
    except Exception: print("→ 未知格式")
```

`src/extract_nodes.py` 已内置这套格式嗅探，三种形态都能吃。

## 7. 小结

| 问题 | 答案 |
|---|---|
| 是不是 Apex 家族的信封？ | **是**（常量级证据充分） |
| 具体参数与密钥？ | **未知**（缺真信封） |
| 能否提前写解密器？ | 能写**结构解析器**，解密器需密钥 |
| 最快拿到答案的路径？ | 等源站恢复 → 抓一个信封 → 校验式搜索 |
