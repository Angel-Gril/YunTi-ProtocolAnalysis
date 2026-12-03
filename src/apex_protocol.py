#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
apex_protocol.py — APXS / apex-sub 信封的结构层实现

本模块只做两件事：
  1. **结构解析**：不依赖任何密钥，判断一段字节是不是 APXS 信封、长度关系是否自洽；
  2. **密码学运算**：调用 `cryptography` 完成 CTR 解密 / GCM tag 校验 / Ed25519 验签。

⚠️ 本项目**未取得本 ODM 的真实信封**，因此：
   - 结构层可直接使用；
   - 密码学层需要真实的 k1/k2（见 docs/07 §5 的校验式搜索）。

参考格式来自 FlyBird-ProtocolAnalysis（MIT）的公开结论，仅作为**先验**：

    偏移        长度   内容
    [0:4]       4     "APXS"
    [4]         1     版本 = 0x02
    [5:9]       4     BE u32 aesKeyID
    [9:13]      4     BE u32 signKeyID
    [13:25]     12    nonce
    [25:L-80]   n     密文
    [L-80:L-64] 16    GCM tag
    [L-64:L]    64    Ed25519 签名
"""

from __future__ import annotations

import binascii
import struct
from dataclasses import asdict, dataclass

MAGIC = b"APXS"
AAD_PREFIX = b"apex-sub-v2\x00"          # 注意结尾 NUL
SIGN_PREFIX = b"apex-sub-sign-v2\x00"    # 注意结尾 NUL

# 厂商 OpenWrt 文档（SECURE-OPENWRT.md）明确写了两种签名前缀：
#   "apex-sub-sign-v2"   —— 国际/标准线
#   "apex-sub-sign-c1"   —— 另一条线（推测为区域变体）
# 实测内核里两者都存在，验签时应当都试。
SIGN_PREFIXES = (b"apex-sub-sign-v2\x00", b"apex-sub-sign-c1\x00")

# ------------------------------------------------------------------ 密钥候选
#
# 来源：libapp.so（Dart AOT 快照）的字符串池，取「43 字符 base64 + '='」的常量。
# 交叉验证：Android(arm64) 与 Linux(x86_64) 两个构建中**完全一致**，
#           说明是品牌级内置常量，而非某次构建的产物。
# 数量：恰好 3 个 —— 与该家族已知的「AES 密钥 / 订阅签名公钥 / 配置签名公钥」
#       三元组吻合（对照 FlyBird 的 k1/k2/k3）。
#
# ⚠️ 未验证：本项目未取得真实信封，无法用 GCM tag 或 Ed25519 验签确认角色。
#    拿到信封后用 `apxs_decrypt.py --search <libapp.so>` 或 `try_candidates()`
#    让密码学自己回答。
CANDIDATE_KEYS = [
    "AsqcAn4c/h5ShuOenrpGIRjQwB66xkmbfDWayWf24Eo=",   # → 02ca9c02…6e04a
    "NUHGZhNSmlpQU6BCZkSC8dNxX0iU7m2pt02yvsGQoaE=",   # → 3541c666…0a1a1
    "WARPkU2e1DJFP7OJ3Je6lIYMsR1IkPrhdyHaa5W04cA=",   # → 58044f91…4e1c0
]

HEADER_LEN = 25
TAG_LEN = 16
SIG_LEN = 64
NONCE_LEN = 12

# 待验证：本 ODM 的密钥（占位，勿当作真值）
KEY_AES = None      # bytes, 32
KEY_SIGN = None     # bytes, 32 (Ed25519 public)


@dataclass
class Envelope:
    magic: bytes
    version: int
    aes_key_id: int
    sign_key_id: int
    nonce: bytes
    ciphertext: bytes
    tag: bytes
    signature: bytes

    @property
    def total_len(self) -> int:
        return HEADER_LEN + len(self.ciphertext) + TAG_LEN + SIG_LEN

    def signed_region(self) -> bytes:
        """被签名覆盖的字节：header + 密文。"""
        return (MAGIC + bytes([self.version])
                + struct.pack(">I", self.aes_key_id)
                + struct.pack(">I", self.sign_key_id)
                + self.nonce + self.ciphertext)

    def aad(self) -> bytes:
        return AAD_PREFIX + (MAGIC + bytes([self.version])
                             + struct.pack(">I", self.aes_key_id)
                             + struct.pack(">I", self.sign_key_id)
                             + self.nonce)


def looks_like_envelope(blob: bytes) -> bool:
    return len(blob) > HEADER_LEN + TAG_LEN + SIG_LEN and blob[:4] == MAGIC


def parse(blob: bytes) -> Envelope:
    if not looks_like_envelope(blob):
        raise ValueError("not an APXS envelope (bad magic or too short)")

    body = blob[:-SIG_LEN]
    sig = blob[-SIG_LEN:]
    tag = body[-TAG_LEN:]
    core = body[:-TAG_LEN]
    ct = core[HEADER_LEN:]

    return Envelope(
        magic=core[0:4],
        version=core[4],
        aes_key_id=struct.unpack(">I", core[5:9])[0],
        sign_key_id=struct.unpack(">I", core[9:13])[0],
        nonce=core[13:25],
        ciphertext=ct,
        tag=tag,
        signature=sig,
    )


def inspect(blob: bytes) -> dict:
    """结构体检：不解密，只回答「是不是、对不对」。"""
    info: dict = {"magic": blob[:4].hex(), "is_apxs": looks_like_envelope(blob),
                  "size": len(blob)}
    if not info["is_apxs"]:
        return info
    env = parse(blob)
    d = asdict(env)
    for k in ("magic", "nonce", "tag", "signature"):
        d[k] = d[k].hex()
    d.update({
        "ct_len": len(env.ciphertext),
        "nonce_len": len(env.nonce),
        "tag_len": len(env.tag),
        "sig_len": len(env.signature),
        "consistent": env.total_len == len(blob),
        "signed_region_len": len(env.signed_region()),
        "aad_len": len(env.aad()),
    })
    d.pop("ciphertext", None)
    info.update(d)
    return info


# ------------------------------------------------------------------ 密码学

def _require_crypto():
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes  # noqa: F401
        return True
    except Exception:
        return False


def decrypt_ctr(blob: bytes, key: bytes) -> bytes:
    """AES-256-CTR 解密。计数器 = nonce ‖ 0x00000002（大端）。"""
    if not _require_crypto():
        raise RuntimeError("需要 `pip install cryptography`")
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    env = parse(blob)
    counter = env.nonce + b"\x00\x00\x00\x02"
    cipher = Cipher(algorithms.AES(key), modes.CTR(counter))
    dec = cipher.decryptor()
    return dec.update(env.ciphertext) + dec.finalize()


def verify_tag(blob: bytes, key: bytes) -> bool:
    """校验 GCM tag（AAD = 'apex-sub-v2\\0' + body[0:25]）。"""
    if not _require_crypto():
        raise RuntimeError("需要 `pip install cryptography`")
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    env = parse(blob)
    try:
        AESGCM(key).decrypt(env.nonce, env.ciphertext + env.tag, env.aad())
        return True
    except Exception:
        return False


def verify_signature(blob: bytes, pub: bytes) -> bool:
    """Ed25519 验签（签名覆盖 header + 密文）。"""
    if not _require_crypto():
        raise RuntimeError("需要 `pip install cryptography`")
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    env = parse(blob)
    try:
        Ed25519PublicKey.from_public_bytes(pub).verify(env.signature, env.signed_region())
        return True
    except InvalidSignature:
        return False


# ------------------------------------------------------------------ 校验式搜索

def search_aes_key(blob: bytes, candidates) -> bytes | None:
    """给一批 32 字节候选，用 GCM tag 反查真正的 AES 密钥。

    这是拿到真信封后的第一步（比盲猜 AAD 高效得多）。
    """
    for key in candidates:
        if len(key) != 32:
            continue
        try:
            if verify_tag(blob, key):
                return key
        except Exception:
            continue
    return None


def search_sign_key(blob: bytes, candidates) -> bytes | None:
    for pub in candidates:
        if len(pub) != 32:
            continue
        try:
            if verify_signature(blob, pub):
                return pub
        except Exception:
            continue
    return None


def try_candidates(blob: bytes) -> dict:
    """把三个内置候选逐个当作 AES 密钥试 GCM tag，一次性判定角色。

    返回 {"aes_key": <b64 or None>, "aes_role_index": 0|1|2|None}
    """
    import base64

    out = {"aes_key": None, "aes_role_index": None, "detail": []}
    for idx, b64 in enumerate(CANDIDATE_KEYS):
        key = base64.b64decode(b64)
        try:
            ok = verify_tag(blob, key)
        except Exception as exc:                  # noqa: BLE001
            out["detail"].append((idx, f"err:{exc}"))
            continue
        out["detail"].append((idx, "tag-ok" if ok else "tag-bad"))
        if ok:
            out["aes_key"] = b64
            out["aes_role_index"] = idx
            break
    return out


def signature_prefix_candidates() -> tuple[bytes, bytes]:
    return SIGN_PREFIXES


def find_32b_constants(path: str, min_len: int = 32) -> list[bytes]:
    """从二进制里粗提 32 字节候选常量（base64 解码后）。"""
    import base64
    import re

    with open(path, "rb") as f:
        data = f.read()

    out: list[bytes] = []
    # base64 形态（44 字符，常见于密钥常量）
    for m in re.finditer(rb"[A-Za-z0-9+/]{43}=", data):
        try:
            raw = base64.b64decode(m.group())
            if len(raw) == min_len:
                out.append(raw)
        except Exception:
            pass
    # 原始 32 字节（连续高熵段）
    return out


if __name__ == "__main__":
    import sys

    blob = open(sys.argv[1], "rb").read() if len(sys.argv) > 1 else b""
    print(inspect(blob) if blob else "usage: apex_protocol.py <envelope.bin>")
