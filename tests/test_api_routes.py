"""
API 窓口の一覧テスト（ファイル分割リファクタリングの安全網）。

src/api_server.py を機能別のファイルに分けても、窓口（メソッドと URL）が
1つも欠けず、似た URL が別の窓口に横取りされないことを確かめる。
EXPECTED_ROUTES は分割前（57b6826）のコードから記録したもの。
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from fastapi.routing import APIRoute
    from starlette.routing import Match

    from src.api_server import app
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
    ('DELETE', '/api/files/{file_id}'),
    ('GET', '/api/files/{file_id}/permanent-delete-check'),
    ('POST', '/api/files/{file_id}/permanent-delete'),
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
    ('GET', '/api/ai/concepts'),
    ('POST', '/api/ai/concepts'),
    ('DELETE', '/api/ai/concepts/{name}'),
    ('POST', '/api/ai/categories/apply'),
    ('POST', '/api/ai/categories/apply/start'),
    ('GET', '/api/ai/moves/history'),
    ('POST', '/api/ai/moves/{batch_id}/undo'),
    ('POST', '/api/ai/moves/{batch_id}/undo/start'),
    ('GET', '/api/people/capabilities'),
    ('POST', '/api/people/scan/start'),
    ('POST', '/api/people/cluster'),
    ('GET', '/api/people'),
    ('GET', '/api/faces/{face_id}/avatar'),
    ('POST', '/api/people/{person_id}/rename'),
    ('POST', '/api/people/{person_id}/ignore'),
    ('POST', '/api/people/merge'),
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
]


def _api_routes():
    return [r for r in app.routes if isinstance(r, APIRoute) and r.path.startswith("/api/")]


@unittest.skipUnless(DEPS_AVAILABLE, f"api deps not installed: {IMPORT_ERROR}")
class TestApiRoutes(unittest.TestCase):
    """窓口の一覧と、各 URL がどの窓口に届くかを分割前と比べる"""

    def test_route_table_unchanged(self):
        self.assertEqual(len(EXPECTED_ROUTES), 75)
        actual = {(method, route.path) for route in _api_routes() for method in route.methods}
        self.assertEqual(actual, set(EXPECTED_ROUTES))

    def test_each_route_resolves_to_itself(self):
        """登録順が変わっても、見本 URL が別の窓口に横取りされないこと"""
        for method, path in EXPECTED_ROUTES:
            url = re.sub(r"\{[^}]+\}", "1", path)
            scope = {"type": "http", "path": url, "method": method}
            matched = next(
                (route for route in app.router.routes if route.matches(scope)[0] == Match.FULL),
                None,
            )
            with self.subTest(method=method, path=path):
                self.assertIsNotNone(matched, f"{method} {url} がどの窓口にも届かない")
                self.assertEqual(matched.path, path)


if __name__ == "__main__":
    unittest.main()
