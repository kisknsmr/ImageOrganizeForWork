"""鍵付きフォルダ: 置き場所・開け閉め・中身の一覧。"""
from __future__ import annotations

import base64
import hmac
import io
import json
import logging
import os
import secrets
import threading
import time
import uuid
from typing import Callable, Optional

import pyrage

from src.database import DatabaseManager
from src.utils import VAULT_FOLDER_NAME

from . import crypto
from .crypto import VaultClosed, VaultError, WrongKey

logger = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 8
#: この秒数さわらないと、自動で閉じる
IDLE_SECONDS = 10 * 60

_SETTING = "vault_folder"
_PUBLIC_FILE = "vault.json"
_KEY_FILE = "key.age"
_PHOTOS = "photos"
_INFO = ".info.age"
_SEALED = ".age"
_README = "このフォルダは消さないでください.txt"
_README_TEXT = """\
PhotoSortX の「鍵付きフォルダ」です。写真は暗号化されています。
このフォルダを消したり、中のファイルを動かしたりすると、写真に戻せなくなります。

ふだんは、アプリの「鍵付きフォルダ」で開いてください。

アプリが使えなくなったときは、age（https://age-encryption.org）という道具で開けます。
  予備の鍵を key.txt に保存して:  age -d -i key.txt -o photo.jpg photos/（名前）.age
  同じ名前の .info.age には、元の場所とファイル名が入っています。
"""


