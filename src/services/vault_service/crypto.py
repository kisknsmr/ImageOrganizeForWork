"""
鍵付きフォルダ: 鍵と暗号。

age（https://age-encryption.org）という公開の形式を使う。このアプリが壊れても、age の道具と
パスワード（または予備の鍵）があれば開ける。

しまうのに使う鍵（公開鍵）と、開くのに使う鍵（秘密の鍵）は別。だから閉じたままでも、しまうことはできる。
秘密の鍵はパスワードで包んで保存する。予備の鍵は、秘密の鍵そのもの。
"""
from __future__ import annotations

import hashlib
import os
from typing import BinaryIO, Optional

import pyrage
from pyrage import passphrase, x25519


class VaultError(Exception):
    """鍵付きフォルダの操作を続けられない。文はそのまま画面に出す。"""


class VaultClosed(VaultError):
    """開いていない（時間がたって、自動で閉じた場合も含む）。"""


class WrongKey(VaultError):
    """パスワードか予備の鍵が違う。"""


class _Hashing:
    """読み書きしながら、中身の sha256 を計算する。"""

    def __init__(self, stream: Optional[BinaryIO] = None) -> None:
        self._stream = stream
        self._hash = hashlib.sha256()

    def read(self, size: int = -1) -> bytes:
        data = self._stream.read(size)
        self._hash.update(data)
        return data

    def write(self, data: bytes) -> int:
        self._hash.update(data)
        return self._stream.write(data) if self._stream else len(data)

    def flush(self) -> None:
        if self._stream:
            self._stream.flush()

    def hexdigest(self) -> str:
        return self._hash.hexdigest()


def new_key() -> str:
    """新しい秘密の鍵。予備の鍵として見せる文字列でもある。"""
    return str(x25519.Identity.generate())


def read_key(text: str) -> x25519.Identity:
    """予備の鍵の文字列を読む。紙から打ち直すことがあるので、空白・改行・小文字も受け取る。"""
    try:
        return x25519.Identity.from_str("".join(text.split()).upper())
    except pyrage.IdentityError as exc:
        raise WrongKey("予備の鍵が正しくありません。打ちまちがいがないか確かめてください") from exc


def public_key(key: x25519.Identity) -> str:
    return str(key.to_public())


def wrap_key(key: str, password: str) -> bytes:
    """秘密の鍵をパスワードで包む。総当たりされにくいよう、わざと 1 秒ほどかかる方式。"""
    return passphrase.encrypt(key.encode(), password)


def unwrap_key(blob: bytes, password: str) -> str:
    try:
        return passphrase.decrypt(blob, password).decode()
    except pyrage.DecryptError as exc:
        raise WrongKey("パスワードが違います") from exc


def file_digest(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def digest_of_sealed(path: str, key: x25519.Identity) -> str:
    """暗号化したファイルを開いて、中身の sha256 を返す（どこにも書き出さない）。"""
    out = _Hashing()
    with open(path, "rb") as f:
        pyrage.decrypt_io(f, out, [key])
    return out.hexdigest()


def seal(source: BinaryIO, dest: str, public: str) -> str:
    """
    source を暗号化して dest に書き、読み戻して同じ中身に戻ることを確かめて、元の sha256 を返す。

    閉じている間は秘密の鍵が手元に無い。確かめるためだけの使い捨ての鍵でも開けるようにしておき、
    確かめたら捨てる（どこにも保存しない）。
    """
    check = x25519.Identity.generate()
    reader = _Hashing(source)
    try:
        with open(dest, "xb") as out:
            pyrage.encrypt_io(reader, out, [x25519.Recipient.from_str(public), check.to_public()])
            out.flush()
            os.fsync(out.fileno())
        digest = reader.hexdigest()
        if digest_of_sealed(dest, check) != digest:
            raise VaultError("暗号化した写真が、元の写真と一致しませんでした")
        return digest
    except BaseException:
        if os.path.exists(dest):
            os.remove(dest)
        raise


def unseal(source: str, dest: str, key: x25519.Identity) -> str:
    """暗号化したファイルを dest に戻して、中身の sha256 を返す。"""
    with open(source, "rb") as f, open(dest, "xb") as out:
        writer = _Hashing(out)
        pyrage.decrypt_io(f, writer, [key])
        out.flush()
        os.fsync(out.fileno())
    return writer.hexdigest()


def open_bytes(path: str, key: x25519.Identity) -> bytes:
    with open(path, "rb") as f:
        return pyrage.decrypt(f.read(), [key])
