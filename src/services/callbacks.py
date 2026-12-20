"""
サービス共通: 進捗の伝え方（コールバック関数）の型。

時間のかかる処理は、画面へ状況を伝えたり、一時停止・中止に従ったりするために、
これらの形の関数を受け取る（実体は src/api/job_manager.py の JobManager のメソッド）。
"""
from __future__ import annotations

from typing import Callable

StatusCallback = Callable[[str], None]
PercentCallback = Callable[[int], None]
ProgressCallback = Callable[[int, int], None]
StopPredicate = Callable[[], bool]
StopCallback = Callable[[], bool]
PauseHook = Callable[[], None]