def _write_new(path: str, data: bytes) -> None:
    """書き終わってから本当の名前にする（途中で止まっても、壊れたファイルを残さない）。"""
    temp = f"{path}.tmp"
    with open(temp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


class Vault:
    """
    鍵付きフォルダ 1 つ。秘密の鍵は、開いている間だけメモリに持つ（ディスクには書かない）。
    """

    watch_seconds = 5.0

    def __init__(self, get_db: Callable[[], DatabaseManager], clock: Callable[[], float] = time.monotonic) -> None:
        self._get_db = get_db
        self._clock = clock
        self._lock = threading.RLock()
        self._key: Optional[pyrage.x25519.Identity] = None
        self._token = ""
        self._seen = 0.0
        self._items: dict[int, dict] = {}
        self._unreadable = 0
        self._stop_watch = threading.Event()

    # --- 置き場所 ---
    def folder(self) -> Optional[str]:
        """今ある鍵付きフォルダ。まだ無い・見つからないときは None。"""
        db = self._get_db()
        saved, root = db.get_setting(_SETTING), db.get_setting("root_path")
        for folder in (saved, os.path.join(os.path.normpath(root), VAULT_FOLDER_NAME) if root else None):
            if folder and any(os.path.isfile(os.path.join(folder, name)) for name in (_PUBLIC_FILE, _KEY_FILE)):
                if folder != saved:
                    db.set_setting(_SETTING, folder)
                return folder
        return None

    def _existing_folder(self) -> str:
        folder = self.folder()
        if folder is None:
            raise VaultError("鍵付きフォルダが見つかりません。ドライブの接続を確認してください"
                             if self._get_db().get_setting(_SETTING) else "先に鍵を作ってください")
        return folder

    def public(self) -> str:
        """しまうときに使う公開鍵。"""
        try:
            with open(os.path.join(self._existing_folder(), _PUBLIC_FILE), encoding="utf-8") as f:
                return json.load(f)["public_key"]
        except (OSError, ValueError, KeyError) as exc:
            raise VaultError("鍵付きフォルダの設定を読めません。一度開くと直ります") from exc

    # --- 開け閉め ---
    def status(self) -> dict:
        """今の状態。閉じている間は、枚数も名前も返さない。"""
        self._get_db().finish_forgetting()
        with self._lock:
            self._close_if_idle()
            if self._key is not None:
                return {"state": "open", "seconds_left": round(self._seen + IDLE_SECONDS - self._clock())}
        if self.folder():
            return {"state": "closed"}
        saved = self._get_db().get_setting(_SETTING)
        return {"state": "missing", "folder": saved} if saved else {"state": "new"}

    def setup(self, password: str, spare_key: str) -> str:
        """鍵を決めて、新しく作る。開いた状態になり、合い札（トークン）を返す。"""
        self._check_password(password)
        key = crypto.read_key(spare_key)
        db = self._get_db()
        root = db.get_setting("root_path")
        if not root or not os.path.isdir(root):
            raise VaultError("先にホームで、対象フォルダを選んでください")
        folder = os.path.join(os.path.normpath(root), VAULT_FOLDER_NAME)
        with self._lock:
            if self.folder() or (os.path.isdir(folder) and os.listdir(folder)):
                raise VaultError("鍵付きフォルダは、もうあります。上書きはしません")
            os.makedirs(os.path.join(folder, _PHOTOS), exist_ok=True)
            with open(os.path.join(folder, _README), "w", encoding="utf-8-sig", newline="\r\n") as f:
                f.write(_README_TEXT)
            self._save_key(folder, key, password)
            self._save_public(folder, key)
            db.set_setting(_SETTING, folder)
        return self._opened(folder, key)

    def open(self, password: str = "", spare_key: str = "") -> str:
        """パスワードか予備の鍵で開き、合い札（トークン）を返す。"""
        folder = self._existing_folder()
        if spare_key:
            key = crypto.read_key(spare_key)
        else:
            try:
                with open(os.path.join(folder, _KEY_FILE), "rb") as f:
                    blob = f.read()
            except OSError as exc:
                raise VaultError("鍵のファイルを読めません。予備の鍵で開いてください") from exc
            key = crypto.read_key(crypto.unwrap_key(blob, password))
        self._check_key(folder, key)
        return self._opened(folder, key)

    def close(self) -> None:
        with self._lock:
            self._stop_watch.set()
            self._key = None
            self._token = ""
            self._items = {}

    def session(self, token: str) -> "VaultSession":
        """開いている間だけ使える窓口を返す。使うたびに、自動で閉じるまでの時間を数え直す。"""
        with self._lock:
            self._close_if_idle()
            if self._key is None or not hmac.compare_digest(token.encode(), self._token.encode()):
                raise VaultClosed("鍵付きフォルダは閉じています")
            self._seen = self._clock()
            return VaultSession(self, self._existing_folder(), self._key, self._items, self._unreadable)

    def _opened(self, folder: str, key: pyrage.x25519.Identity) -> str:
        items, unreadable = self._read_items(folder, key)
        with self._lock:
            self.close()
            self._key, self._items, self._unreadable = key, items, unreadable
            self._token = secrets.token_urlsafe(24)
            self._seen = self._clock()
            self._stop_watch = threading.Event()
            threading.Thread(target=self._watch, args=(self._stop_watch,), daemon=True).start()
            return self._token

    def _watch(self, stop: threading.Event) -> None:
        """だれも見に来なくても、時間がたったら鍵をメモリから消す。"""
        while not stop.wait(self.watch_seconds):
            with self._lock:
                if not stop.is_set():
                    self._close_if_idle()

    def _close_if_idle(self) -> None:
        if self._key is not None and self._clock() - self._seen >= IDLE_SECONDS:
            self.close()

    # --- 鍵 ---
    @staticmethod
    def _check_password(password: str) -> None:
        if len(password) < MIN_PASSWORD_LENGTH:
            raise VaultError(f"パスワードは {MIN_PASSWORD_LENGTH} 文字以上にしてください")

    @staticmethod
    def _save_key(folder: str, key: pyrage.x25519.Identity, password: str) -> None:
        blob = crypto.wrap_key(str(key), password)
        if crypto.unwrap_key(blob, password) != str(key):
            raise VaultError("鍵を正しく保存できませんでした")
        _write_new(os.path.join(folder, _KEY_FILE), blob)

    @staticmethod
    def _save_public(folder: str, key: pyrage.x25519.Identity) -> None:
        data = {"version": 1, "format": "age", "public_key": crypto.public_key(key)}
        _write_new(os.path.join(folder, _PUBLIC_FILE), json.dumps(data).encode())

    def _check_key(self, folder: str, key: pyrage.x25519.Identity) -> None:
        """この鍵付きフォルダの鍵か確かめる。設定ファイルが無くなっていたら、作り直す。"""
        try:
            ok = self.public() == crypto.public_key(key)
        except VaultError:
            ok = bool(self._read_items(folder, key, only_first=True)[0])
            if ok:
                self._save_public(folder, key)
        if not ok:
            raise WrongKey("この鍵付きフォルダの鍵ではありません")

    # --- しまってある写真 ---
    @staticmethod
    def _read_items(folder: str, key: pyrage.x25519.Identity, only_first: bool = False) -> tuple[dict[int, dict], int]:
        photos = os.path.join(folder, _PHOTOS)
        infos = []
        unreadable = 0
        for name in sorted(os.listdir(photos)) if os.path.isdir(photos) else []:
            if not name.endswith(_INFO):
                continue
            try:
                info = json.loads(crypto.open_bytes(os.path.join(photos, name), key))
                infos.append({**info, "uid": name[: -len(_INFO)]})
            except (OSError, ValueError, pyrage.DecryptError):
                unreadable += 1
            if only_first:
                break
        return dict(enumerate(infos, 1)), unreadable

    def store(self, path: str, info: dict) -> str:
        """写真を暗号化して置く（元の写真には触らない）。読み戻して確かめたあと、置いた名前を返す。"""
        folder, public = os.path.join(self._existing_folder(), _PHOTOS), self.public()
        os.makedirs(folder, exist_ok=True)
        uid = uuid.uuid4().hex
        sealed, sealed_info = os.path.join(folder, uid + _SEALED), os.path.join(folder, uid + _INFO)
        try:
            with open(path, "rb") as f:
                info["sha256"] = crypto.seal(f, f"{sealed}.tmp", public)
            crypto.seal(io.BytesIO(json.dumps(info).encode()), f"{sealed_info}.tmp", public)
            os.replace(f"{sealed}.tmp", sealed)
            os.replace(f"{sealed_info}.tmp", sealed_info)
        except BaseException:
            self.discard(uid)
            raise
        return uid

    def discard(self, uid: str) -> None:
        """置いたものを取り除く（元の写真が残っているとき・戻し終わったときだけ呼ぶ）。"""
        folder = os.path.join(self._existing_folder(), _PHOTOS)
        for name in (uid + _INFO, uid + _SEALED):
            for path in (os.path.join(folder, name), os.path.join(folder, f"{name}.tmp")):
                if os.path.exists(path):
                    os.remove(path)

    def remember(self, uid: str, info: dict) -> None:
        """開いている間にしまった写真を、一覧に足す。"""
        with self._lock:
            if self._key is not None:
                self._items[max(self._items, default=0) + 1] = {**info, "uid": uid}


class VaultSession:
    """開いている間の、写真の出し入れ。途中で閉じても、始めた処理は最後まで続けられる。"""

    def __init__(self, vault: Vault, folder: str, key: pyrage.x25519.Identity, items: dict[int, dict],
                 unreadable: int) -> None:
        self._vault = vault
        self._folder = folder
        self._key = key
        self._items = items
        self.unreadable = unreadable

    def items(self) -> list[dict]:
        """画面に出す一覧（撮影日の新しい順）。"""
        shown = ("filename", "path", "size", "mtime", "taken_at", "content_type")
        infos = sorted(self._items.items(), key=lambda item: item[1].get("taken_at") or item[1]["mtime"], reverse=True)
        return [{"id": n, **{key: info.get(key) for key in shown}} for n, info in infos]

    def info(self, item_id: int) -> dict:
        try:
            return self._items[item_id]
        except KeyError:
            raise VaultError("その写真は、もう鍵付きフォルダにありません") from None

    def thumbnail(self, item_id: int) -> Optional[bytes]:
        thumb = self.info(item_id).get("thumbnail")
        return base64.b64decode(thumb) if thumb else None

    def read(self, item_id: int) -> bytes:
        return crypto.open_bytes(self._sealed(item_id), self._key)

    def unseal_to(self, item_id: int, dest: str) -> str:
        return crypto.unseal(self._sealed(item_id), dest, self._key)

    def forget(self, item_id: int) -> None:
        """元の場所へ戻し終わった写真を、鍵付きフォルダから取り除く。"""
        self._vault.discard(self.info(item_id)["uid"])
        self._items.pop(item_id, None)

    def change_password(self, password: str) -> None:
        self._vault._check_password(password)
        self._vault._save_key(self._folder, self._key, password)

    def _sealed(self, item_id: int) -> str:
        return os.path.join(self._folder, _PHOTOS, self.info(item_id)["uid"] + _SEALED)
