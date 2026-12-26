"""
API 窓口の一覧テスト（ファイル分割リファクタリングの安全網）。

src/api_server.py を機能別のファイルに分けても、窓口（メソッドと URL）が
1つも欠けず、似た URL が別の窓口に横取りされないことを確かめる。
EXPECTED_ROUTES は分割前（57b6826）のコードから記録したもの。
"""
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from fastapi.routing import APIRoute
    from fastapi.testclient import TestClient
    from starlette.routing import Match

    from src.api import state
    from src.api_server import app
    from src.database import DatabaseManager
    DEPS_AVAILABLE = True
    IMPORT_ERROR = ""
except ImportError as exc:  # fastapi / httpx / cv2 が無い環境
    DEPS_AVAILABLE = False
    IMPORT_ERROR = str(exc)


EXPECTED_ROUTES = [
    ('GET', '/api/health'),
    ('GET', '/api/library/stats'),
    ('POST', '/api/scan/start'),
    ('GET', '/api/scan/status'),
    ('POST', '/api/preprocess/start'),
    ('POST', '/api/jobs/pause'),
    ('POST', '/api/jobs/resume'),
    ('POST', '/api/jobs/cancel'),
    ('POST', '/api/jobs/reset'),
    ('GET', '/api/preprocess/check'),
    ('GET', '/api/preprocess/empty-dirs'),
    ('POST', '/api/preprocess/empty-dirs/remove'),
    ('GET', '/api/scan/check'),
    ('POST', '/api/analyze/reset'),
    ('POST', '/api/library/clear'),
    ('POST', '/api/analyze/start'),
    ('GET', '/api/files'),
    ('GET', '/api/files/{file_id}'),
    ('GET', '/api/files/{file_id}/thumbnail'),
    ('GET', '/api/files/{file_id}/info'),
    ('GET', '/api/files/{file_id}/preview'),
    ('POST', '/api/files/{file_id}/triage'),
    ('POST', '/api/files/batch-triage'),
    ('POST', '/api/files/{file_id}/trash'),
    ('POST', '/api/files/{file_id}/move'),
    ('POST', '/api/files/batch-move'),
    ('POST', '/api/files/batch-trash'),
    ('POST', '/api/files/batch-restore'),
    ('DELETE', '/api/files/{file_id}'),
    ('GET', '/api/files/{file_id}/permanent-delete-check'),
    ('POST', '/api/files/{file_id}/permanent-delete'),
    ('GET', '/api/bulk-move/folders'),
    ('GET', '/api/bulk-move/photos'),
    ('POST', '/api/bulk-move/similar'),
    ('POST', '/api/bulk-move/start'),
    ('GET', '/api/browse/folders'),
    ('GET', '/api/browse/photos'),
    ('GET', '/api/folders'),
    ('POST', '/api/folders'),
    ('POST', '/api/folders/open'),
    ('GET', '/api/settings'),
    ('POST', '/api/settings'),
    ('GET', '/api/triage/next'),
    ('GET', '/api/duplicates'),
    ('POST', '/api/duplicates/full-hash/start'),
    ('GET', '/api/blurry'),
    ('GET', '/api/tiny'),
    ('GET', '/api/similar'),
    ('GET', '/api/similar/{group_id}/best'),
    ('GET', '/api/organize/capabilities'),
    ('GET', '/api/organize/preview'),
    ('POST', '/api/organize/apply'),
    ('GET', '/api/ai/capabilities'),
    ('POST', '/api/ai/embed/start'),
    ('POST', '/api/ai/embed/reset'),
    ('GET', '/api/ai/categories/discover'),
    ('POST', '/api/ai/categories/regroup'),
    ('GET', '/api/ai/places'),
    ('POST', '/api/ai/places'),
    ('DELETE', '/api/ai/places/{place_id}'),
    ('GET', '/api/ai/concepts'),
    ('POST', '/api/ai/concepts'),
    ('DELETE', '/api/ai/concepts/{name}'),
    ('POST', '/api/ai/categories/apply'),
    ('POST', '/api/ai/categories/apply/start'),
    ('GET', '/api/ai/moves/history'),
    ('POST', '/api/ai/moves/{batch_id}/undo'),
    ('POST', '/api/ai/moves/{batch_id}/undo/start'),
    ('GET', '/api/ai/review/folders'),
    ('GET', '/api/ai/review/files'),
    ('POST', '/api/ai/review/cancel-files'),
    ('POST', '/api/ai/review/cancel-folder'),
    ('GET', '/api/people/capabilities'),
    ('POST', '/api/people/high-quality'),
    ('POST', '/api/people/scan/start'),
    ('POST', '/api/people/cluster'),
    ('GET', '/api/people'),
    ('GET', '/api/faces/{face_id}/avatar'),
    ('POST', '/api/people/{person_id}/rename'),
    ('POST', '/api/people/{person_id}/ignore'),
    ('POST', '/api/people/merge'),
    ('GET', '/api/people/merges'),
    ('POST', '/api/people/merges/{merge_id}/undo'),
    ('GET', '/api/people/same-candidates'),
    ('POST', '/api/people/different'),
    ('POST', '/api/people/different/undo'),
    ('POST', '/api/people/export'),
    ('POST', '/api/people/export/start'),
    ('POST', '/api/people/export/{batch_id}/undo'),
    ('POST', '/api/people/export/{batch_id}/undo/start'),
    ('POST', '/api/people/reset'),
    ('GET', '/api/cross-events/folders'),
    ('POST', '/api/cross-events/exif/start'),
    ('GET', '/api/cross-events/preview'),
    ('POST', '/api/cross-events/geocode/start'),
    ('POST', '/api/cross-events/apply/start'),
    ('GET', '/api/vault/status'),
    ('POST', '/api/vault/new-key'),
    ('POST', '/api/vault/setup'),
    ('POST', '/api/vault/open'),
    ('POST', '/api/vault/close'),
    ('POST', '/api/vault/touch'),
    ('POST', '/api/vault/password'),
    ('GET', '/api/vault/items'),
    ('GET', '/api/vault/items/{item_id}/thumbnail'),
    ('GET', '/api/vault/items/{item_id}/preview'),
    ('POST', '/api/vault/check'),
    ('POST', '/api/vault/put'),
    ('POST', '/api/vault/restore'),
]


