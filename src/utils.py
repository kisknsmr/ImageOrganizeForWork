"""
ユーティリティモジュール
外部ライブラリに依存しない軽量なヘルパー関数を提供。
テストを高速に実行でき、cv2 / PyQt 等がなくても動作する。
"""
import os
import shutil
from typing import Callable, Optional

AI_FOLDER_PREFIX = "_AI_"
AI_PEOPLE_PREFIX = "_AI_人物_"
#: 自分で作ったフォルダの印。AI の設定に関係なく、いつも取り込みと自動分類の対象から外す
USER_FOLDER_PREFIX = "_MY_"
#: 鍵付きフォルダ。中は暗号化したファイルなので、どの機能からも触らない
VAULT_FOLDER_NAME = "_LockBox"


def is_ai_sorted_dirname(dirname: str, prefix: str = AI_FOLDER_PREFIX) -> bool:
    """ディレクトリ名が AI 分類済みフォルダ（先頭 _AI_）なら True。"""
    return bool(dirname) and dirname.startswith(prefix)


def is_in_ai_folder(path: str, prefix: str = AI_FOLDER_PREFIX) -> bool:
    """パスのいずれかのディレクトリ階層が AI 分類済みフォルダなら True。"""
    if not path:
        return False
    norm = os.path.normpath(path)
    parts = norm.split(os.sep)
    # 末尾がファイル名でもフォルダ名でも、親ディレクトリ階層を確認する
    # （ファイル名自体が _AI_ で始まるケースを誤除外しないよう、親側をチェック）
    parent_parts = parts[:-1] if len(parts) > 1 else []
    return any(p.startswith(prefix) for p in parent_parts)


def is_skipped_dirname(dirname: str, ai_prefix: str = AI_FOLDER_PREFIX) -> bool:
    """取り込みと自動分類で中を見ないフォルダ名（AI 分類済みの印か、自分で作った印が付いている）なら True。"""
    return bool(dirname) and dirname.startswith((ai_prefix, USER_FOLDER_PREFIX))


def is_in_skipped_folder(path: str, ai_prefix: str = AI_FOLDER_PREFIX) -> bool:
    """パスのいずれかの階層が、取り込みと自動分類で中を見ないフォルダなら True。"""
    return is_in_ai_folder(path, ai_prefix) or is_in_ai_folder(path, USER_FOLDER_PREFIX)


def strip_folder_mark(dirname: str) -> str:
    """フォルダ名から先頭の印（_AI_ / _MY_）を取った、画面に出す名前。印だけの名前はそのまま返す。"""
    for prefix in (AI_FOLDER_PREFIX, USER_FOLDER_PREFIX):
        if dirname.startswith(prefix):
            return dirname[len(prefix):] or dirname
    return dirname


def ensure_ai_folder_name(name: str, prefix: str = AI_FOLDER_PREFIX) -> str:
    """AI 分類フォルダ名に識別プレフィックスを付与する（二重付与しない）。"""
    cleaned = name.strip()
    if not cleaned:
        cleaned = "無題"
    if cleaned.startswith(prefix):
        return cleaned
    return f"{prefix}{cleaned}"


def path_under_root(path: str, root: str) -> bool:
    """
    パスが指定ルートの直下またはそのサブディレクトリであるとき True。
    差分スキャンで「このスキャン対象ルートの下のパスか」を判定するために使用。
    - D:\\Photos\\a.jpg は D:\\Photos の下 → True
    - D:\\Photos2\\a.jpg は D:\\Photos の下ではない（別フォルダ）→ False
    """
    root_norm = os.path.normpath(root)
    root_prefix = os.path.normcase(root_norm + os.sep)
    root_norm_c = os.path.normcase(root_norm)
    p = os.path.normcase(os.path.normpath(path))
    return p == root_norm_c or p.startswith(root_prefix)


def unique_path(folder: str, filename: str, taken: Optional[Callable[[str], bool]] = None) -> str:
    """
    folder の中で、まだ使われていないパスを返す（使われていれば _1, _2 … を付ける）。

    taken を渡すと、ディスクに無くても taken(パス) が True の名前は避ける
    （実体が消えた写真の記録が DB に残っていて、同じパスを登録できない場合のため）。
    """
    base, ext = os.path.splitext(filename)
    candidate = os.path.join(folder, filename)
    n = 0
    while os.path.exists(candidate) or (taken is not None and taken(candidate)):
        n += 1
        candidate = os.path.join(folder, f"{base}_{n}{ext}")
    return candidate


def move_without_overwrite(
    src: str,
    folder: str,
    filename: Optional[str] = None,
    taken: Optional[Callable[[str], bool]] = None,
) -> str:
    """
    src を folder へ移動し、実際の移動先パスを返す。既存のファイルは決して上書きしない。

    shutil.move は移動先に同名ファイルがあると黙って上書きする。以前は名前の末尾に
    「秒」を付けて避けていたため、同じ秒に同名が 3 件続くと写真が消えていた。

    空き名を選んでから動かすまでに他の移動が割り込まないよう、呼び出し側でロックを取ること。
    """
    dest = unique_path(folder, filename or os.path.basename(src), taken)
    shutil.move(src, dest)
    return dest


def format_eta(seconds: float) -> str:
    """
    残り時間をフォーマット（HH:MM:SS または MM:SS）
    """
    if seconds < 0:
        return "--:--"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def hamming_dist(h1: int, h2: int) -> int:
    """
    ハミング距離を計算（2つのハッシュ値の違い）
    """
    return (h1 ^ h2).bit_count()


def format_file_size(size_bytes: int) -> str:
    """
    ファイルサイズを人間が読みやすい形式にフォーマット (例: "1.5 MB")
    """
    if size_bytes < 0:
        return "不明"
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} TB"


def format_file_size_kb(size_bytes: int) -> str:
    """
    ファイルサイズをKB表示に統一（小数点なし） (例: "1536 KB")
    """
    if size_bytes < 0:
        return "不明"
    kb = size_bytes / 1024.0
    return f"{int(kb)} KB"
