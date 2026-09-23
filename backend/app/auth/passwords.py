"""密码哈希：hashlib.scrypt + 16 字节随机盐，存成 `scrypt$<盐 hex>$<哈希 hex>`。

参数固定为 n=2**14, r=8, p=1（约 16 MB 内存、本机几十毫秒一次）；将来要调参数时
在格式里加一段参数即可，verify 遇到不认识的格式一律返回 False。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

_N, _R, _P, _DKLEN = 2**14, 8, 1, 32


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN, maxmem=64 * 1024 * 1024)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${salt.hex()}${_scrypt(password, salt).hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, salt_hex, hash_hex = stored.split("$")
        if algo != "scrypt":
            return False
        want = bytes.fromhex(hash_hex)
        got = _scrypt(password, bytes.fromhex(salt_hex))
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(got, want)