def _flat_routes():
    """
    include_router でまとめた窓口も、実際に照合される順に1列に並べる。

    FastAPI 0.16x 以降は include_router の中身を _IncludedRouter として登録し、
    リクエストはその中を登録順に先頭から照合する（effective_route_contexts の順）。
    """
    for route in app.router.routes:
        contexts = getattr(route, "effective_route_contexts", None)
        if callable(contexts):
            for context in contexts():
                yield getattr(context, "original_route", context)
        else:
            yield route


def _api_routes():
    return [r for r in _flat_routes() if isinstance(r, APIRoute) and r.path.startswith("/api/")]


@unittest.skipUnless(DEPS_AVAILABLE, f"api deps not installed: {IMPORT_ERROR}")
class TestApiRoutes(unittest.TestCase):
    """窓口の一覧と、各 URL がどの窓口に届くかを分割前と比べる"""

    def test_route_listing_still_works(self):
        """
        _flat_routes() は FastAPI の非公開の仕組み（include_router の中身）に頼っている。
        窓口が1件も見つからなければ、FastAPI の更新でその仕組みが変わった合図。
        """
        self.assertGreater(
            len(_api_routes()), 0,
            "API 窓口が1件も見つかりません。FastAPI の更新で include_router の内部が変わった"
            "可能性があります。期待値を緩めず、_flat_routes() を新しい仕組みに合わせて直してください。",
        )

    def test_route_table_unchanged(self):
        self.assertEqual(len(EXPECTED_ROUTES), 109)
        actual = {(method, route.path) for route in _api_routes() for method in route.methods}
        self.assertEqual(actual, set(EXPECTED_ROUTES))

    def test_each_route_resolves_to_itself(self):
        """登録順が変わっても、見本 URL が別の窓口に横取りされないこと"""
        for method, path in EXPECTED_ROUTES:
            url = re.sub(r"\{[^}]+\}", "1", path)
            scope = {"type": "http", "path": url, "method": method}
            matched = next(
                (route for route in _flat_routes() if route.matches(scope)[0] == Match.FULL),
                None,
            )
            with self.subTest(method=method, path=path):
                self.assertIsNotNone(matched, f"{method} {url} がどの窓口にも届かない")
                self.assertEqual(matched.path, path)


@unittest.skipUnless(DEPS_AVAILABLE, f"api deps not installed: {IMPORT_ERROR}")
class TestSettingsVersion(unittest.TestCase):
    """設定の窓口が、アプリの版番号を返すこと（窓口を別ファイルに移しても app を参照できること）"""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self._original_db = state.db
        state.db = DatabaseManager(os.path.join(self.temp_dir, "t.db"))
        self.client = TestClient(app)

    def tearDown(self):
        state.db.close()
        state.db = self._original_db
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_settings_reports_app_version(self):
        res = self.client.get("/api/settings")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["version"], app.version)

    def test_health_reports_the_same_version(self):
        with mock.patch.object(app, "version", "9.8.7"):
            self.assertEqual(self.client.get("/api/health").json()["version"], "9.8.7")


