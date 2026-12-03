# 07 · APXS / apex-sub 信封：证据、厂商文档与密钥候选

> **状态**：结构层已确定，**密钥候选已提取**（3 个、跨平台一致），
> 但仍缺**真信封**做密码学验证。本篇把「已证实的」「厂商自己说的」「推测的」严格分开。

## 1. 已证实（静态证据）

`libapp.so`（Dart AOT 快照）字符串池：

| 常量 | Android | Linux | 含义 |
|---|---|---|---|
| `APXS` | ×2 | ×2 | 信封魔数 |
| `apex-sub` | ×4 | ×4 | 命名空间 |
| `apex-sub-v2` | ×1 | ×1 | 信封版本标识 |
| `apex-sub-sign` | ×2 | ×2 | 签名前缀族 |

错误文案（说明存在**独立的验签分支**）：

```text
APXS v2 encrypted subscription required
Subscription AES/signature keys are missing or invalid
Subscription signature rejected
Configuration signature invalid
bad signature length
```

内核二进制 `ApexCore` / OpenWrt core 里还有：

```text
apex-sub-sign-v2.
apex-sub-sign-c1.
```

→ **两种签名前缀**并存，验签时必须都试。

## 2. 厂商自己说的（OpenWrt 包内文档）

`usr/share/doc/apex-ua-net-*/SECURE-OPENWRT.md` 原文（节选）：

> **APXS v2 wire format is byte-for-byte compatible with the Flutter client:
> Ed25519 verification precedes AES-256-GCM authentication/decryption.**
> Reject old XOR/plaintext feeds, wrong IDs, modified signatures/tags, oversized data.

> **OSS retains its existing signed JSON or Base64/XOR wrapper for compatibility;
> the Ed25519 OSS signature is mandatory.** This wrapper is distinct from APXS.

> Every refresh downloads signed OSS with `t=<Unix milliseconds>` and no-cache headers.

> The subscription mapping key is `/api/v1/client/subscribe?token=`.
> Subscription-only mappings may have one empty query parameter such as
> `/v2/feed/download?ticket=&mode=secure`; fill it with the latest token.

这三段直接给出了三个结论：

| # | 结论 | 影响 |
|---|---|---|
| 1 | 算法是 **AES-256-GCM**（不是纯 CTR） | FlyBird 的「CTR 数据段 + GCM tag」是同一族但实现细节不同，不能照搬 |
| 2 | 验签**先于**解密 | 没有公钥就无法走到解密分支 |
| 3 | OSS 配置有自己的 **Ed25519 签名**，与订阅信封**不同**一套 | 即使拿到 OSS 配置，也要单独的配置公钥 |

## 3. 密钥候选（本次新增，未验证）

`libapp.so` 里「43 字符 base64 + `=`」的常量只有 **3 个**，
且 Android(arm64) 与 Linux(x86_64) 两个构建**完全一致**：

```text
AsqcAn4c/h5ShuOenrpGIRjQwB66xkmbfDWayWf24Eo=   → 02ca9c027e1cfe1e5286e39e9eba462118d0c01ebac6499b7c359ac967f6e04a
NUHGZhNSmlpQU6BCZkSC8dNxX0iU7m2pt02yvsGQoaE=   → 3541c66613529a5a5053a042664482f1d3715f4894ee6da9b74db2bec190a1a1
WARPkU2e1DJFP7OJ3Je6lIYMsR1IkPrhdyHaa5W04cA=   → 58044f914d9ed432453fb389dc97ba94860cb11d4890fae17721da6b95b4e1c0
```

为什么判定是这套三元组：

| 依据 | 说明 |
|---|---|
| 数量恰好 3 | 与已知角色（AES / 订阅签名公钥 / 配置签名公钥）一一对应 |
| 跨平台一致 | 是**品牌级**常量，不是某次构建临时生成 |
| 与其他 base64 分离 | 其余 base64 都是库表数据（字体、规则），只有这 3 个是孤立 43+1 字符 |
| 与 FlyBird 不同值 | 说明每个 ODM 独立下发，不能复用 |

**但角色未定**：三者的角色只能靠密码学验证来敲定
（把某个当 AES 密钥算 GCM tag，通过即为 k1）。

`src/apex_protocol.py` 的 `try_candidates()` 就是干这个的：

```python
from apex_protocol import try_candidates
print(try_candidates(open("sub.bin","rb").read()))
# {'aes_key': 'Asqc…', 'aes_role_index': 0, 'detail': [(0,'tag-ok')]}
```

## 4. 与 FlyBird 已知格式的对照

| 项 | FlyBird（公开结论） | 本 ODM（厂商文档） |
|---|---|---|
| 魔数 | `APXS` | `APXS` ✅ |
| 版本 | `0x02` | v2 ✅ |
| 加密 | AES-256-CTR 数据段 + GCM tag | **AES-256-GCM**（整体 AEAD） |
| 签名 | Ed25519，前缀 `apex-sub-sign-v2\0` | Ed25519，前缀 **v2 或 c1** |
| AAD | `apex-sub-v2\0` + body[0:25] | 未公开，需实测 |
| 密钥来源 | 内置常量 k1/k2 | 内置常量（本篇 3 个候选） |

结论：**同族不同代**。FlyBird 的结论能当先验，但 AAD 与加密模式必须实测。

## 5. 结构解析器（可直接跑）

```python
from src.apex_protocol import inspect

info = inspect(open("sub.bin","rb").read())
# {'magic':'41505853','is_apxs':True,'version':2,'aes_key_id':1,'sign_key_id':1,
#  'nonce_len':12,'ct_len':35068,'tag_len':16,'sig_len':64,'consistent':True,
#  'signed_region_len':35093,'aad_len':37,'size':35173}
```

`consistent=True` 表示 `25 + ct + 16 + 64 == L` 自洽 —— 这是判断
「服务端是否切了新格式」的第一道筛子，**不需要任何密钥**。

## 6. 拿到真信封后的执行顺序

```text
① inspect()                    结构自洽？
② try_candidates()             三个内置常量里哪个是 AES（GCM tag 通过即定）
③ verify_signature() ×2 前缀    v2 / c1 哪个对
④ decrypt_gcm()                解出明文，看是不是 YAML
⑤ 失败分支                     tag 不过 → AAD 不对；签名不过 → 公钥不对
```

第 ⑤ 步是关键经验（FlyBird 在这里卡了很久）：
**tag 失败优先怀疑 AAD，签名失败优先怀疑前缀与公钥**，不要一上来就怀疑密钥。

## 7. 如果信封其实是明文

另一种可能：本 ODM 对某些客户端返回 **base64 的 URI 列表**或 **Clash YAML**。
`src/extract_nodes.py` 已内置四态嗅探（APXS / YAML / base64 / URI），三种都能吃。

```python
from extract_nodes import extract
kind, nodes, note = extract(open("sub.bin","rb").read())
# kind ∈ {apxs, yaml, base64, uri-list, unknown}
```
