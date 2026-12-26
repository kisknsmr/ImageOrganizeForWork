"""
パッケージ構成の安全網テスト（ファイル分割リファクタリング用）。

ファイルをフォルダ（パッケージ）に分けても、外から使っている名前・
DatabaseManager の部品・読み込み時の画像設定が変わらないことを確かめる。
期待値は分割前（57b6826）のコードから記録したもの。
"""
import importlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from src.api_server import app
from src.config import config
from src.database import DatabaseManager

#: 他のファイル（API 窓口・テスト）から「モジュール.名前」で使われている名前
PUBLIC_NAMES = {
    "src.services.ai_category_service": [
        "MODEL_ID", "DEFAULT_CONCEPT_CATALOG", "runtime_capabilities", "run_embedding_job",
        "discover_categories", "apply_category_plan", "undo_move_batch",
    ],
    "src.services.cross_event_service": [
        "apply_cross_events", "build_cross_events", "list_cross_folders",
        "run_exif_scan_job", "run_geocode_events_job",
    ],
    "src.services.face_service": [
        "AI_PEOPLE_PREFIX", "FACE_MODEL_ID", "cluster_faces", "crop_face_avatar_bytes",
        "default_people_destination", "export_people_folders", "run_face_scan_job",
        "runtime_capabilities", "undo_people_export_batch",
    ],
    "src.services.scan_analyze_service": ["compare_with_disk", "run_scan", "run_analyze"],
    "src.api_server": ["app", "JobManager", "main"],
}

#: 分割前の DatabaseManager が持っていたメソッド 97 個とクラス変数 _FILE_COLUMNS
EXPECTED_DB_MEMBERS = {
    '_FILE_COLUMNS', '_blurry_files_all', '_connect', '_content_type_for_extension',
    '_is_video_entry', '_migrate_add_column', '_row_to_file_dict', '_small_files_all',
    'add_custom_category', 'batch_update_triage_status', 'clear_embeddings', 'clear_face_data',
    'clear_full_hashes', 'clear_scan_records', 'close', 'connect', 'count_blurry_files',
    'count_files_needing_full_hash', 'count_small_files', 'delete_file_record', 'delete_move_batch',
    'get_all_custom_categories', 'get_all_files', 'get_all_files_with_info',
    'get_analyzed_files_unsorted', 'get_blurry_files', 'get_cached_geocode',
    'get_custom_categories_with_prompts', 'get_duplicate_groups', 'get_duplicate_hashes',
    '_ai_analysis_rule', 'get_embedding_stats', 'get_exif_scan_stats', 'get_face_by_id', 'get_face_scan_stats',
    'get_file_by_id', 'get_file_count', 'get_file_id_by_path', 'get_file_status', 'get_files_by_hash',
    'get_files_in_folder', 'get_files_needing_embedding', 'get_files_needing_exif',
    'get_files_needing_face_scan', 'get_files_needing_full_hash', 'get_files_page',
    'get_files_with_exif_in_scope', 'get_files_with_phash', 'get_folder_tree', 'get_library_stats',
    'get_move_batch_items', 'get_named_people', 'get_next_triage_file', 'get_non_trash_files_raw',
    'get_popular_custom_categories', 'get_recent_move_batches', 'get_root_scope_stats', 'get_setting',
    'get_small_files', 'get_thumbnail', 'get_trash_files', 'get_trash_folder', 'get_unprocessed_count',
    'get_unprocessed_files', 'init_db', 'insert_file', 'is_permanent_delete_allowed',
    'list_people_summary', 'load_all_faces', 'load_embeddings_raw', 'merge_people',
    'move_file_returning_dest', 'move_file_to_folder', 'move_to_trash',
    'permanent_delete_blocked_reason', 'permanently_delete_file', 'prune_missing_file_paths',
    'rebuild_db', 'record_custom_category', 'record_move_history', 'remove_custom_category',
    'remove_files', 'rename_person', 'replace_unnamed_people_and_assign', 'reset_analysis_under_root',
    'restore_moved_file', 'save_cached_geocode', 'save_embeddings_batch', 'save_face_scan_batch',
    'save_file_exif_batch', 'save_thumbnail', 'set_person_ignored', 'set_setting', 'set_trash_folder',
    'sync_folder_files_with_relink', 'update_analysis_result', 'update_full_hash',
    'update_triage_status', 'upsert_custom_category',
    # 2026-12-23 追加: 上書きしない移動、解析漏れの修正、_AI_ フォルダも対象にするモード
    '_ai_exclusion_rule', '_discard_old_blur_scores', '_link_dest_keys', 'get_similarity_rows',
    '_locate_moved_file', '_mark_existing_results_as_analyzed', '_move_on_disk',
    '_path_used_by_other', 'ai_exclusion_prefix', 'forget_undone_moves', 'get_scan_snapshot',
    'includes_ai_folders', 'refresh_changed_files', 'relink_moved_files', 'restore_from_trash',
    'set_include_ai_folders',
    # 2026-12-26 追加: フォルダ別に整理
    'get_browse_folders', 'get_browse_page',
    # 2026-12-26 追加: 人物の統合の記録（元に戻す）、人物フォルダの場所、「別人」の答え
    '_person_snapshot', 'add_person_folder', 'forget_person_folders', 'get_different_faces',
    'get_people_merge', 'get_person_folder_files', 'get_person_folder_names', 'get_person_folders',
    'get_used_person_names', 'has_link_record', 'is_folder_of_other_person', 'list_people_merges',
    'mark_different_faces', 'record_people_merge', 'save_people_merge_files',
    'count_files_needing_face_hq', 'get_files_needing_face_hq', 'is_face_hq_enabled', 'save_face_hq',
    'set_face_hq_enabled', 'undo_people_merge_rows', 'unmark_different_faces', 'update_move_destination',
    # 2026-12-26 追加: 自動分類の手がかり（日時・場所・分けたフォルダ）、名前を付けた場所
    'load_sorting_photos', 'list_named_places', 'save_named_place', 'delete_named_place',
    # 2026-12-26 追加: 鍵付きフォルダへしまった写真の跡を消す
    'finish_forgetting', 'forget_files', 'get_taken_at', 'list_people_folders', 'restore_marks',
    'start_forgetting', 'wipe_forgotten',
}