#: 空の DB でも安全に呼べる窓口（DB とフォルダを読むだけ。AI モデルの読み込みやネット接続をしないもの）。
#: True の窓口には root_path（一時フォルダ）を付けて呼ぶ。
SMOKE_GET = [
    ("/api/health", False), ("/api/library/stats", False), ("/api/scan/status", False),
    ("/api/scan/check", True), ("/api/preprocess/check", True), ("/api/preprocess/empty-dirs", True),
    ("/api/files", False), ("/api/files/1", False), ("/api/files/1/info", False),
    ("/api/files/1/thumbnail", False), ("/api/files/1/preview", False),
    ("/api/files/1/permanent-delete-check", False), ("/api/folders", False), ("/api/settings", False),
    ("/api/triage/next", False), ("/api/duplicates", False), ("/api/blurry", False), ("/api/tiny", False),
    ("/api/similar", False), ("/api/similar/1/best", False), ("/api/organize/capabilities", False),
    ("/api/organize/preview", False), ("/api/ai/concepts", False), ("/api/ai/moves/history", False),
    ("/api/ai/review/folders", False), ("/api/browse/folders", False),
    ("/api/cross-events/folders", False), ("/api/faces/1/avatar", False), ("/api/people", False),
    ("/api/vault/status", False),
]


@unittest.skipUnless(DEPS_AVAILABLE, f"api deps not installed: {IMPORT_ERROR}")
class TestApiSmoke(unittest.TestCase):
    """
    空の一時 DB で安全な窓口を一通り呼び、サーバーエラー（5xx）にならないこと。

    窓口をファイルに分けたとき、別ファイルの関数の呼び方（引数の数・名前）を
    間違えると、その窓口を使ったときだけ 500 になる。それを見つけるための網。
    """

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self._original_db = state.db
        state.db = DatabaseManager(os.path.join(self.temp_dir, "t.db"))
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        state.db.close()
        state.db = self._original_db
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_safe_get_endpoints_do_not_fail(self):
        for path, needs_root in SMOKE_GET:
            params = {"root_path": self.temp_dir} if needs_root else None
            with self.subTest(path=path):
                res = self.client.get(path, params=params)
                self.assertLess(res.status_code, 500, res.text[:300])

    def test_settings_update_returns_settings(self):
        """設定画面の「保存」: ゴミ箱フォルダを保存すると、保存後の設定がそのまま返る"""
        trash = os.path.join(self.temp_dir, "trash")
        res = self.client.post("/api/settings", json={"trash_folder": trash})
        self.assertEqual(res.status_code, 200, res.text[:300])
        body = res.json()
        self.assertEqual(body["trash_folder"], os.path.normpath(trash))
        self.assertEqual(body["version"], app.version)

    def test_settings_update_without_change_returns_settings(self):
        res = self.client.post("/api/settings", json={})
        self.assertEqual(res.status_code, 200, res.text[:300])
        self.assertEqual(res.json()["version"], app.version)

    def test_file_info_returns_exif_camera_and_dimensions(self):
        """ファイル詳細 API が寸法に加えて EXIF（カメラ・撮影日時・露出）を返すこと"""
        from PIL import Image

        img_path = os.path.join(self.temp_dir, "shot.jpg")
        img = Image.new("RGB", (640, 480), color=(80, 120, 90))
        exif = img.getexif()
        exif[271] = "Sony"
        exif[272] = "ILCE-7M4"
        exif[306] = "2025:05:03 09:30:00"
        img.save(img_path, format="JPEG", exif=exif.tobytes())

        state.db.insert_file(img_path, os.path.getsize(img_path), 1746250000.0)
        fid = state.db.get_file_id_by_path(img_path)

        res = self.client.get(f"/api/files/{fid}/info")
        self.assertEqual(res.status_code, 200, res.text[:300])
        body = res.json()
        self.assertTrue(body["exists"])
        self.assertEqual(body["width"], 640)
        self.assertEqual(body["height"], 480)
        self.assertEqual(body["camera"], "Sony ILCE-7M4")
        self.assertIsNotNone(body["taken_at"])


if __name__ == "__main__":
    unittest.main()
