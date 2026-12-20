"""
データベース（SQLite）の入口。

DatabaseManager は機能ごとの部品（*Mixin）を manager.py で1つに合体させたもの。
どのメソッドがどのファイルにあるかは、各ファイル先頭の説明を参照。
"""
from .manager import DatabaseManager

__all__ = ["DatabaseManager"]
