"""鍵付きフォルダのテスト。写真を失わないこと・跡を残さないこと・閉じている間は見えないことを確かめる。"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

import pyrage
from fastapi.testclient import TestClient
from PIL import Image

from src.api import state
from src.api_server import app
from src.database import DatabaseManager
from src.services import vault_service
from src.services.preprocess_service import collect_targets
from src.services.scan_analyze_service import run_scan
from src.services.vault_service import Vault, VaultClosed, VaultError, WrongKey, crypto, photos

PASSWORD = "ひみつの合言葉8"


def fast_wrap(key: str, password: str) -> bytes:
    """本物は、総当たりを防ぐために 1 回 1 秒以上かかる。鍵そのものの試験以外では省く。"""
    return json.dumps([key, password]).encode()


def fast_unwrap(blob: bytes, password: str) -> str:
    key, right = json.loads(blob)
    if password != right:
        raise WrongKey("パスワードが違います")
    return key


class VaultTestCase(unittest.TestCase):
    fast = True

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "library")
        os.makedirs(self.root)
        self.db = DatabaseManager(os.path.join(self.tmp.name, "test.db"))
        self.addCleanup(self.db.close)
        self.db.set_setting("root_path", self.root)
        if self.fast:
            for name, fake in (("wrap_key", fast_wrap), ("unwrap_key", fast_unwrap)):
                patcher = mock.patch.object(crypto, name, fake)
                patcher.start()
                self.addCleanup(patcher.stop)
        self.now = 1000.0
        self.vault = Vault(lambda: self.db, clock=lambda: self.now)
        self.addCleanup(self.vault.close)
        self.count = 0

    # --- 道具 ---
    def make(self) -> str:
        """鍵を作って、開いた状態にする。予備の鍵を返す"""
        self.spare = crypto.new_key()
        self.token = self.vault.setup(PASSWORD, self.spare)
        return self.spare

    def add(self, *folders: str, name: str = "", color=None) -> int:
        self.count += 1
        path = os.path.join(self.root, *folders, name or f"secret_{self.count:03d}.jpg")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        Image.new("RGB", (64, 48), color or (self.count * 7 % 256, 40, 90)).save(path, "JPEG")
        os.utime(path, (1_600_000_000 + self.count, 1_600_000_000 + self.count))
        st = os.stat(path)
        self.db.insert_file(path, st.st_size, st.st_mtime)
        fid = self.db.get_file_id_by_path(path)
        self.db.save_thumbnail(fid, f"縮小画像{fid}".encode())
        self.db.save_file_exif_batch([(fid, 1_600_000_000.0, "exif", 35.0, 135.0)])
        self.db.save_embeddings_batch([(fid, "m", 2, b"\0" * 8)])
        self.db.record_move_history("b1", [(fid, path, path, "x")])
        return fid

    def path(self, fid: int) -> str:
        return self.db.get_file_by_id(fid)["path"]

    def put(self, *ids: int) -> dict:
        return vault_service.put_photos(self.vault, self.db, list(ids))

    def restore(self, *ids: int) -> dict:
        return vault_service.restore_photos(self.vault.session(self.token), self.db, list(ids))

    def items(self) -> list[dict]:
        return self.vault.session(self.token).items()

    def locked_files(self) -> list[str]:
        folder = os.path.join(self.root, vault_service.VAULT_FOLDER_NAME, "photos")
        return sorted(os.listdir(folder))

    def leftovers(self) -> list[str]:
        return [f for d, _s, files in os.walk(self.root) for f in files if f.endswith(".tmp")]


class TestKeys(VaultTestCase):
    fast = False

    def test_password_spare_key_and_password_change(self) -> None:
        spare = self.make()
        self.vault.close()
        with self.assertRaises(WrongKey):
            self.vault.open(password="ちがう合言葉")
        self.assertEqual(self.vault.status()["state"], "closed")
        self.vault.open(password=PASSWORD)
        self.assertEqual(self.vault.status()["state"], "open")
        self.vault.close()

        # パスワードを忘れたら、予備の鍵で開いて、決め直す（紙から打つので、空白や小文字も受け取る）
        token = self.vault.open(spare_key=f"  {spare.lower()}\n")
        self.vault.session(token).change_password("新しい合言葉です")
        self.vault.close()
        with self.assertRaises(WrongKey):
            self.vault.open(password=PASSWORD)
        self.vault.open(password="新しい合言葉です")

    def test_photos_can_be_opened_without_this_app(self) -> None:
        """アプリが壊れても、age という公開の形式の道具と、パスワードか予備の鍵で開ける。"""
        fid = self.add("a")
        with open(self.path(fid), "rb") as f:
            original = f.read()
        spare = self.make()
        self.put(fid)
        folder = os.path.join(self.root, vault_service.VAULT_FOLDER_NAME)
        with open(os.path.join(folder, "key.age"), "rb") as f:
            self.assertEqual(pyrage.passphrase.decrypt(f.read(), PASSWORD).decode().strip(), spare)
        photo = next(n for n in self.locked_files() if not n.endswith(".info.age"))
        with open(os.path.join(folder, "photos", photo), "rb") as f:
            self.assertEqual(pyrage.decrypt(f.read(), [pyrage.x25519.Identity.from_str(spare)]), original)


class TestSetup(VaultTestCase):
    def test_short_password_and_broken_key_are_refused(self) -> None:
        with self.assertRaises(VaultError):
            self.vault.setup("短い", crypto.new_key())
        with self.assertRaises(VaultError):
            self.vault.setup(PASSWORD, "AGE-SECRET-KEY-1XXXX")
        self.assertEqual(self.vault.status()["state"], "new")
        self.assertFalse(os.path.exists(os.path.join(self.root, vault_service.VAULT_FOLDER_NAME)))

    def test_never_replaces_an_existing_one(self) -> None:
        self.make()
        self.put(self.add("a"))
        with self.assertRaises(VaultError):
            self.vault.setup(PASSWORD, crypto.new_key())
        # 記録を全部消しても、フォルダにあるものを見つける
        self.db.set_setting("vault_folder", "")
        self.vault.close()
        self.assertEqual(self.vault.status()["state"], "closed")
        self.vault.open(password=PASSWORD)

    def test_says_missing_when_the_folder_is_not_there(self) -> None:
        """外付けドライブが外れているときに「まだ作っていない」と出すと、作り直してしまう。"""
        self.make()
        self.vault.close()
        shutil.rmtree(os.path.join(self.root, vault_service.VAULT_FOLDER_NAME))
        self.assertEqual(self.vault.status()["state"], "missing")
        fid = self.add("a")
        with self.assertRaises(VaultError):
            self.put(fid)
        self.assertTrue(os.path.exists(self.path(fid)))


class TestPut(VaultTestCase):
    def test_put_while_closed_and_restore_gives_back_the_same_photo(self) -> None:
        fid = self.add("旅行", name="みせない.jpg")
        self.db.update_triage_status(fid, "keep")
        path = self.path(fid)
        with open(path, "rb") as f:
            original = f.read()
        mtime = os.path.getmtime(path)
        self.make()
        self.vault.close()

        result = self.put(fid)
        self.assertEqual((result["done"], result["failed"]), (1, []))
        self.assertFalse(os.path.exists(path))

        self.token = self.vault.open(password=PASSWORD)
        (item,) = self.items()
        self.assertEqual((item["filename"], item["path"]), ("みせない.jpg", path))
        self.assertEqual(self.vault.session(self.token).read(item["id"]), original)

        result = self.restore(item["id"])
        self.assertEqual((result["done"], result["failed"]), (1, []))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), original)
        self.assertAlmostEqual(os.path.getmtime(path), mtime, delta=2)
        back = self.db.get_file_by_id(self.db.get_file_id_by_path(path))
        self.assertEqual(back["triage_status"], "keep")
        self.assertEqual((self.items(), self.locked_files(), self.leftovers()), ([], [], []))

    def test_no_trace_is_left(self) -> None:
        fid = self.add("ないしょの旅行", name="みせない写真.jpg")
        other = self.add("ふつう")
        with open(self.path(fid), "rb") as f:
            original = f.read()
        self.make()
        self.put(fid)

        for table in ("thumbnails", "file_exif", "file_embeddings", "move_history"):
            rows = self.db.conn.execute(f"SELECT file_id FROM {table}").fetchall()
            self.assertEqual(rows, [(other,)], table)
        self.assertIsNone(self.db.get_file_by_id(fid))
        for folder, names in ((self.tmp.name, os.listdir(self.tmp.name)),
                              (os.path.join(self.root, "_LockBox", "photos"), self.locked_files())):
            for name in names:
                full = os.path.join(folder, name)
                if os.path.isfile(full):
                    with open(full, "rb") as f:
                        data = f.read()
                    for word in ("みせない写真", "ないしょの旅行", f"縮小画像{fid}"):
                        self.assertNotIn(word.encode(), data, name)
                        self.assertNotIn(word, name)
                    self.assertNotIn(original[100:200], data, name)

    def test_same_photos_elsewhere_are_found_and_removed(self) -> None:
        fid = self.add("a", name="x.jpg")
        source = self.path(fid)
        person = os.path.join(self.root, "カテゴリー別", "_AI_人物_だれか", "x.jpg")
        trash = os.path.join(self.root, "_TrashBox", "x_1.jpg")
        for copy in (person, trash):
            os.makedirs(os.path.dirname(copy))
            shutil.copy2(source, copy)
        st = os.stat(trash)
        self.db.insert_file(trash, st.st_size, st.st_mtime)
        same_size = os.path.join(self.root, "a", "別の写真.jpg")
        with open(source, "rb") as f:
            data = bytearray(f.read())
        data[-10] ^= 1
        with open(same_size, "wb") as f:
            f.write(data)

        self.assertEqual(sorted(vault_service.find_copies(self.db, [fid])[fid]), sorted([person, trash]))
        self.make()
        result = self.put(fid)
        self.assertEqual((result["done"], result["copies"], result["copies_left"]), (1, 2, []))
        self.assertEqual([os.path.exists(p) for p in (source, person, trash, same_size)], [False, False, False, True])
        self.assertEqual(self.db.get_file_id_by_path(trash), 0)

    def test_choosing_two_copies_keeps_one(self) -> None:
        a = self.add("a", name="x.jpg", color=(1, 2, 3))
        b = self.add("b", name="y.jpg", color=(1, 2, 3))
        self.make()
        result = self.put(a, b)
        self.assertEqual((result["done"], result["failed"]), (2, []))
        self.assertEqual(len(self.items()), 1)

    def test_the_original_stays_when_the_locked_copy_does_not_match(self) -> None:
        fid = self.add("a")
        self.make()
        with mock.patch.object(crypto, "digest_of_sealed", return_value="ちがう"):
            result = self.put(fid)
        self.assertEqual((result["done"], len(result["failed"])), (0, 1))
        self.assertTrue(os.path.exists(self.path(fid)))
        self.assertEqual((self.items(), self.locked_files(), self.leftovers()), ([], [], []))

    def test_the_original_stays_when_it_changed_meanwhile(self) -> None:
        fid = self.add("a")
        path = self.path(fid)
        self.make()
        real = crypto.seal

        def seal_then_edit(source, dest, public_key):
            digest = real(source, dest, public_key)
            with open(path, "ab") as f:
                f.write(b"edited")
            return digest

        with mock.patch.object(crypto, "seal", seal_then_edit):
            result = self.put(fid)
        self.assertEqual(result["done"], 0)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(self.locked_files(), [])

    def test_a_photo_in_use_stays_and_nothing_is_locked(self) -> None:
        fid, other = self.add("a"), self.add("a")
        busy = self.path(fid)
        self.make()
        real = os.remove

        def remove(path, *args, **kw):
            if os.path.normcase(str(path)) == os.path.normcase(busy):
                raise PermissionError("使用中")
            real(path, *args, **kw)

        with mock.patch.object(photos.os, "remove", remove):
            result = self.put(fid, other)
        self.assertEqual((result["done"], [f["id"] for f in result["failed"]]), (1, [fid]))
        self.assertTrue(os.path.exists(busy))
        self.assertIsNotNone(self.db.get_file_by_id(fid))
        self.assertEqual(len(self.items()), 1)

    def test_traces_are_removed_later_when_the_app_was_closed_halfway(self) -> None:
        fid = self.add("a")
        path = self.path(fid)
        self.make()
        with mock.patch.object(self.db, "forget_files", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.put(fid)
        self.assertFalse(os.path.exists(path))
        self.assertIsNotNone(self.db.get_file_by_id(fid))
        self.vault.status()
        self.assertIsNone(self.db.get_file_by_id(fid))

    def test_stop_halfway(self) -> None:
        ids = [self.add("a") for _ in range(3)]
        self.make()
        calls = iter([False, True, True])
        result = vault_service.put_photos(self.vault, self.db, ids, should_stop=lambda: next(calls))
        self.assertEqual((result["done"], result["stopped"]), (1, True))
        self.assertEqual(sum(self.db.get_file_by_id(i) is not None for i in ids), 2)


class TestRestore(VaultTestCase):
    def put_one(self) -> tuple[str, dict]:
        fid = self.add("a", name="x.jpg")
        path = self.path(fid)
        self.make()
        self.put(fid)
        return path, self.items()[0]

    def test_does_not_replace_another_photo_with_the_same_name(self) -> None:
        path, item = self.put_one()
        with open(path, "wb") as f:
            f.write(b"another")
        self.restore(item["id"])
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"another")
        self.assertEqual(sorted(os.listdir(os.path.dirname(path))), ["x.jpg", "x_1.jpg"])

    def test_the_same_photo_already_there_is_not_doubled(self) -> None:
        path, item = self.put_one()
        with open(path, "wb") as f:
            f.write(self.vault.session(self.token).read(item["id"]))
        self.assertEqual(self.restore(item["id"])["done"], 1)
        self.assertEqual(os.listdir(os.path.dirname(path)), ["x.jpg"])
        self.assertEqual(self.items(), [])

    def test_makes_the_folder_again(self) -> None:
        path, item = self.put_one()
        os.rmdir(os.path.dirname(path))
        self.restore(item["id"])
        self.assertTrue(os.path.exists(path))

    def test_a_damaged_one_stays_locked(self) -> None:
        path, item = self.put_one()
        photo = next(n for n in self.locked_files() if not n.endswith(".info.age"))
        full = os.path.join(self.root, "_LockBox", "photos", photo)
        with open(full, "r+b") as f:
            f.seek(-5, os.SEEK_END)
            f.write(b"\0\0\0")
        result = self.restore(item["id"])
        self.assertEqual((result["done"], len(result["failed"])), (0, 1))
        self.assertEqual((os.path.exists(path), self.leftovers()), (False, []))
        self.assertTrue(os.path.exists(full))
        self.assertEqual(len(self.items()), 1)


    def test_swapped_files_are_noticed(self) -> None:
        """名前と中身がずれたまま戻して、暗号化したほうを消してしまわないように。"""
        self.make()
        self.put(self.add("a"), self.add("a"))
        folder = os.path.join(self.root, "_LockBox", "photos")
        one, two = (os.path.join(folder, n) for n in self.locked_files() if not n.endswith(".info.age"))
        os.rename(one, f"{one}.x")
        os.rename(two, one)
        os.rename(f"{one}.x", two)
        result = self.restore(*[item["id"] for item in self.items()])
        self.assertEqual((result["done"], len(result["failed"])), (0, 2))
        self.assertEqual((os.listdir(os.path.join(self.root, "a")), len(self.items())), ([], 2))


class TestList(VaultTestCase):
    def test_newest_first_also_for_photos_added_while_open(self) -> None:
        ids = [self.add("a", name=f"{n}.jpg") for n in range(3)]
        for fid, day in zip(ids, (2, 3, 1)):
            self.db.save_file_exif_batch([(fid, 1_600_000_000.0 + day * 86400, "exif", None, None)])
        self.make()
        self.put(*ids)
        names = [item["filename"] for item in self.items()]
        self.assertEqual(names, ["1.jpg", "0.jpg", "2.jpg"])
        self.token = self.vault.open(password=PASSWORD)
        self.assertEqual([item["filename"] for item in self.items()], names)


class TestClosing(VaultTestCase):
    def test_closes_after_ten_minutes_without_touching(self) -> None:
        self.make()
        self.now += 9 * 60
        self.vault.session(self.token)  # 使うと、そこから数え直す
        self.now += 9 * 60
        self.assertEqual(self.vault.status()["state"], "open")  # 状態を見るだけでは延びない
        self.now += 61
        self.assertEqual(self.vault.status()["state"], "closed")
        with self.assertRaises(VaultClosed):
            self.vault.session(self.token)

    def test_the_key_is_dropped_even_when_nobody_asks(self) -> None:
        self.vault.watch_seconds = 0.02
        self.make()
        self.now += 601
        deadline = time.time() + 5
        while self.vault._key is not None and time.time() < deadline:
            time.sleep(0.02)
        self.assertIsNone(self.vault._key)

    def test_closed_shows_neither_count_nor_names(self) -> None:
        fid = self.add("a", name="みせない.jpg")
        self.make()
        self.put(fid)
        self.vault.close()
        self.assertEqual(self.vault.status(), {"state": "closed"})
        with self.assertRaises(VaultClosed):
            self.vault.session("ちがう")


class TestOtherFeatures(VaultTestCase):
    def test_scan_and_sort_by_type_do_not_look_inside(self) -> None:
        self.make()
        self.put(self.add("a"))
        Image.new("RGB", (64, 48)).save(os.path.join(self.root, "_LockBox", "stray.jpg"))
        before = self.locked_files()
        self.assertEqual(run_scan(self.db, self.root, include_videos=True)["registered"], 0)
        self.assertEqual(collect_targets(self.root), [])
        self.assertEqual(self.locked_files(), before)


class TestApi(VaultTestCase):
    def setUp(self) -> None:
        super().setUp()
        for name, value in (("db", self.db), ("vault", self.vault)):
            patcher = mock.patch.object(state, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(app)

    def wait(self) -> dict:
        for _ in range(500):
            job = self.client.get("/api/scan/status").json()
            if not job["running"]:
                return job
            time.sleep(0.01)
        self.fail("処理が終わらない")

    def test_from_start_to_restore(self) -> None:
        fid = self.add("a", name="みせない.jpg")
        self.assertEqual(self.client.get("/api/vault/status").json(), {"state": "new"})
        spare = self.client.post("/api/vault/new-key").json()["spare_key"]
        self.assertEqual(
            self.client.post("/api/vault/setup", json={"password": "短い", "spare_key": spare}).status_code, 400)
        self.client.post("/api/vault/setup", json={"password": PASSWORD, "spare_key": spare})
        self.client.post("/api/vault/close")

        check = self.client.post("/api/vault/check", json={"file_ids": [fid]}).json()
        self.assertEqual((check["count"], check["copies"]), (1, 0))
        self.client.post("/api/vault/put", json={"file_ids": [fid]})
        job = self.wait()
        self.assertEqual((job["kind"], job["result"]["done"]), ("vault_put", 1))
        self.assertNotIn("みせない", json.dumps(job, ensure_ascii=False))

        self.assertEqual(self.client.get("/api/vault/items").status_code, 423)
        self.assertEqual(self.client.post("/api/vault/open", json={"password": "x"}).status_code, 403)
        token = self.client.post("/api/vault/open", json={"password": PASSWORD}).json()["token"]
        head = {"X-Vault-Token": token}
        (item,) = self.client.get("/api/vault/items", headers=head).json()["items"]
        for kind in ("thumbnail", "preview"):
            url = f"/api/vault/items/{item['id']}/{kind}"
            self.assertEqual(self.client.get(url).status_code, 423)
            res = self.client.get(url, params={"token": token})
            self.assertEqual((res.status_code, res.headers["cache-control"]), (200, "no-store"))
        self.client.post("/api/vault/restore", json={"item_ids": [item["id"]]}, headers=head)
        self.assertEqual(self.wait()["result"]["done"], 1)
        self.assertEqual(self.client.get("/api/vault/items", headers=head).json()["items"], [])

    def test_ordinary_photos_are_not_kept_in_the_screen_cache(self) -> None:
        """鍵を付ける前に見た写真が、画面の控え（ディスク）に残らないように。"""
        fid = self.add("a")
        for kind in ("thumbnail", "preview"):
            self.assertEqual(self.client.get(f"/api/files/{fid}/{kind}").headers["cache-control"], "no-store")


if __name__ == "__main__":
    unittest.main()
