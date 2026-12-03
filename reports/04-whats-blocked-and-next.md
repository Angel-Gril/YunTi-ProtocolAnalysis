# 报告 04 · 卡点清单与下一步

## 1. 一张图看清卡在哪

```text
┌─────────────── 控制面（全通） ───────────────┐
│  登录 ✅ → 用户信息 ✅ → 令牌 ✅ → 节点名 ✅  │
└──────────────────────┬──────────────────────┘
                       │  subscribe_url
                       ▼
              ┌─────────────────┐
              │  订阅源站 520   │  ◄── 卡点 1（外部，不可控）
              └────────┬────────┘
                       │
        ┌──────────────┴───────────────┐
        ▼                              ▼
┌────────────────┐            ┌──────────────────┐
│ 远程配置 404   │            │ 客户端 hook       │
│ ◄── 卡点 2     │            │ ◄── 依赖卡点 1    │
└────────────────┘            └──────────────────┘
```

## 2. 卡点明细

### 卡点 1 · 订阅源站不可用

| 项 | 内容 |
|---|---|
| 表现 | CF 520（443/80）、521（备用端口） |
| 影响 | 拿不到节点凭据、拿不到真信封 |
| 可控性 | **不可控**（服务端运维问题） |
| 对策 | 低频轮询等待恢复；或换用其他来源 |

### 卡点 2 · 远程配置 404

| 项 | 内容 |
|---|---|
| 表现 | 5 个 CDN 端点全部 404（含正确 UA/IPv6/路径变体） |
| 影响 | 拿不到「域名池」，无法走客户端路线绕开卡点 1 |
| 可控性 | **部分可控**（若为 mTLS 门禁，可从客户端导出证书） |
| 对策 | 见 §3 的 P2 / P3 |

### 卡点 3 · APXS 密钥

| 项 | 内容 |
|---|---|
| 表现 | 常量已定位，密钥未提取 |
| 影响 | 即使拿到信封也无法解密 |
| 可控性 | **可控**（静态或运行时） |
| 对策 | 拿到真信封后做「校验式搜索」（见 [docs/07 §5](../docs/07-apexs-envelope.md)） |

## 3. 下一步（按性价比排序）

### P0 · 等待并自动捕获

```bash
python3 tools/sub_probe.py --token T_xxx --watch --interval 300 --on-success ./capture.sh
```

一旦 200，立即保存原始字节 + 响应头，这是后续一切的前提。
**成本 0，收益最高。**

### P1 · 试 Windows 客户端

面板同时分发 `yytapp-speed.exe`（Inno Setup 打包）。
桌面端常见差异：

- 可能不强制 mTLS（证书目录不同）；
- 可能有本地缓存的配置/节点文件；
- 可能把域名池写进注册表或 `%APPDATA%`。

```powershell
# 静默解包（不改系统）
yytapp-speed.exe /VERYSILENT /DIR=C:\lab\yyt /NOICONS
```

拿到安装目录后重点看：

```text
resources\app\...\config.yaml
resources\cer\*.pem            ← 若存在，就是 mTLS 门禁的钥匙
%APPDATA%\<app>\*.json
```

### P2 · 真机 + Frida（穿透卡点 2）

思路：不改逻辑，只观察。

```javascript
// 挂在远程配置解码函数上，dump 解码后的 JSON（域名池明文）
Java.perform(() => { /* Flutter 需走 Dart 侧，见下 */ });

// Flutter AOT 的可行做法：hook 网络层
// 1) hook libflutter 的 socket 写（拿到明文请求/响应）
// 2) 或 hook libgojni 的 TLS 写
Interceptor.attach(Module.findExportByName("libc.so", "send"), {
  onEnter(args) {
    const len = args[2].toInt32();
    if (len > 200 && len < 200000) {
      const buf = Memory.readByteArray(args[1], Math.min(len, 4096));
      console.log(hexdump(buf, { length: Math.min(len, 256) }));
    }
  }
});
```

判据：出现 `1yt_apexv2.json` 的**响应体**即成功。

### P3 · 客户端证书导出（穿透卡点 2 的另一条路）

```text
Android: /data/data/<pkg>/files/cer/  （需 root 或 run-as）
Windows: <install>\resources\cer\
macOS:   ~/Library/Application Support/<app>/cer/
```

若找到 `*.pem`/`*.p12`，用 `curl --cert/--key` 重放远程配置请求：

```bash
curl --cert client.crt --key client.key \
     https://apisa-ax.cnossfile.com/apos/1yt_apexv2.json
```

### P4 · 校验式搜索（穿透卡点 3）

前提：已有一个真信封。

```python
# 详见 docs/07 §5
for k in extract_32b_constants("libapp.so"):
    if gcm_tag_ok(k, nonce, ct, aad, tag): print("k1 =", k)
```

## 4. 不建议做的事

| 动作 | 原因 |
|---|---|
| 爆破订阅令牌 | 190 bit 熵，且属未授权访问 |
| 压测 `showserverlist` | 每次会实时探测 76 个后端，代价极高 |
| patch `libapp.so` 解锁 VIP | 服务端才是计费权威，patch 只会让客户端算错账 |
| 反复重登面板 | 每次都会顶掉 session，把自己锁在门外 |

## 5. 结论

> 本次交付的是**控制面的完整测绘** + **数据面的完整排障**。
> 数据面拿不到，不是因为技术不够，是因为对面没有数据可给。
>
> 这套工具链的价值在于：**源站恢复的那一刻，一条命令就能出 YAML。**