#: 読み込み時に PIL の画素数上限（200MP 級の写真対策）を緩める処理
PIL_LIMIT_SERVICES = ["ai_category_service", "face_service", "cross_event_service"]
PIL_LIMIT_FLOOR = 500_000_000


def _max_image_pixels_after_import(module_name: str) -> str:
    """新しい Python プロセスで module_name を読み込み、PIL の画素数上限を文字列で返す"""
    code = f"import {module_name}; from PIL import Image; print(Image.MAX_IMAGE_PIXELS)"
    env = dict(os.environ, PYTHONPATH=PROJECT_ROOT, PYTHONIOENCODING="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as cwd:
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=cwd, env=env, capture_output=True,
            encoding="utf-8", errors="replace", timeout=120,
        )
    if result.returncode != 0:
        raise AssertionError(f"{module_name} の読み込みに失敗: {result.stderr}")
    return result.stdout.strip().splitlines()[-1]


class TestPackageLayout(unittest.TestCase):
    """ファイルの置き場所を変えても、外から見た形が変わらないこと"""

    def test_public_names_available(self):
        for module_name, names in PUBLIC_NAMES.items():
            module = importlib.import_module(module_name)
            for name in names:
                with self.subTest(module=module_name, name=name):
                    self.assertTrue(hasattr(module, name), f"{module_name}.{name} が見つからない")

    def test_database_manager_members_unchanged(self):
        actual = {name for name in dir(DatabaseManager) if not name.startswith("__")}
        self.assertEqual(actual, EXPECTED_DB_MEMBERS)

    def test_pil_limit_relaxed_on_import(self):
        for service in PIL_LIMIT_SERVICES:
            value = _max_image_pixels_after_import(f"src.services.{service}")
            with self.subTest(service=service):
                self.assertTrue(
                    value == "None" or int(value) >= PIL_LIMIT_FLOOR,
                    f"{service} を読み込んでも MAX_IMAGE_PIXELS={value} のまま",
                )


class TestVersionNumber(unittest.TestCase):
    """版番号が、書いてあるどの場所でも同じであること（元は src/config.py の APP_VERSION）"""

    def _read(self, *parts):
        with open(os.path.join(PROJECT_ROOT, *parts), encoding="utf-8") as f:
            return f.read()

    def test_every_place_has_the_same_version(self):
        lock = json.loads(self._read("app", "package-lock.json"))
        found = {
            "画面に出す番号": app.version,
            "pyproject.toml": re.search(r'^version = "(.+?)"', self._read("pyproject.toml"), re.M).group(1),
            "package.json": json.loads(self._read("app", "package.json"))["version"],
            "package-lock.json": lock["version"],
            "package-lock.json（中）": lock["packages"][""]["version"],
            "tauri.conf.json": json.loads(self._read("app", "src-tauri", "tauri.conf.json"))["version"],
            "Cargo.toml": re.search(
                r'^version = "(.+?)"', self._read("app", "src-tauri", "Cargo.toml"), re.M).group(1),
            "Cargo.lock": re.search(
                r'name = "photosortx_app"\s+version = "(.+?)"',
                self._read("app", "src-tauri", "Cargo.lock")).group(1),
        }
        self.assertEqual(found, dict.fromkeys(found, config.APP_VERSION))


if __name__ == "__main__":
    unittest.main()
